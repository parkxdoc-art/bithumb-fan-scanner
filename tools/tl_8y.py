"""12/25 밤: 📐 추세선(지금 알림 규칙: 빗썸 4시간봉 · 10억↑ · 터치 4↑ · 깊이 -15% · 익절 +10% · +5%→+2% 지키기)도 8년으로 확인"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import pump  # noqa: E402
import tl_alert as ta  # noqa: E402

DAYS = 2920
BARS = DAYS * 6 + 300
t0 = time.time()
pool, names, _, note = pump.hist_pool(dict(days=DAYS, topN=9999, minValue=1e9), lambda *a: None, cap=9999)
btcup = ta.btc_up_map(dt.fetch("KRW-BTC", 240, BARS))
ta.use_live()
T = []
for m in pool:
    try:
        cs = dt.fetch(m, 240, BARS)
    except Exception:
        continue
    if len(cs) < 400:
        continue
    tl, done = {"last": {m: cs[ta.W]["t"]}}, []
    ta.process(tl, m, m, cs, btcup, [], done=done)
    T += done
T.sort(key=lambda x: x["tj"])
for x in T:
    print("TRADE", x["tj"], x["m"], round(x["pct"], 3), x.get("why"))
ws = [x["pct"] * 1e4 for x in T]
eq = pk = dd = 0
for w in ws:
    eq += w
    pk = max(pk, eq)
    dd = min(dd, eq - pk)
yrs = {}
for x in T:
    yrs[x["tj"][:4]] = yrs.get(x["tj"][:4], 0) + x["pct"] * 1e4
print("===== 결과 =====")
print(f"[빗썸] 📐 추세선 8년 (코인 {len(pool)}개 · 한 번 100만): {len(ws)}번 · 승률 {sum(w > 0 for w in ws) / max(len(ws), 1) * 100:.0f}% · 총 {sum(ws) / 1e4:+.0f}만 · 최대낙폭 {dd / 1e4:.0f}만 · "
      f"해마다(달력) {' '.join(f'{y}:{v / 1e4:+.0f}' for y, v in sorted(yrs.items()))} ({(time.time() - t0) / 60:.0f}분)")
