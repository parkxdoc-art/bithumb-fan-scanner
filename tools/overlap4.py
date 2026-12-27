"""12/27 엉아: 빗썸 스윙·단타·급등주·추세선 4개를 1년 같이 돌리면 같은 날 매수가 몇 번 겹치나 + 동시에 몇 개 들고 있나 (한 번 100만 원 기준 필요한 돈)"""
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
                pct, ex = st / e * 100 - 100.25, jj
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

day = lambda t: t[:10]
D = {k: Counter(day(x["a"]) for x in v) for k, v in S.items()}
out = ["[빗썸] 스윙·단타·급등주·추세선 같은 날 매수 겹침 (1년)"]
for k, v in S.items():
    out.append(f"{k}: 매수 {len(v)}번 · 매수한 날 {len(D[k])}일")
alld = Counter()
for k in D:
    for d in D[k]:
        alld[d] += 1
buy_days = Counter()
for v in S.values():
    for x in v:
        buy_days[day(x["a"])] += 1
out.append(f"매수가 있던 날 합계 {len(buy_days)}일 · 그중 2번 이상 산 날 {sum(1 for c in buy_days.values() if c >= 2)}일 · 3번↑ {sum(1 for c in buy_days.values() if c >= 3)}일 · 하루 최대 {max(buy_days.values())}번")
out.append(f"두 전략 이상 같은 날 산 날 {sum(1 for c in alld.values() if c >= 2)}일 · 세 전략↑ {sum(1 for c in alld.values() if c >= 3)}일 · 네 전략 {sum(1 for c in alld.values() if c >= 4)}일")
for a, b in combinations(S, 2):
    out.append(f"  {a}+{b} 같은 날: {len(set(D[a]) & set(D[b]))}일")
same = [(a, b, x["m"]) for a, b in combinations(S, 2) for x in S[a] for y in S[b] if x["m"] == y["m"] and x["a"] <= y["b"] and y["a"] <= x["b"]]
out.append(f"같은 코인을 두 전략이 동시에 들고 있던 경우: {len(same)}번 (실전에선 한 번만 삼)")
for a, b, m in same[:15]:
    out.append(f"  · {m}: {a} + {b}")
ev = sorted([(x["a"], 1) for v in S.values() for x in v] + [(x["b"], -1) for v in S.values() for x in v], key=lambda e: (e[0], e[1]))
cur = mx = 0
hist = Counter()
for t, d in ev:
    cur += d
    mx = max(mx, cur)
out.append(f"동시에 들고 있던 최대 개수: {mx}개 → 한 번 100만 원이면 최대 {mx * 100}만 원 필요")
# 하루 단위로 보유 개수 분포
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
