"""12/25 엉아: 📐 지금 추세선 규칙(빗썸 4시간봉)에 급등주처럼 '+X% 찍으면 그 뒤엔 +Y% 아래로 오면 정리' 붙여 보기 (2년)
봉 안 순서는 보수적으로: ① 지금 손절선(또는 지키는 선) 먼저 확인 → ② 익절 → ③ 이 봉 고가로 '찍었나' 갱신 (지키는 선은 다음 봉부터)"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import pump  # noqa: E402
import tl_alert as ta  # noqa: E402

DAYS, COST, HOLD = 730, 0.25, 60
BARS = DAYS * 6 + 300
t0 = time.time()
pool, names, _, note = pump.hist_pool(dict(days=DAYS, topN=9999, minValue=1e9), lambda *a: None, cap=9999)
btcup = ta.btc_up_map(dt.fetch("KRW-BTC", 240, BARS))
ta.use_live()
LOCKS = [None, (4, 1), (5, 2), (5, 1), (5, 3), (6, 2), (6, 3), (7, 3), (8, 4)]
TPS = [5, 6, 8, 10, 15, None]
R = {}


def sim(cs, kj, tp, lock, sl=3):
    e = cs[kj + 1]["o"]
    st, armed, peak = e * (1 - sl / 100), False, e
    for jj in range(kj + 1, min(len(cs), kj + HOLD + 1)):
        x = cs[jj]
        if x["l"] <= st:
            px = min(x["o"], st) if jj > kj + 1 else st
            return px / e * 100 - 100 - COST, ("지키기" if armed else "손절")
        if tp and x["h"] >= e * (1 + tp / 100):
            px = max(x["o"], e * (1 + tp / 100)) if jj > kj + 1 else e * (1 + tp / 100)
            return px / e * 100 - 100 - COST, "익절"
        peak = max(peak, x["h"])
        if lock and not armed and peak >= e * (1 + lock[0] / 100):
            armed, st = True, max(st, e * (1 + lock[1] / 100))
    return cs[min(len(cs) - 1, kj + HOLD)]["c"] / e * 100 - 100 - COST, "10일 정리"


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
        kj = idx[x["tj"]]
        if kj + 1 >= len(cs):
            continue
        for tp in TPS:
            for lk in LOCKS:
                if lk and tp and lk[0] >= tp:
                    continue
                R.setdefault((tp, lk), []).append((x["t"], *sim(cs, kj, tp, lk)))
out = [f"[빗썸] 📐 추세선 + 수익 지키기 (2년 · 손절 -3% · 한 번 100만 · 비용 0.25%)"]
for (tp, lk), rows in R.items():
    rows.sort()
    ws = [r[1] * 1e4 for r in rows]
    eq = pk = dd = 0
    for w in ws:
        eq += w
        pk = max(pk, eq)
        dd = min(dd, eq - pk)
    h = len(ws) // 2
    why = {k: sum(r[2] == k for r in rows) for k in ("익절", "지키기", "손절", "10일 정리")}
    out.append(f"익절 {'+%d%%' % tp if tp else '없음'} · {'지키기 +%d%%→+%d%%' % lk if lk else '지키기 없음'}: {len(ws)}번 · 승률 {sum(w > 0 for w in ws) / len(ws) * 100:.0f}% · "
               f"총 {sum(ws) / 1e4:+.0f}만 · 앞/뒤 {sum(ws[:h]) / 1e4:+.0f}/{sum(ws[h:]) / 1e4:+.0f}만 · 최대낙폭 {dd / 1e4:.0f}만 · "
               + " ".join(f"{k} {v}" for k, v in why.items()))
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
