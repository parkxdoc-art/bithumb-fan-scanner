"""12/25 엉아: 📐 지금 추세선 규칙(빗썸 · 익절 +10% · +5%→+2% 지키기)을 복리로 돌리면 1년에 얼마나?
실제 알림 코드로 2년치 매매를 뽑고 → 시작 금액·칸 수별로 '살 때마다 그때 전체 금액 ÷ 칸 수'로 넣는 복리 계산
(남은 현금이 모자라면 남은 만큼만 · 칸이 꽉 차면 그 신호는 못 삼)"""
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
    idx = {x["t"]: k for k, x in enumerate(cs)}
    tl, done = {"last": {m: cs[ta.W]["t"]}}, []
    ta.process(tl, m, m, cs, btcup, [], done=done)
    for x in done:
        kj = idx[x["tj"]]
        T.append(dict(m=m, a=cs[kj + 1]["t"], b=x["tx"], pct=x["pct"]))
T.sort(key=lambda x: x["a"])
print(f"매매 {len(T)}번 · {T[0]['a'][:10]} ~ {T[-1]['a'][:10]}", flush=True)


def comp(cap0, slots, trades, fixed=False):
    cash, held, eq_hist, miss = cap0, [], [], 0
    peak, mdd = cap0, 0
    ev = []
    for x in trades:
        # 이 매매 전에 끝난 것 정리
        for h in sorted([h for h in held if h["b"] <= x["a"]], key=lambda h: h["b"]):
            cash += h["amt"] * (1 + h["pct"] / 100)
            held.remove(h)
            eq = cash + sum(y["amt"] for y in held)
            peak = max(peak, eq)
            mdd = min(mdd, eq / peak - 1)
        if len(held) >= slots:
            miss += 1
            continue
        eq = cash + sum(y["amt"] for y in held)
        amt = min(cash, (cap0 if fixed else eq) / slots)
        if amt <= 0:
            miss += 1
            continue
        cash -= amt
        held.append(dict(x, amt=amt))
    for h in sorted(held, key=lambda h: h["b"]):
        cash += h["amt"] * (1 + h["pct"] / 100)
        peak = max(peak, cash + sum(y["amt"] for y in held if y is not h))
    return cash, mdd, miss


out = ["[빗썸] 📐 추세선 복리 (실제 알림 코드 · 2년 · 익절 +10% · +5%→+2% 지키기 · 손절 -3% · 비용 0.25%)"]
mid = T[len(T) // 2]["a"]
yrs = sorted({x["a"][:4] for x in T})
for cap0 in (100e4, 1000e4):
    for slots in (8, 5, 4, 3):
        end, mdd, miss = comp(cap0, slots, T)
        y = (end / cap0) ** (1 / 2) - 1
        e1, m1, _ = comp(cap0, slots, [x for x in T if x["a"] < mid])
        e2, m2, _ = comp(cap0, slots, [x for x in T if x["a"] >= mid])
        fx, _, _ = comp(cap0, slots, T, fixed=True)
        out.append(f"{cap0 / 1e4:.0f}만 · {slots}칸: 2년 뒤 {end / 1e4:,.0f}만 ({(end / cap0 - 1) * 100:+.0f}%) · 1년 평균 {y * 100:+.0f}% · "
                   f"앞 1년 {(e1 / cap0 - 1) * 100:+.0f}% / 뒤 1년 {(e2 / cap0 - 1) * 100:+.0f}% · 최대 낙폭 {mdd * 100:.1f}% · 칸 꽉 차서 못 산 {miss}번 · "
                   f"(복리 안 하면 2년 {(fx / cap0 - 1) * 100:+.0f}%)")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
