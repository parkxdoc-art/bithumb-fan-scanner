"""12/25 엉아: 📐 빗썸 4시간봉 추세선(10억↑·터치 4↑·깊이 -15%·-3%/+6%)을 '동시에 N칸'으로 묶었을 때
칸이 꽉 차면 어떤 걸 고를지(우선순위 규칙)별로 성적 비교 · 2년"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import pump  # noqa: E402
import tl_alert as ta  # noqa: E402

DAYS, COST = 730, 0.25
BARS = DAYS * 6 + 300
t0 = time.time()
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
        depth = (min(c["l"] for c in cs[ka:ki + 1]) / cs[ka]["h"] - 1) * 100
        if depth <= -15 or kj + 1 >= len(cs):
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
        v = [y["v"] for y in cs]
        L.append(dict(m=m, a=cs[kj + 1]["t"], b=cs[ex]["t"], pct=pct, depth=depth, tch=x.get("tch") or 0,
                      vr=v[ki] / (sum(v[ki - 20:ki]) / 20 or 1),
                      val=sum(cs[k]["c"] * v[k] for k in range(kj - 5, kj + 1)),
                      d7=(cs[kj]["c"] / cs[kj - 42]["c"] - 1) * 100))
L.sort(key=lambda x: x["a"])
print(f"추세선 {len(L)}번 · {(time.time() - t0) / 60:.0f}분", flush=True)
RULES = [("먼저 온 순 (같은 봉이면 코인 이름순)", lambda x: (x["m"],)),
         ("하락 깊이 얕은 것 먼저", lambda x: (-x["depth"],)),
         ("터치 많은 것 먼저", lambda x: (-x["tch"], -x["depth"])),
         ("거래대금 큰 것 먼저", lambda x: (-x["val"],)),
         ("돌파 거래량 배수 큰 것 먼저", lambda x: (-x["vr"],)),
         ("7일 덜 오른 것 먼저", lambda x: (x["d7"],))]


def run(slots, key):
    held, took = [], []
    for a in sorted({x["a"] for x in L}):
        held = [h for h in held if h["b"] >= a and h["b"] != a] if True else held
        held = [h for h in held if h["b"] > a]
        cand = sorted([x for x in L if x["a"] == a and all(h["m"] != x["m"] for h in held)], key=key)
        for x in cand:
            if len(held) < slots:
                held.append(x)
                took.append(x)
    return took


def st_(xs):
    ws = [x["pct"] * 1e4 for x in xs]
    if not ws:
        return "0번"
    eq = pk = dd = 0
    for w in ws:
        eq += w
        pk = max(pk, eq)
        dd = min(dd, eq - pk)
    h = len(ws) // 2
    return (f"{len(ws)}번 · 승률 {sum(w > 0 for w in ws) / len(ws) * 100:.0f}% · 총 {sum(ws) / 1e4:+.0f}만 · 앞/뒤 {sum(ws[:h]) / 1e4:+.0f}/{sum(ws[h:]) / 1e4:+.0f}만 · "
            f"최대낙폭 {dd / 1e4:.0f}만")


out = [f"[빗썸] 📐 추세선 칸 수 · 고르는 규칙 (2년 · 한 칸 100만 · 비용 0.25%)", f"칸 제한 없음: {st_(L)}"]
for slots in (3, 5):
    for nm, key in RULES:
        out.append(f"{slots}칸 · {nm}: {st_(run(slots, key))}")
# 칸이 꽉 차서 못 산 신호가 몇 번이었나
for slots in (3, 5):
    t = run(slots, RULES[0][1])
    out.append(f"{slots}칸일 때 칸이 꽉 차서 못 산 신호: {len(L) - len(t)}번")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
