"""확인용: 빗썸 24시간 거래대금 분포"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import scanner
import daytrade as dt
mk = scanner.krw_markets()
tk = scanner.tickers([m for m, _ in mk])
val = sorted(((float(tk.get(m, {}).get("acc_trade_price_24h") or 0), m) for m, _ in mk), reverse=True)
print("===== 결과 =====")
print("원화 코인", len(mk), "· 시세 받은 것", len(tk))
for lim in (1e9, 3e9, 5e8, 3e8, 1e8):
    print(f"24h 거래대금 {lim / 1e8:g}억↑: {sum(1 for v, _ in val if v >= lim)}개")
print("상위 25:", ", ".join(f"{m[4:]} {v / 1e8:.0f}억" for v, m in val[:25]))
pool, _, _ = dt._pool(dict(dt.DEFAULTS, topN=60, minValue=1e9), lambda *a: None)
print("검색 대상(10억↑ 상위 60):", len(pool))
