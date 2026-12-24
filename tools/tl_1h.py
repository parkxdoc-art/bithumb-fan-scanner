"""12/25 엉아: 📐 추세선 돌파를 1시간봉으로 (빗썸) — 신호 횟수 늘리기
같은 규칙을 봉 개수 그대로 1시간봉에: 추세선 180봉(7.5일) · 터치 5↑ · 거래량 2배 · 비트 1시간봉 50EMA 위 · 되돌림 확인
거래대금: 최근 6시간 2.5억↑(=24시간 10억 꼴) · 하락 깊이 조건 여러 개 · 손절 -3%/-5% · 익절 3~10% · 최대 10일(240봉)"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import pump  # noqa: E402
import tl_alert as ta  # noqa: E402

DAYS, COST = 365, 0.25
BARS = DAYS * 24 + 300
t0 = time.time()
pool, names, _, note = pump.hist_pool(dict(days=DAYS, topN=9999, minValue=1e9), lambda *a: None, cap=9999)
btcup = ta.btc_up_map(dt.fetch("KRW-BTC", 60, BARS))
ta.MINVAL, ta.TOUCH, ta.WAITB = 2.5e8, 5, 24
STOPS, TPS, HOLD = (3, 5), (3, 4, 5, 6, 7, 8, 10), 240
DEP = (None, 10, 15, 20)
R = {}
for n, m in enumerate(pool):
    try:
        cs = dt.fetch(m, 60, BARS)
    except Exception:
        continue
    if len(cs) < 600:
        continue
    idx = {x["t"]: k for k, x in enumerate(cs)}
    tl, done = {"last": {m: cs[ta.W]["t"]}}, []
    ta.process(tl, m, m, cs, btcup, [], done=done)
    for x in done:
        ki, kj = idx[x["t"]], idx[x["tj"]]
        if kj + 1 >= len(cs):
            continue
        ka = max(range(ki - ta.W, ki - ta.L), key=lambda k: cs[k]["h"])
        depth = (min(c["l"] for c in cs[ka:ki + 1]) / cs[ka]["h"] - 1) * 100
        e = cs[kj + 1]["o"]
        for sl in STOPS:
            for tp in TPS:
                st, tg, pct = e * (1 - sl / 100), e * (1 + tp / 100), None
                for jj in range(kj + 1, min(len(cs), kj + HOLD + 1)):
                    c = cs[jj]
                    if c["l"] <= st:
                        pct = (min(c["o"], st) if jj > kj + 1 else st) / e * 100 - 100 - COST
                        break
                    if c["h"] >= tg:
                        pct = (max(c["o"], tg) if jj > kj + 1 else tg) / e * 100 - 100 - COST
                        break
                if pct is None:
                    pct = cs[min(len(cs) - 1, kj + HOLD)]["c"] / e * 100 - 100 - COST
                for d in DEP:
                    if d is None or depth > -d:
                        R.setdefault((d, sl, tp), []).append((x["t"], pct))
    if n % 50 == 0:
        print(f"{n}/{len(pool)} {int(time.time() - t0)}초", flush=True)
out = [f"[{'업비트' if dt.scanner.EXCHANGE == 'upbit' else '빗썸'}] 📐 추세선 1시간봉 (편향 뺀 1년 · 100만 · 비용 0.25%)"]
for key in sorted(R, key=lambda k: (k[0] or 0, k[1], k[2])):
    d, sl, tp = key
    ws = [p * 1e4 for _, p in sorted(R[key])]
    pos = sum(w for w in ws if w > 0)
    neg = -sum(w for w in ws if w <= 0)
    eq = pk = dd = 0
    for w in ws:
        eq += w
        pk = max(pk, eq)
        dd = min(dd, eq - pk)
    hf = len(ws) // 2
    out.append(f"{'깊이 -%d%% 이내' % d if d else '깊이 조건 없음'} · 손절 -{sl}% · 익절 +{tp}%: {len(ws)}번 · 승률 {sum(w > 0 for w in ws) / len(ws) * 100:.0f}% · "
               f"총 {sum(ws) / 1e4:+.0f}만 · 번돈/잃은돈 {pos / max(neg, 1):.2f} · 앞/뒤 {sum(ws[:hf]) / 1e4:+.0f}/{sum(ws[hf:]) / 1e4:+.0f}만 · "
               f"큰5빼면 {sum(sorted(ws)[:-5]) / 1e4:+.0f}만 · 최대낙폭 {dd / 1e4:.0f}만")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
