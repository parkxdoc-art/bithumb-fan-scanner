"""12/24 엉아 아이디어 시험: 4시간봉 하락 추세선 돌파 + RSI 과매도 + 상승 다이버전스
- 추세선: 하락 구간 최고점(A)에서 그 뒤 고점들 위를 지나는 선 (꼬리=고가 / 몸통=시가·종가 중 큰 값 두 가지)
  = A에서 그은 선 중 그 뒤 봉을 하나도 안 넘는 가장 완만한 선 (= 고점 B에 닿는 선) · 기울기가 내려가야 함
- 다이버전스: A 이후 저점 2개 — 가격은 더 낮은 저점, RSI(14)는 더 높은 저점, 첫 저점 RSI 30 아래(과매도)
- 진입: 4시간봉 종가가 추세선 위로 마감 → 다음 봉 시가 · 손절: 다이버전스 저점 -1%
- 익절: 손절 거리(R)의 1.5·2·3배 / 본전 올리기 + 최고가 추적 · 최대 10일
- 편향 빼기: 그날그날 거래대금 상위 60위 안 + 그 시각 24h 거래대금 30억↑ 코인만 · 비용 왕복 0.25%"""
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests  # noqa: E402
import daytrade as dt  # noqa: E402
import pump  # noqa: E402

DAYS = 730
BARS = DAYS * 6 + 300
P = dict(days=DAYS, topN=60, minValue=3e9)
EX = dt.scanner.EXCHANGE
t0 = time.time()
pool, names, _, note = pump.hist_pool(P, lambda *a: None)
BTC = dt.fetch("KRW-BTC", 240, BARS)


def ema(x, n):
    k, out, e = 2 / (n + 1), [], None
    for v in x:
        e = v if e is None else e + k * (v - e)
        out.append(e)
    return out


_bc = [x["c"] for x in BTC]
_be = ema(_bc, 50)
BTCUP = {x["t"]: _bc[i] > _be[i] for i, x in enumerate(BTC)}
print(f"{EX} 코인 {len(pool)}개 · {note}", flush=True)


def rsi(c, n=14):
    out = [None] * len(c)
    g = l = 0.0
    for i in range(1, len(c)):
        d = c[i] - c[i - 1]
        up, dn = max(d, 0), max(-d, 0)
        if i <= n:
            g += up / n
            l += dn / n
            if i == n:
                out[i] = 100 - 100 / (1 + g / l) if l else 100
        else:
            g = (g * (n - 1) + up) / n
            l = (l * (n - 1) + dn) / n
            out[i] = 100 - 100 / (1 + g / l) if l else 100
    return out


L, W, DIV = 3, 180, 40
COST = 0.25
TPS = [("익절 1.5R", 1.5, False), ("익절 2R", 2, False), ("익절 3R", 3, False), ("본전 올리고 최고가 -2R 추적", None, True)]
TPS = [("익절 2R", 2, False), ("익절 3R", 3, False), ("본전 올리고 최고가 -2R 추적", None, True)]
res = {}
for n, m in enumerate(pool):
    try:
        cs = dt.fetch(m, 240, BARS)
    except Exception:
        continue
    if len(cs) < 400:
        continue
    o = [x["o"] for x in cs]
    h = [x["h"] for x in cs]
    lo = [x["l"] for x in cs]
    c = [x["c"] for x in cs]
    v = [x["v"] for x in cs]
    R = rsi(c)
    E20 = ema(c, 20)
    piv_lo = [i for i in range(L, len(cs) - L) if lo[i] == min(lo[i - L:i + L + 1])]
    for src in ("꼬리", "몸통"):
        sh = h if src == "꼬리" else [max(a, b) for a, b in zip(o, c)]
        busy = -1
        for i in range(W, len(cs) - 2):
            if i <= busy:
                continue
            # 그 시각 24h 거래대금 30억↑ + 전날 거래대금 순위 60위 안 (미래 정보 안 씀)
            if sum(c[k] * v[k] for k in range(i - 5, i + 1)) < 3e9 or not pump.day_rank_ok(cs[i]["t"], m, 60):
                continue
            a = max(range(i - W, i - L), key=lambda k: sh[k])
            if a > i - 12 or sh[a] != max(sh[max(0, a - L):a + L + 1]):
                continue
            s, b = max(((sh[j] - sh[a]) / (j - a), j) for j in range(a + 1, i))
            if s >= 0 or b - a < 6:
                continue
            line = sh[a] + s * (i - a)
            if c[i] <= line:
                continue
            # 12/24 5차: 터치 수 — 선 1% 안까지 닿은 고점(3봉 이상 떨어진 것만 따로 셈 · A 포함)
            tch, lastt = 0, -99
            for j in range(a, i):
                if sh[j] >= (sh[a] + s * (j - a)) * 0.99 and j - lastt >= 3:
                    tch += 1
                    lastt = j
            if tch < 3:
                continue
            # 상승 다이버전스 (A 이후, 최근 40봉 안, 확정된 저점만)
            pl = [k for k in piv_lo if a < k <= i - L and k >= i - DIV]
            ok = None
            for k2 in reversed(pl):
                for k1 in reversed([k for k in piv_lo if a < k < k2 - 4 and k >= k2 - 40]):
                    if lo[k2] < lo[k1] and R[k2] is not None and R[k1] is not None and R[k2] > R[k1] and R[k1] < 30:
                        ok = (k1, k2)
                        break
                if ok:
                    break
            div = bool(ok)          # 5차: 다이버전스 없어도 기록 (있을 때·없을 때 비교)
            # 12/24 3차: 돌파 뒤 '되돌림 확인' — 최대 12봉(2일) 안에 저가가 추세선 +1% 안까지 내려왔다가 종가는 선 위로 마감한 봉(j)
            #            → 다음 봉 시가에 진입 · 그 전에 종가가 선 -1% 아래로 마감하면 취소(가짜 돌파)
            j0 = None
            for j in range(i + 1, min(len(cs) - 2, i + 13)):
                ln = sh[a] + s * (j - a)
                if c[j] < ln * 0.99:
                    break
                if lo[j] <= ln * 1.01 and c[j] >= ln:
                    j0 = j
                    break
            entries = [("돌파 바로", i)] + ([("되돌림 확인", j0)] if j0 is not None else [])
            vr = v[i] / (sum(v[i - 20:i]) / 20 or 1)
            for em, j0 in entries:
              e = o[j0 + 1]
              lnj = sh[a] + s * (j0 - a)
              for sm, stop in (("선 -0.5%", lnj * 0.995), ("고정 -1.5%", e * 0.985), ("고정 -3%", e * 0.97)):
                if e <= stop or (e - stop) / e > 0.2:
                    continue
                rr = e - stop
                for nm, tp, trail in TPS:
                    st, peak, ex, why = stop, e, None, None
                    for jj in range(j0 + 1, min(len(cs), j0 + 61)):
                        if lo[jj] <= st:
                            ex, why = min(o[jj], st) if jj > j0 + 1 else st, ("본전·추적" if st >= e else "손절")
                            break
                        if tp and h[jj] >= e + tp * rr:
                            ex, why = max(o[jj], e + tp * rr) if jj > j0 + 1 else e + tp * rr, "익절"
                            break
                        peak = max(peak, h[jj])
                        if trail:
                            if peak >= e + rr:
                                st = max(st, e)
                            st = max(st, peak - 2 * rr)
                    if ex is None:
                        ex, why = c[min(len(cs) - 1, j0 + 60)], "10일 정리"
                    pct = (ex / e - 1) * 100 - COST
                    res.setdefault((src, em, sm, nm), []).append(dict(t=cs[i]["t"], m=m, pct=pct, why=why, btc=BTCUP.get(cs[i]["t"], False), vol=vr, tch=tch, div=div))
            busy = i + 6
    if n % 25 == 0:
        print(f"{n}/{len(pool)} {int(time.time() - t0)}초", flush=True)

FILT = []
for _n in (3, 4, 5):
    FILT += [(f"터치{_n}↑", (lambda n: lambda x: x["tch"] >= n)(_n)),
             (f"터치{_n}↑+다이버", (lambda n: lambda x: x["tch"] >= n and x["div"])(_n)),
             (f"터치{_n}↑+비트·거래량", (lambda n: lambda x: x["tch"] >= n and x["btc"] and x["vol"] >= 2)(_n)),
             (f"터치{_n}↑+다이버+비트·거래량", (lambda n: lambda x: x["tch"] >= n and x["div"] and x["btc"] and x["vol"] >= 2)(_n))]
out = [f"[{'업비트' if EX == 'upbit' else '빗썸'}] 🧪 추세선 돌파 5차: 터치 3·4·5번 뒤 돌파 (편향 뺀 {DAYS // 365}년 · 한 번 100만 원 · 비용 0.25%)"]
best = []
for key in sorted(res):
    src, em, sm, nm = key
    for fn, f in FILT:
        ts = sorted([x for x in res[key] if f(x)], key=lambda x: x["t"])
        if len(ts) < 5:
            continue
        ws = [x["pct"] * 1e4 for x in ts]
        pos = sum(w for w in ws if w > 0)
        neg = -sum(w for w in ws if w <= 0)
        half = len(ws) // 2
        line = (f"{src}·{em}·{sm}·{nm}·{fn}: {len(ts)}번 · 승률 {sum(w > 0 for w in ws) / len(ws) * 100:.0f}% · 총 {sum(ws) / 1e4:+.0f}만 · "
                f"번돈/잃은돈 {pos / max(neg, 1):.2f} · 앞/뒤 {sum(ws[:half]) / 1e4:+.0f}/{sum(ws[half:]) / 1e4:+.0f}만 · 큰 수익 5번 빼면 {sum(sorted(ws)[:-5]) / 1e4:+.0f}만")
        out.append(line)
txt = "\n".join(out)
print("===== 결과 =====\n" + txt + f"\n({(time.time() - t0) / 60:.0f}분)")
tok, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
if tok and chat:
    requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", data=dict(chat_id=chat, text=txt[:4000], parse_mode="HTML"), timeout=10)
