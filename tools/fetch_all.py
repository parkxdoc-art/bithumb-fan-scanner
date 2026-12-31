"""12/31 엉아: 빗썸 원화 코인 전부의 1시간봉 8년 치 + 일봉을 미리 받아 둠 (actions 캐시 bt_candles에 저장)
- 한 번에 다 못 받으면 다음에 다시 돌리면 이어서 받음 (이미 받은 코인은 새 봉만)
- 이후 모든 백테스트는 받아 둔 봉을 씀 → 상위 100개·8년도 빨라짐"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import scanner  # noqa: E402

BARS = 8 * 365 * 24 + 600
BUDGET = 270 * 60
t0 = time.time()
mk = scanner.krw_markets()
tk = scanner.tickers([m for m, _ in mk])
val = {m: float(tk.get(m, {}).get("acc_trade_price_24h") or 0) for m, _ in mk}
order = ["KRW-BTC"] + sorted([m for m, _ in mk if m != "KRW-BTC"], key=lambda m: -val.get(m, 0))   # 거래대금 큰 것부터
done, bars, fail, left = 0, 0, [], 0
for i, m in enumerate(order):
    if time.time() - t0 > BUDGET:
        left = len(order) - i
        break
    try:
        rows = dt.fetch(m, 60, BARS)
        try:
            dt.fetch_days(m, 3000)
        except Exception:
            pass
        done += 1
        bars += len(rows)
        if i % 20 == 0:
            print(f"{i + 1}/{len(order)} {m} {len(rows)}봉 · {(time.time() - t0) / 60:.0f}분", flush=True)
    except Exception as e:
        fail.append(f"{m}:{str(e)[:40]}")
# 12/31 엉아 2: 1시간봉을 다 받았으면 15분봉 최근 2년 · 거래대금 상위 100개 (저장 한도 때문에 전체·8년은 안 받음)
m15, left15 = 0, 0
if left == 0:
    for j, m in enumerate(order[:100]):
        if time.time() - t0 > BUDGET:
            left15 = 100 - j
            break
        try:
            dt.fetch(m, 15, 2 * 365 * 96 + 200)
            m15 += 1
            if j % 20 == 0:
                print(f"15분봉 {j + 1}/100 {m} · {(time.time() - t0) / 60:.0f}분", flush=True)
        except Exception as e:
            fail.append(f"{m}15:{str(e)[:30]}")
else:
    left15 = 100
sz = sum(os.path.getsize(os.path.join(dt._CDIR, f)) for f in os.listdir(dt._CDIR)) if os.path.isdir(dt._CDIR) else 0
print("===== 결과 =====")
print(f"코인 {len(order)}개 중 {done}개 받음 · 1시간봉 합계 {bars:,}개 · 저장 {sz / 1e6:.0f}MB · {(time.time() - t0) / 60:.0f}분")
print(f"15분봉(2년 · 상위 100) {m15}개 받음 · 남은 것 {left15}개")
print(f"남은 코인 {left}개 (0이면 다 받음 · 남았으면 한 번 더 돌리면 이어서)" + (f" · 실패 {len(fail)}개: {', '.join(fail[:8])}" if fail else ""))
