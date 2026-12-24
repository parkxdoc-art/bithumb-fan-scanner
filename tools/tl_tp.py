"""12/25 엉아: 📐 추천 조합에서 익절 % 바꿔 보기 (손절 -3% 그대로)
업비트 = 지금 규칙(60위+30억)·터치 4↑·깊이 -15% / 빗썸 = 10억↑·터치 5↑·깊이 -15%"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import pump  # noqa: E402
import tl_alert as ta  # noqa: E402

UP = dt.scanner.EXCHANGE == "upbit"
DAYS, COST = 730, 0.25
BARS = DAYS * 6 + 300
t0 = time.time()
pool, names, _, note = pump.hist_pool(dict(days=DAYS, topN=9999, minValue=1e9), lambda *a: None, cap=9999)
btcup = ta.btc_up_map(dt.fetch("KRW-BTC", 240, BARS))
ta.MINVAL, ta.TOUCH = (3e9, 4) if UP else (1e9, 5)
TPS = (3, 4, 5, 6, 7, 8, 10)
R = {tp: [] for tp in TPS}
for n, m in enumerate(pool):
    try:
        cs = dt.fetch(m, 240, BARS)
    except Exception:
        continue
    if len(cs) < 400:
        continue
    idx = {x["t"]: k for k, x in enumerate(cs)}
    tl, done = {"last": {m: cs[ta.W]["t"]}}, []
    ta.process(tl, m, m, cs, btcup, [], gate=(lambda t, mm: pump.day_rank_ok(t, mm, 60)) if UP else None, done=done)
    for x in done:
        ki, kj = idx[x["t"]], idx[x["tj"]]
        ka = max(range(ki - ta.W, ki - ta.L), key=lambda k: cs[k]["h"])
        low = min(c["l"] for c in cs[ka:ki + 1])
        if low / cs[ka]["h"] - 1 <= -0.15:
            continue
        e = cs[kj + 1]["o"]
        for tp in TPS:
            st, tg, pct = e * 0.97, e * (1 + tp / 100), None
            for jj in range(kj + 1, min(len(cs), kj + 61)):
                c = cs[jj]
                if c["l"] <= st:
                    pct = (min(c["o"], st) if jj > kj + 1 else st) / e * 100 - 100 - COST
                    break
                if c["h"] >= tg:
                    pct = (max(c["o"], tg) if jj > kj + 1 else tg) / e * 100 - 100 - COST
                    break
            if pct is None:
                pct = cs[min(len(cs) - 1, kj + 60)]["c"] / e * 100 - 100 - COST
            R[tp].append((x["t"], pct))
out = [f"[{'업비트 · 지금 규칙 · 터치 4↑' if UP else '빗썸 · 10억↑ · 터치 5↑'} · 깊이 -15%] 익절 % 바꿔 보기 (손절 -3% · 2년 · 100만)"]
for tp in TPS:
    ws = [p * 1e4 for _, p in sorted(R[tp])]
    pos = sum(w for w in ws if w > 0)
    neg = -sum(w for w in ws if w <= 0)
    eq = pk = dd = 0
    for w in ws:
        eq += w
        pk = max(pk, eq)
        dd = min(dd, eq - pk)
    hf = len(ws) // 2
    out.append(f"익절 +{tp}%: {len(ws)}번 · 승률 {sum(w > 0 for w in ws) / len(ws) * 100:.0f}% · 총 {sum(ws) / 1e4:+.0f}만 · 번돈/잃은돈 {pos / max(neg, 1):.2f} · "
               f"앞/뒤 {sum(ws[:hf]) / 1e4:+.0f}/{sum(ws[hf:]) / 1e4:+.0f}만 · 최대낙폭 {dd / 1e4:.0f}만")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
