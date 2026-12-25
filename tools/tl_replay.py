"""12/24 확인: 실제 알림 코드(tl_alert.process)를 과거 2년 4시간봉에 봉 하나씩 그대로 돌려서
백테스트(tools/tl_bt.py · 꼬리·되돌림 확인·고정 -3%·익절 2R·터치5↑+비트·거래량)와 같은 결과가 나오는지 확인"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import pump  # noqa: E402
import tl_alert as ta  # noqa: E402

DAYS = 730
BARS = DAYS * 6 + 300
t0 = time.time()
LIVE = os.environ.get("TL_LIVE", "1") == "1"   # 12/25: 지금 알림 규칙(빗썸 10억·터치 4·깊이 -15%)으로
if LIVE:
    ta.use_live()
pool, names, _, note = pump.hist_pool(dict(days=DAYS, topN=9999 if LIVE else 60, minValue=1e9 if LIVE else 3e9), lambda *a: None, cap=9999 if LIVE else 260)
btcup = ta.btc_up_map(dt.fetch("KRW-BTC", 240, BARS))
done, nmsg = [], 0
for n, m in enumerate(pool):
    try:
        cs = dt.fetch(m, 240, BARS)
    except Exception:
        continue
    if len(cs) < 400:
        continue
    tl, msgs = {"last": {m: cs[ta.W]["t"]}}, []
    ta.process(tl, m, m, cs, btcup, msgs, gate=None if LIVE else (lambda t, mm: pump.day_rank_ok(t, mm, 60)), done=done, slots=8 if LIVE else None)
    nmsg += len(msgs)
    if n % 25 == 0:
        print(f"{n}/{len(pool)} {int(time.time() - t0)}초", flush=True)
ws = [x["pct"] * 1e4 for x in sorted(done, key=lambda x: x["t"])]
pos = sum(w for w in ws if w > 0)
neg = -sum(w for w in ws if w <= 0)
half = len(ws) // 2
print("===== 결과 =====")
print(f"[{dt.scanner.EXCHANGE}] 알림 코드 다시 돌리기: {len(ws)}번 · 승률 {sum(w > 0 for w in ws) / max(len(ws), 1) * 100:.0f}% · 총 {sum(ws) / 1e4:+.0f}만 · "
      f"번돈/잃은돈 {pos / max(neg, 1):.2f} · 앞/뒤 {sum(ws[:half]) / 1e4:+.0f}/{sum(ws[half:]) / 1e4:+.0f}만 · 알림 {nmsg}개 ({(time.time() - t0) / 60:.0f}분)")
