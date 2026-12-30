"""12/28 엉아: 실제 통장 그대로 4개 합친 백테스트 (1년) — 60만 원 한 통장 · 승률 순서(스윙 → 단타 → 추세선 → 급등주) · 같은 코인 한 번만
월별 손익 · 손해 달 · 가장 나쁜 달 · 전략별 몫 · 돈 없어서 건너뛴 신호"""
import os
import sys
import time
from collections import Counter
from itertools import combinations

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import daytrade as dt  # noqa: E402
import pump  # noqa: E402
import tl_alert as ta  # noqa: E402

t0 = time.time()
DAYS = 365
S = {}


def run(kind, body):
    fn, mk, _ = app.KINDS[kind]
    return fn(mk(body), progress=lambda d, t, m: None)


def iso(t):
    return t if "T" in t else t + "T09:00:00"


r = run("pumpbt", {})
S["급등주"] = [dict(m=x["market"], a=iso(x["entryTime"]), b=iso(x["exitTime"]), pct=x["pct"]) for x in r["trades"]]
print("급등주", len(S["급등주"]), f"{(time.time() - t0) / 60:.0f}분", flush=True)
r = run("bt", {})
S["단타"] = [dict(m=x["market"], a=iso(x["entryTime"]), b=iso(x["exitTime"]), pct=x["pct"]) for x in r["trades"]]
print("단타", len(S["단타"]), f"{(time.time() - t0) / 60:.0f}분", flush=True)
r = run("swingbt", {"days": DAYS, "only": "최종 승률형"})
S["스윙"] = [dict(m=x["market"], a=iso(x["entryTime"]), b=iso(x["exitTime"]), pct=x["pct"]) for x in r["trades"]]
print("스윙", len(S["스윙"]), r.get("tradesName"), f"{(time.time() - t0) / 60:.0f}분", flush=True)

BARS = DAYS * 6 + 300
pool, names, _, note = pump.hist_pool(dict(days=DAYS, topN=9999, minValue=1e9), lambda *a: None, cap=9999)
btcup = ta.btc_up_map(dt.fetch("KRW-BTC", 240, BARS))
ta.MINVAL, ta.TOUCH = 1e9, 4
L = []
for m in pool:
    try:
        cs = dt.fetch(m, 240, BARS)
    except Exception:
        continue
    if len(cs) < 400:
        continue
    idx = {x["t"]: k for k, x in enumerate(cs)}
    tl, done = {"last": {m: cs[ta.W]["t"]}}, []
    ta.process(tl, m, m, cs, btcup, [], done=done)
    for x in done:
        ki, kj = idx[x["t"]], idx[x["tj"]]
        ka = max(range(ki - ta.W, ki - ta.L), key=lambda k: cs[k]["h"])
        if min(c["l"] for c in cs[ka:ki + 1]) / cs[ka]["h"] - 1 <= -0.15 or kj + 1 >= len(cs):
            continue
        e = cs[kj + 1]["o"]
        st, lock, pct, ex = e * 0.97, False, None, None
        for jj in range(kj + 1, min(len(cs), kj + 61)):
            c = cs[jj]
            if c["l"] <= st:
                pct, ex = min(c["o"], st) / e * 100 - 100.25, jj
                break
            if c["h"] >= e * 1.10:
                pct, ex = 9.75, jj
                break
            if not lock and c["h"] >= e * 1.05:
                lock, st = True, e * 1.02
        if pct is None:
            ex = min(len(cs) - 1, kj + 60)
            pct = cs[ex]["c"] / e * 100 - 100.25
        L.append(dict(m=m, a=cs[kj + 1]["t"], b=cs[ex]["t"], pct=pct))
start = min(x["a"] for x in S["급등주"])
S["추세선"] = [x for x in L if x["a"] >= start]
print("추세선", len(S["추세선"]), f"{(time.time() - t0) / 60:.0f}분", flush=True)


ORDER = ["스윙", "단타", "추세선", "급등주"]


def sim(cash0, amt, cap, use, comp=False, order=None):
    order = order or ORDER
    ev = []
    for k in use:
        for x in S[k]:
            ev.append((x["a"], 1, order.index(k), k, x))
            ev.append((x["b"], 0 if x["b"] > x["a"] else 2, order.index(k), k, x))   # 같은 봉에서 사고 판 건 산 다음에 팔기
    ev.sort(key=lambda e: (e[0], e[1], e[2]))
    cash, held, open_n, live = cash0, {}, {k: 0 for k in ORDER}, set()
    inv, size = 0.0, {}          # 들고 있는 것 산 금액 합 · 매매별 금액 (복리: 통장 전체 × 처음 비율)
    taken, skip, mon, by = [], {k: dict(cash=0, slot=0, coin=0) for k in ORDER}, {}, {k: [0, 0, 0.0] for k in ORDER}
    for t, kind, _, k, x in ev:
        if kind == 1:
            if id(x) in live:
                continue
            if x["m"] in held:
                skip[k]["coin"] += 1
                continue
            if open_n[k] >= cap[k]:
                skip[k]["slot"] += 1
                continue
            a_ = (cash + inv) * amt[k] / cash0 if comp else amt[k]
            if cash < a_:
                skip[k]["cash"] += 1
                continue
            cash -= a_
            inv += a_
            size[id(x)] = a_
            held[x["m"]] = id(x)
            open_n[k] += 1
            live.add(id(x))
        else:
            if id(x) not in live:
                continue
            live.discard(id(x))
            a_ = size.pop(id(x))
            inv -= a_
            won = a_ * x["pct"] / 100
            cash += a_ + won
            held.pop(x["m"], None)
            open_n[k] -= 1
            taken.append((t, k, won, x["pct"]))
            mm = t[:7]
            mon.setdefault(mm, {kk: 0.0 for kk in ORDER})[k] += won
            by[k][0] += 1
            by[k][1] += x["pct"] > 0
            by[k][2] += won
    cum = peak = dd = 0.0
    for t, k, w, _ in sorted(taken):
        cum += w
        peak = max(peak, cum)
        dd = min(dd, cum - peak)
    return taken, skip, mon, by, cum, dd


def report(title, cash0, amt, cap, use, comp=False, order=None):
    taken, skip, mon, by, cum, dd = sim(cash0, amt, cap, use, comp, order)
    w = [x for x in taken if x[2] > 0]
    out = [f"\n■ {title}",
           f"매매 {len(taken)}번 · 승률 {len(w) / max(len(taken), 1) * 100:.0f}% · 1년 손익 {cum / 10000:+.1f}만 ({cum / cash0 * 100:+.1f}%) · 최대 손실 구간 {dd / 10000:.1f}만"]
    for k in use:
        n, wn, s_ = by[k]
        sk = skip[k]
        out.append(f"  {k}: {n}번 · 승률 {wn / max(n, 1) * 100:.0f}% · {s_ / 10000:+.1f}만 · 건너뜀(돈 없음 {sk['cash']} · 칸 꽉 참 {sk['slot']} · 같은 코인 {sk['coin']})")
    neg = [m for m, v in mon.items() if sum(v.values()) < 0]
    out.append(f"  월별: 손해 달 {len(neg)} / {len(mon)}달 · 가장 나쁜 달 {min(mon, key=lambda m: sum(mon[m].values()))} {min(sum(v.values()) for v in mon.values()) / 10000:+.1f}만")
    for m in sorted(mon):
        v = mon[m]
        out.append(f"   {m}: {sum(v.values()) / 10000:+.1f}만  (" + " · ".join(f"{k} {v[k] / 10000:+.1f}" for k in use if v[k]) + ")")
    return out


AMT = dict(스윙=100000, 단타=100000, 추세선=100000, 급등주=150000)
CAP = dict(스윙=99, 단타=99, 추세선=3, 급등주=2)
NOCAP = {k: 999 for k in ORDER}
out = ["[빗썸] 실제 통장 그대로 4개 합친 백테스트 (1년 · 승률 순서 · 같은 코인 한 번만)",
       "따로 돌린 결과: " + " · ".join(f"{k} {len(v)}번 {sum(x['pct'] > 0 for x in v) / max(len(v), 1) * 100:.0f}%" for k, v in S.items())]
CAP5 = dict(CAP, 추세선=5)
NEW = ["스윙", "급등주", "단타", "추세선"]
A2 = dict(AMT, 스윙=200000, 추세선=50000)
# 12/29: 살 때 비트 일봉이 20일선보다 몇 % 위였나 · 코인 24시간 거래대금 → 필터 시험
from scanner import ema as _ema
from datetime import datetime as _D, timedelta as _T
_bd = dt.fetch_days("KRW-BTC", 420)
_c = [x["c"] for x in _bd]
_e = _ema(_c, 20)
B20 = {x["t"][:10]: (_c[k] / _e[k] - 1) * 100 for k, x in enumerate(_bd) if k >= 20}
VAL = {}
for k, v in S.items():
    for x in v:
        d = (_D.fromisoformat(x["a"][:10]) - _T(days=1)).strftime("%Y-%m-%d")
        x["b20"] = B20.get(d, 0)
        m = x["m"]
        if m not in VAL:
            try:
                cs = dt.fetch(m, 60, 400 * 24)
                VAL[m] = {c["t"][:13]: c["c"] * c["v"] for c in cs}
            except Exception:
                VAL[m] = {}
        t0_ = _D.fromisoformat(x["a"][:13] + ":00:00")
        x["val"] = sum(VAL[m].get((t0_ - _T(hours=h)).isoformat()[:13], 0) for h in range(1, 25)) / 1e8
ALL = {k: list(v) for k, v in S.items()}


def run_f(title, fb20=None, fval=None, only=None):
    for k in S:
        S[k] = [x for x in ALL[k] if (only and k not in only) or
                ((fb20 is None or x["b20"] >= fb20) and (fval is None or fval[0] <= x["val"] < fval[1]))]
    r = report(title, 600000, A2, CAP5, NEW, order=NEW)
    for k in S:
        S[k] = list(ALL[k])
    return r


# 12/30: 📶 정배열 눌림 (비트·이더·리플 1시간봉 5>25>75 + 일봉 25일선 위 + 4시간 정배열 + 1R 본전 · 1:2)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ma_1h  # noqa: E402
start_ = min(x["a"] for v in ALL.values() for x in v)
T3 = [dict(x, m=x["m"]) for x in ma_1h.trades3() if x["a"] >= start_]
vs = [x["pct"] for x in T3]
q = [sum(vs[k * len(vs) // 4:(k + 1) * len(vs) // 4]) for k in range(4)] if vs else []
out.append(f"📶 정배열 눌림 최근 1년 단독: {len(T3)}번 · 승률 {sum(v > 0 for v in vs) / max(len(vs), 1) * 100:.0f}% · 한 번 평균 {sum(vs) / max(len(vs), 1):+.2f}% · 4구간 {' / '.join(f'{x:+.0f}' for x in q)}"
           + " · 코인별 " + " ".join(f"{c[4:]} {sum(1 for x in T3 if x['m'] == c)}번 {sum(x['pct'] for x in T3 if x['m'] == c):+.0f}%" for c in ("KRW-BTC", "KRW-ETH", "KRW-XRP")))
for k_ in range(1, 13):
    pass
ORDER.append("정배열")
S["정배열"] = T3
for amt_b, cap_b, pri in ((100000, 3, ["스윙", "정배열", "급등주", "단타", "추세선"]), (200000, 3, ["스윙", "정배열", "급등주", "단타", "추세선"]),
                          (100000, 3, ["스윙", "급등주", "단타", "추세선", "정배열"]), (50000, 3, ["스윙", "급등주", "단타", "추세선", "정배열"])):
    CAP5["정배열"] = cap_b
    for cash0 in (600000, 1000000):
        out += report(f"4개 + 📶 정배열 눌림 ({amt_b // 10000}만 × {cap_b}칸 · {'2번째' if pri[1] == '정배열' else '맨 뒤'}로 삼) · {cash0 // 10000}만", cash0, dict(A2, 정배열=amt_b), CAP5, pri, order=pri)
S.pop("정배열", None)
out += report("⭐ 지금 4개만 · 60만", 600000, A2, CAP5, NEW, order=NEW)
out += report("⭐ 지금 4개만 · 100만", 1000000, A2, CAP5, NEW, order=NEW)
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
