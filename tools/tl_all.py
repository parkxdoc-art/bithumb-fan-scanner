"""12/24 엉아: 📐 추세선 돌파(터치 5↑·되돌림 진입·-3%/+6%) — 거래대금 조건 없이도 백테스트
실제 알림 코드(tl_alert.process)를 그대로 돌림. 원화마켓 지금 있는 코인 전부 (상장 폐지된 코인은 봉을 못 받아 빠짐)"""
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
pool, names, _, note = pump.hist_pool(dict(days=DAYS, topN=9999, minValue=0), lambda *a: None, cap=9999)
btcup = ta.btc_up_map(dt.fetch("KRW-BTC", 240, BARS))
CFG = [("지금 규칙: 그날 거래대금 60위 안 + 24시간 30억↑", 3e9, 60),
       ("순위 상관없이 24시간 30억↑", 3e9, None),
       ("순위 상관없이 24시간 10억↑", 1e9, None),
       ("순위 상관없이 24시간 3억↑", 3e8, None),
       ("거래대금 조건 없음 (전부)", 0, None)]
done = {c[0]: [] for c in CFG}
for n, m in enumerate(pool):
    try:
        cs = dt.fetch(m, 240, BARS)
    except Exception:
        continue
    if len(cs) < 400:
        continue
    for nm, mv, rk in CFG:
        ta.MINVAL = mv
        tl = {"last": {m: cs[ta.W]["t"]}}
        ta.process(tl, m, m, cs, btcup, [], gate=(lambda t, mm, rk=rk: pump.day_rank_ok(t, mm, rk)) if rk else None, done=done[nm])
    if n % 50 == 0:
        print(f"{n}/{len(pool)} {int(time.time() - t0)}초", flush=True)
out = [f"[{'업비트' if dt.scanner.EXCHANGE == 'upbit' else '빗썸'}] 📐 추세선 돌파 · 거래대금 조건별 (편향 뺀 2년 · 한 번 100만 원 · 비용 0.25% · 코인 {len(pool)}개)"]
for nm, _, _ in CFG:
    ts = sorted(done[nm], key=lambda x: x["t"])
    ws = [x["pct"] * 1e4 for x in ts]
    if not ws:
        out.append(f"{nm}: 0번")
        continue
    pos = sum(w for w in ws if w > 0)
    neg = -sum(w for w in ws if w <= 0)
    half = len(ws) // 2
    out.append(f"{nm}: {len(ws)}번 · 승률 {sum(w > 0 for w in ws) / len(ws) * 100:.0f}% · 총 {sum(ws) / 1e4:+.0f}만 · 번돈/잃은돈 {pos / max(neg, 1):.2f} · "
               f"앞/뒤 {sum(ws[:half]) / 1e4:+.0f}/{sum(ws[half:]) / 1e4:+.0f}만 · 큰 수익 5번 빼면 {sum(sorted(ws)[:-5]) / 1e4:+.0f}만 · "
               f"손절 {sum(x['why'] == '손절' for x in ts)} · 익절 {sum(x['why'] == '익절' for x in ts)} · 정리 {sum(x['why'] == '10일 정리' for x in ts)}")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
