"""12/21 시험: 코인이 200이평(장기 이동평균) 아래 있다가 위로 올라설 때 사면?
- 일봉 200일선 / 4시간봉 200선 두 가지
- 코인 후보는 편향 없이: 그날그날 거래대금 상위권에 든 적 있는 코인 전부, 신호는 '그날' 거래대금 상위 60위 안 + 최소 거래대금
- 한 번 100만 원씩 (동시 보유 제한 없이 신호 품질만 봄), 비용 왕복 0.2%
결과: bt_out/ma200_{거래소}.csv + 로그 + 텔레그램"""
import csv
import io
import json
import os
import sys
import time
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests  # noqa: E402
import daytrade as dt  # noqa: E402

EX = os.environ.get("EXCHANGE", "bithumb")
SET = json.loads(os.environ.get("BT_BODY") or "{}").get("set", "cross")   # cross: 돌파하면 삼 · pre: 돌파 직전(200선 바로 아래)에 삼
UP = EX == "upbit"
DAYS = 365
MINVAL = 1e10 if UP else 3e9          # 신호 때 하루 거래대금 (업비트 100억 · 빗썸 30억)
TOPN = 60
AMT = 1_000_000
COST = 0.2
t0 = time.time()


def log(m):
    print(f"[{int(time.time() - t0)}초] {m}", flush=True)


def sma(a, n):
    out, s = [None] * len(a), 0.0
    for i, x in enumerate(a):
        s += x
        if i >= n:
            s -= a[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


# ── 1) 일봉: 전 코인 → 그날 거래대금 순위 ──
mk = dt.scanner.krw_markets()
names = dict(mk)
cand = [m for m, _ in mk if m[4:] not in dt.STABLE]
D = {}
for n, m in enumerate(cand):
    if n % 50 == 0:
        log(f"일봉 {n}/{len(cand)}")
    try:
        ds = dt.fetch_days(m, DAYS + (560 if SET == "len" else 260))[:-1]          # 진행 중인 오늘 봉 빼기
    except Exception:
        continue
    if len(ds) > 30:
        D[m] = ds
day_vals = {}
for m, ds in D.items():
    for d in ds:
        day_vals.setdefault(d["t"][:10], []).append((d["v"] * d["c"], m))
rank = {}
for day, xs in day_vals.items():
    for r, (v, m) in enumerate(sorted(xs, reverse=True)):
        rank[(day, m)] = r
end_day = max(day_vals)
start_day = (datetime.fromisoformat(end_day) - timedelta(days=DAYS)).strftime("%Y-%m-%d")
mid_day = (datetime.fromisoformat(end_day) - timedelta(days=DAYS / 2)).strftime("%Y-%m-%d")
pool = sorted({m for (day, m), r in rank.items() if day >= start_day and r < TOPN + 20})
log(f"후보 코인 {len(pool)}개 (원화마켓 {len(cand)}개 중)")


def ok_day(day, m, val):
    return rank.get((day, m), 999) < TOPN and val >= MINVAL


# 비트코인 200선 (일봉 · 4시간봉)
btcD = D.get("KRW-BTC", [])
btcD_s = sma([x["c"] for x in btcD], 200)
btcD_up = {x["t"][:10]: (s is not None and x["c"] > s) for x, s in zip(btcD, btcD_s)}


def run(bars, key, v, btc_up):
    """bars: 봉 목록, key(i): 그 봉의 날짜(순위 확인용), v: 설정 → 매매 목록"""
    cl = [b["c"] for b in bars]
    N = v.get("n", 200)
    s = sma(cl, N)
    s50 = sma(cl, 50)
    lo = [b["l"] for b in bars]
    vv = [b["v"] for b in bars]
    va = sma(vv, 20)
    trades, i, n = [], N + 1, len(bars)
    while i < n - 1:
        b = bars[i]
        day = key(b)
        if day < start_day or s[i] is None or s[i - 1] is None:
            i += 1
            continue
        if v.get("pre"):
            # 돌파 전: 200선 바로 아래(pre 범위) · 최근 10봉 동안 200선 위로 안 감 · 200선이 안 내려감(평평/오름)
            #          · 50선 위 · 저점이 높아지는 중
            lo_p, hi_p = v["pre"]
            gap = (cl[i] / s[i] - 1) * 100
            cross = (lo_p <= gap <= hi_p and max(cl[i - 10:i + 1]) < s[i]
                     and (not v.get("flat") or (s[i - 20] is not None and s[i] >= s[i - 20] * (1 - v["flat"] / 100)))
                     and (not v.get("a50") or (s50[i] and cl[i] > s50[i]))
                     and (not v.get("hl") or min(lo[i - 10:i + 1]) > min(lo[i - 30:i - 10])))
        else:
            cross = cl[i] > s[i] and cl[i - 1] <= s[i - 1]
            if v.get("above"):
                cross = cross and cl[i] >= s[i] * (1 + v["above"] / 100)
        if not cross:
            i += 1
            continue
        prevday = (datetime.fromisoformat(day[:10]) - timedelta(days=1)).strftime("%Y-%m-%d") if v["tf"] != "1d" else day
        dv = v["dval"](prevday)
        if not ok_day(prevday, v["m"], dv or 0):
            i += 1
            continue
        if v.get("vol") and not (va[i - 1] and vv[i] >= v["vol"] * va[i - 1]):
            i += 1
            continue
        if v.get("btc") and not btc_up(b):
            i += 1
            continue
        # 다음 봉 시가에 삼
        e = bars[i + 1]["o"]
        stop = e * (1 - v["stop"] / 100)
        tp = e * (1 + v["tp"] / 100) if v.get("tp") else None
        j, why, px = i + 1, None, None
        while j < n:
            bj = bars[j]
            if bj["l"] <= stop:
                why, px = "손절", min(stop, bj["o"])
                break
            if tp and bj["h"] >= tp:
                why, px = "익절", max(tp, bj["o"])
                break
            if v.get("exitBelow") and s[j] and cl[j] < s[j] * (1 - v["exitBelow"] / 100):
                why, px = "200선 아래로", cl[j]
                break
            if j - i >= v["hold"]:
                why, px = "기간 끝", cl[j]
                break
            j += 1
        if why is None:
            break
        pct = (px / e - 1) * 100 - COST
        trades.append(dict(coin=names.get(v["m"], v["m"]), buy=key(bars[i + 1]), sell=key(bars[j]), why=why, pct=pct,
                           won=AMT * pct / 100, hold=j - i))
        i = j + 1
    return trades


VARS = [
    # 일봉
    ("일1 일봉 200일선 돌파 · 손절 -10% · 200일선 -3% 아래로 지면 팔기 · 최대 60일", "1d", dict(stop=10, exitBelow=3, hold=60)),
    ("일2 일1 + 익절 +20%", "1d", dict(stop=10, tp=20, exitBelow=3, hold=60)),
    ("일3 일1 + 돌파 날 거래량 20일 평균 2배↑", "1d", dict(stop=10, exitBelow=3, hold=60, vol=2)),
    ("일4 일1 + 비트코인도 200일선 위", "1d", dict(stop=10, exitBelow=3, hold=60, btc=True)),
    ("일5 손절 -7% · 익절 +15% · 최대 20일", "1d", dict(stop=7, tp=15, hold=20)),
    ("일6 일5 + 거래량 2배↑ + 비트 200일선 위", "1d", dict(stop=7, tp=15, hold=20, vol=2, btc=True)),
    # 4시간봉
    ("4h1 4시간봉 200선 돌파 · 손절 -7% · 200선 -2% 아래로 지면 팔기 · 최대 10일(60봉)", "4h", dict(stop=7, exitBelow=2, hold=60)),
    ("4h2 4h1 + 익절 +15%", "4h", dict(stop=7, tp=15, exitBelow=2, hold=60)),
    ("4h3 4h1 + 돌파 봉 거래량 2배↑", "4h", dict(stop=7, exitBelow=2, hold=60, vol=2)),
    ("4h4 4h1 + 비트코인 4시간 200선 위", "4h", dict(stop=7, exitBelow=2, hold=60, btc=True)),
    ("4h5 손절 -5% · 익절 +10% · 최대 5일(30봉)", "4h", dict(stop=5, tp=10, hold=30)),
    ("4h6 4h5 + 거래량 2배↑ + 비트 4시간 200선 위", "4h", dict(stop=5, tp=10, hold=30, vol=2, btc=True)),
]

if SET == "pre":
    VARS = [
        ("전1 일봉 200일선 -5~-1% 아래 · 50일선 위 · 저점 높아짐 · 손절 -8% · 익절 +15% · 최대 30일", "1d", dict(pre=(-5, -1), a50=1, hl=1, stop=8, tp=15, hold=30)),
        ("전2 전1 + 200일선 평평/오름(20일 전보다 -2% 안쪽)", "1d", dict(pre=(-5, -1), a50=1, hl=1, flat=2, stop=8, tp=15, hold=30)),
        ("전3 전2 + 비트코인 200일선 위", "1d", dict(pre=(-5, -1), a50=1, hl=1, flat=2, stop=8, tp=15, hold=30, btc=True)),
        ("전4 전2 + 익절 +25% · 200일선 -3% 아래로 지면 팔기", "1d", dict(pre=(-5, -1), a50=1, hl=1, flat=2, stop=8, tp=25, exitBelow=3, hold=40)),
        ("전5 전2 + -3~-0.5% (더 가까이)", "1d", dict(pre=(-3, -0.5), a50=1, hl=1, flat=2, stop=8, tp=15, hold=30)),
        ("전6 전2 + 거래량 2배↑(모이기 시작)", "1d", dict(pre=(-5, -1), a50=1, hl=1, flat=2, stop=8, tp=15, hold=30, vol=2)),
        ("4전1 4시간 200선 -4~-1% 아래 · 50선 위 · 저점 높아짐 · 손절 -6% · 익절 +12% · 최대 5일", "4h", dict(pre=(-4, -1), a50=1, hl=1, stop=6, tp=12, hold=30)),
        ("4전2 4전1 + 200선 평평/오름", "4h", dict(pre=(-4, -1), a50=1, hl=1, flat=2, stop=6, tp=12, hold=30)),
        ("4전3 4전2 + 비트 4시간 200선 위", "4h", dict(pre=(-4, -1), a50=1, hl=1, flat=2, stop=6, tp=12, hold=30, btc=True)),
        ("4전4 4전2 + 익절 +20% · 최대 10일", "4h", dict(pre=(-4, -1), a50=1, hl=1, flat=2, stop=6, tp=20, hold=60)),
        ("4전5 4전2 + -2~-0.5% (더 가까이)", "4h", dict(pre=(-2, -0.5), a50=1, hl=1, flat=2, stop=6, tp=12, hold=30)),
        ("4전6 4전2 + 거래량 2배↑", "4h", dict(pre=(-4, -1), a50=1, hl=1, flat=2, stop=6, tp=12, hold=30, vol=2)),
    ]
if SET == "h1":
    VARS = [
        ("시1 1시간봉 200선 돌파 · 손절 -5% · 익절 +10% · 최대 2일(48봉)", "1h", dict(stop=5, tp=10, hold=48)),
        ("시2 시1 + 돌파 봉 거래량 2배↑", "1h", dict(stop=5, tp=10, hold=48, vol=2)),
        ("시3 시1 + 비트코인 1시간 200선 위", "1h", dict(stop=5, tp=10, hold=48, btc=True)),
        ("시4 시2 + 비트 200선 위", "1h", dict(stop=5, tp=10, hold=48, vol=2, btc=True)),
        ("시5 시1 + 200선 -2% 아래로 지면 팔기 · 익절 +15% · 최대 4일", "1h", dict(stop=5, tp=15, exitBelow=2, hold=96)),
        ("시6 손절 -3% · 익절 +6% · 최대 1일", "1h", dict(stop=3, tp=6, hold=24)),
        ("시전1 1시간 200선 -2~-0.5% 아래(돌파 전) · 50선 위 · 저점 높아짐 · 손절 -4% · 익절 +8%", "1h", dict(pre=(-2, -0.5), a50=1, hl=1, stop=4, tp=8, hold=48)),
        ("시전2 시전1 + 200선 평평/오름", "1h", dict(pre=(-2, -0.5), a50=1, hl=1, flat=2, stop=4, tp=8, hold=48)),
        ("시전3 시전2 + 비트 1시간 200선 위", "1h", dict(pre=(-2, -0.5), a50=1, hl=1, flat=2, stop=4, tp=8, hold=48, btc=True)),
        ("시전4 시전2 + 거래량 2배↑", "1h", dict(pre=(-2, -0.5), a50=1, hl=1, flat=2, stop=4, tp=8, hold=48, vol=2)),
    ]
if SET == "len":       # 12/21: 200 대신 300 · 400 · 500 이평 돌파
    VARS = []
    for N in (300, 400, 500):
        VARS += [(f"일{N} 일봉 {N}일선 돌파 · 손절 -10% · 익절 +20% · {N}선 -3% 아래로 지면 팔기 · 최대 60일", "1d", dict(n=N, stop=10, tp=20, exitBelow=3, hold=60)),
                 (f"일{N}B 같은데 + 비트 200일선 위", "1d", dict(n=N, stop=10, tp=20, exitBelow=3, hold=60, btc=True)),
                 (f"4h{N} 4시간 {N}선 돌파 · 손절 -7% · 익절 +15% · -2% 아래로 지면 팔기 · 최대 10일", "4h", dict(n=N, stop=7, tp=15, exitBelow=2, hold=60)),
                 (f"4h{N}B 같은데 + 비트 4시간 200선 위", "4h", dict(n=N, stop=7, tp=15, exitBelow=2, hold=60, btc=True)),
                 (f"1h{N} 1시간 {N}선 돌파 · 손절 -5% · 익절 +10% · 최대 2일", "1h", dict(n=N, stop=5, tp=10, hold=48)),
                 (f"1h{N}B 같은데 + 비트 1시간 200선 위", "1h", dict(n=N, stop=5, tp=10, hold=48, btc=True))]
res = {k[0]: [] for k in VARS}
# 일봉
for m in pool:
    ds = D.get(m)
    if not ds or len(ds) < 230:
        continue
    dval = {d["t"][:10]: d["v"] * d["c"] for d in ds}
    for name, tf, o in VARS:
        if tf != "1d":
            continue
        v = dict(o, tf=tf, m=m, dval=dval.get)
        res[name] += run(ds, lambda b: b["t"][:10], v, lambda b: btcD_up.get(b["t"][:10], False))
log("일봉 끝 · 짧은 봉 받는 중")
for TF in sorted({tf for _, tf, _ in VARS if tf != "1d"}):
    UNIT = 60 if TF == "1h" else 240
    bars4 = (DAYS + 100) * (24 if TF == "1h" else 6)
    btc4 = dt.fetch("KRW-BTC", UNIT, bars4)
    b4s = sma([x["c"] for x in btc4], 200)
    btc4_up = {x["t"]: (s is not None and x["c"] > s) for x, s in zip(btc4, b4s)}
    for n, m in enumerate(pool):
        if n % 20 == 0:
            log(f"{TF} {n}/{len(pool)}")
        try:
            cs = dt.fetch(m, UNIT, bars4)
        except Exception:
            continue
        if len(cs) < 260:
            continue
        dval = {d["t"][:10]: d["v"] * d["c"] for d in D.get(m, [])}
        for name, tf, o in VARS:
            if tf != TF:
                continue
            v = dict(o, tf=tf, m=m, dval=dval.get)
            res[name] += run(cs, lambda b: b["t"][:16], v, lambda b, u=btc4_up: u.get(b["t"], False))


def stats(ts):
    if not ts:
        return dict(n=0)
    ts = sorted(ts, key=lambda t: t["sell"])
    won = [t["won"] for t in ts]
    eq, peak, dd = 0, 0, 0
    for w in won:
        eq += w
        peak = max(peak, eq)
        dd = min(dd, eq - peak)
    gp, gl = sum(w for w in won if w > 0), -sum(w for w in won if w < 0)
    top5 = sum(sorted(won)[:-5]) if len(won) > 5 else 0
    q = [0, 0, 0, 0]
    for t in ts:
        k = min(3, int((datetime.fromisoformat(t["buy"][:10]) - datetime.fromisoformat(start_day)).days / (DAYS / 4)))
        q[max(k, 0)] += t["won"]
    return dict(n=len(ts), win=round(sum(1 for w in won if w > 0) / len(ts) * 100, 1), total=round(sum(won)), dd=round(dd),
                pf=round(gp / gl, 2) if gl else 99, front=round(sum(t["won"] for t in ts if t["buy"][:10] < mid_day)),
                back=round(sum(t["won"] for t in ts if t["buy"][:10] >= mid_day)), top5=round(top5),
                worse=round(sum(won) - len(ts) * AMT * 0.005), hold=round(sum(t["hold"] for t in ts) / len(ts), 1),
                q=[round(x) for x in q])


buf = io.StringIO()
w = csv.writer(buf)
w.writerow([("300·400·500이평 돌파 시험 · " if SET == "len" else "200이평 돌파 전(바로 아래) 시험 · " if SET == "pre" else "200이평 돌파 시험 · ") + f"{'업비트' if UP else '빗썸'} · {start_day}~{end_day} · 후보 {len(pool)}개(그날 거래대금 80위 안에 든 적 있는 코인) · "
            f"신호 = 그 전날 거래대금 상위 {TOPN}위 안 + 하루 거래대금 {MINVAL / 1e8:.0f}억↑ · 다음 봉 시가에 100만 원 · 비용 왕복 {COST}% · 동시 보유 제한 없음"])
w.writerow(["방법", "매매", "승률%", "총 손익(원)", "가장 크게 잃은 구간(원)", "번돈/잃은돈", "앞쪽 절반(원)", "뒤쪽 절반(원)",
            "큰 수익 5번 빼면(원)", "체결 0.5% 더 나쁘면(원)", "평균 보유(봉)", "1분기(원)", "2분기(원)", "3분기(원)", "4분기(원)"])
for name, _, _ in VARS:
    s = stats(res[name])
    if not s["n"]:
        w.writerow([name, 0])
        continue
    w.writerow([name, s["n"], s["win"], s["total"], s["dd"], s["pf"], s["front"], s["back"], s["top5"], s["worse"], s["hold"], *s["q"]])
w.writerow([])
w.writerow(["매매 기록", "코인", "산 때", "판 때", "결과", "수익률%", "손익(원)", "보유(봉)"])
for name, _, _ in VARS:
    for t in sorted(res[name], key=lambda t: t["buy"]):
        w.writerow([name.split(" ")[0], t["coin"], t["buy"], t["sell"], t["why"], round(t["pct"], 2), round(t["won"]), t["hold"]])
txt = buf.getvalue()
os.makedirs("bt_out", exist_ok=True)
fn = f"ma200_{SET}_{EX}.csv"
open(os.path.join("bt_out", fn), "w", encoding="utf-8-sig").write(txt)
print(f"===== 걸린 시간 {(time.time() - t0) / 60:.1f}분 =====")
print("===== CSV 시작 =====")
print(txt)
print("===== CSV 끝 =====")
tok, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
if tok and chat:
    try:
        requests.post(f"https://api.telegram.org/bot{tok}/sendDocument",
                      data=dict(chat_id=chat, caption=f"[{'업비트' if UP else '빗썸'}] 📊 200이평 돌파 시험 끝"),
                      files={"document": (fn, txt.encode("utf-8-sig"))}, timeout=30)
    except Exception as e:
        print("텔레그램 실패", e)
