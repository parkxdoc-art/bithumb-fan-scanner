"""12/25 엉아: 빗썸 🚀 급등주(실전 규칙) + 📐 4시간봉 추세선(10억↑·터치 4↑·깊이 -15%·손절 -3%·익절 +6%)을 같이 쓰면
- 같은 날 / 같은 코인 / 같은 시간에 겹쳐 들고 있는 경우가 얼마나 있나
- 둘 다 합친 성적 (급등주 기간 1년에 맞춰서)"""
import os
import sys
import time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import daytrade as dt  # noqa: E402
import pump  # noqa: E402
import tl_alert as ta  # noqa: E402

t0 = time.time()
fn, mk, _ = app.KINDS["pumpbt"]
res = fn(mk({}), progress=lambda d, t, m: None)
P = [dict(m=x["market"], a=x["entryTime"], b=x["exitTime"], pct=x["pct"], why=x["why"]) for x in res["trades"]]
print(f"급등주 {len(P)}번 ({res['tradesName']}) · {(time.time() - t0) / 60:.0f}분", flush=True)
start = min(x["a"] for x in P)

DAYS, COST = 730, 0.25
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
        st, tg, pct, ex = e * 0.97, e * 1.06, None, None
        for jj in range(kj + 1, min(len(cs), kj + 61)):
            c = cs[jj]
            if c["l"] <= st:
                pct, ex = (min(c["o"], st) if jj > kj + 1 else st) / e * 100 - 100 - COST, jj
                break
            if c["h"] >= tg:
                pct, ex = (max(c["o"], tg) if jj > kj + 1 else tg) / e * 100 - 100 - COST, jj
                break
        if pct is None:
            ex = min(len(cs) - 1, kj + 60)
            pct = cs[ex]["c"] / e * 100 - 100 - COST
        # 4시간봉 끝 시각 = 시작 + 4시간
        L.append(dict(m=m, a=cs[kj + 1]["t"], b=cs[ex]["t"], pct=pct))
L2 = [x for x in L if x["a"] >= start]
print(f"추세선 2년 {len(L)}번 · 급등주 기간({start[:10]}~) {len(L2)}번", flush=True)

day = lambda t: t[:10]
pd, ld = Counter(day(x["a"]) for x in P), Counter(day(x["a"]) for x in L2)
same_day = sorted(set(pd) & set(ld))
same_coin_day = [(x, y) for x in P for y in L2 if x["m"] == y["m"] and day(x["a"]) == day(y["a"])]
hold_both = [(x, y) for x in P for y in L2 if x["m"] == y["m"] and x["a"] <= y["b"] and y["a"] <= x["b"]]
any_ov = [(x, y) for x in P for y in L2 if x["a"] <= y["b"] and y["a"] <= x["b"]]
# 동시에 몇 개를 들고 있었나 (급등주 + 추세선)
ev = sorted([(x["a"], 1, "P") for x in P] + [(x["b"], -1, "P") for x in P] + [(x["a"], 1, "L") for x in L2] + [(x["b"], -1, "L") for x in L2])
cur = Counter()
mx = Counter()
for t, d, k in ev:
    cur[k] += d
    tot = cur["P"] + cur["L"]
    mx["all"] = max(mx["all"], tot)
    mx["L"] = max(mx["L"], cur["L"])
    mx["P"] = max(mx["P"], cur["P"])


def st_(xs):
    ws = [x["pct"] for x in xs]
    return f"{len(ws)}번 · 승률 {sum(w > 0 for w in ws) / max(len(ws), 1) * 100:.0f}% · 평균 {sum(ws) / max(len(ws), 1):+.2f}% · 합 {sum(ws):+.0f}%"


out = ["[빗썸] 🚀 급등주 + 📐 추세선 겹침 확인 (급등주 백테스트 기간 기준)",
       f"🚀 급등주: {st_(P)}",
       f"📐 추세선: {st_(L2)}",
       f"신호(매수) 나온 날: 급등주 {len(pd)}일 · 추세선 {len(ld)}일 · 둘 다 나온 날 {len(same_day)}일",
       f"같은 날 같은 코인: {len(same_coin_day)}번 · 같은 코인을 같은 시간에 둘 다 들고 있음: {len(hold_both)}번",
       f"(코인 상관없이) 급등주 보유 중에 추세선도 보유: {len(any_ov)}쌍",
       f"동시에 들고 있던 최대 개수: 급등주 {mx['P']} · 추세선 {mx['L']} · 합쳐서 {mx['all']}"]
for x, y in hold_both[:10]:
    out.append(f"  · 같은 코인 {x['m']}: 급등주 {x['a'][5:16]}~{x['b'][5:16]} {x['pct']:+.1f}% / 추세선 {y['a'][5:16]}~{y['b'][5:16]} {y['pct']:+.1f}%")
for d in same_day[:40]:
    out.append(f"  · {d}: 급등주 " + ", ".join(f"{x['m'][4:]} {x['pct']:+.1f}%" for x in P if day(x["a"]) == d)
               + " / 추세선 " + ", ".join(f"{x['m'][4:]} {x['pct']:+.1f}%" for x in L2 if day(x["a"]) == d))
mo = {}
for k, xs in (("P", P), ("L", L2)):
    for x in xs:
        mo.setdefault(x["a"][:7], Counter())[k] += x["pct"]
        mo[x["a"][:7]][k + "n"] += 1
out.append("월별 (합 % · 번): 급등주 / 추세선")
for k in sorted(mo):
    v = mo[k]
    out.append(f"  {k}: {v['P']:+.0f}% ({v['Pn']}번) / {v['L']:+.0f}% ({v['Ln']}번)")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
