"""12/30 엉아 (2차: 5 > 25 > 75): 이평선 정배열(7 > 30 > 60 > 90 · 또는 7 > 30 > 90) 일 때 일봉이 7일선 아래로 이탈했다가 다시 위로 회복하는 봉 종가에 매수
손절 = 그때 30일선 · 익절 = 손절폭 × 2 (1:2) · 최대 30일 · 비용 왕복 0.2%(비트) / 0.6%(알트, 밀림 포함)
① 비트코인 9년 일봉 ② 빗썸 알트 2년 일봉(그날그날 거래대금 상위 150위 안에 들었던 코인 · 편향 줄임)"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import pump  # noqa: E402
from scanner import sma  # noqa: E402

t0 = time.time()


def trades(cs, mas, rr=2.0, look=1, cost=0.2, hold=30, minval=0):
    cl = [x["c"] for x in cs]
    M = {n: sma(cl, n) for n in set(mas)}
    sh, sm = mas[0], mas[1]            # 짧은 선(이탈·회복) · 손절 선
    out, i, N = [], max(mas) + 1, len(cs)
    while i < N - 1:
        c = cs[i]
        ok = all(M[mas[k]][i] is not None and M[mas[k]][i] > M[mas[k + 1]][i] for k in range(len(mas) - 1))
        was_below = any(cs[j]["c"] < M[sh][j] for j in range(i - look, i))
        if not ok or not was_below or c["c"] <= M[sh][i] or (minval and c["c"] * c["v"] < minval):
            i += 1
            continue
        e = c["c"]
        st = M[sm][i]
        if st >= e:
            i += 1
            continue
        tg = e + (e - st) * rr
        res, k = None, i + 1
        for k in range(i + 1, min(N, i + 1 + hold)):
            x = cs[k]
            if x["l"] <= st:
                res = min(x["o"], st) / e * 100 - 100
                break
            if x["h"] >= tg:
                res = max(x["o"], tg) / e * 100 - 100
                break
        if res is None:
            res = cs[min(N - 1, k)]["c"] / e * 100 - 100
        out.append(dict(t=c["t"][:10], pct=res - cost, risk=(e - st) / e * 100))
        i = k + 1
    return out


def summ(name, tr, unit=1.0):
    if not tr:
        return f"{name} | 0번"
    vs = [x["pct"] for x in tr]
    q = [sum(vs[k * len(vs) // 4:(k + 1) * len(vs) // 4]) for k in range(4)]
    sv = sorted(vs)
    eq = 1.0
    for v in vs:
        eq *= 1 + v / 100 * unit
    ok = all(x > 0 for x in q) and sum(sv[:-5]) > 0 and len(vs) >= 30
    return (f"{'✅' if ok else '❌'} {name} | {len(vs)}번 · 승률 {sum(v > 0 for v in vs) / len(vs) * 100:.0f}% · 한 번 평균 {sum(vs) / len(vs):+.2f}% · 평균 손절폭 {sum(x['risk'] for x in tr) / len(tr):.1f}% | "
            f"4구간 {' / '.join(f'{x:+.0f}' for x in q)} | 큰 수익 5번 빼면 {sum(sv[:-5]):+.0f}%")


out = ["[빗썸] 이평선 정배열(5 > 25 > 75) + 5일선 이탈 뒤 회복 매수 · 손절 25일선 · 익절 1:2  (통과: 4구간 모두 + · 큰 수익 5번 빼도 + · 30번↑)"]
VB = (("⭐ 5>25>75 · 1:2", dict(mas=[5, 25, 75])), ("5>25>75 · 1:3", dict(mas=[5, 25, 75], rr=3.0)),
      ("5>25>75 · 1:1.5", dict(mas=[5, 25, 75], rr=1.5)), ("5>25>75 · 최근 3일 안 이탈", dict(mas=[5, 25, 75], look=3)))
D = dt.fetch_days("KRW-BTC", 9 * 365 + 120)
H4 = dt.fetch("KRW-BTC", 240, 9 * 365 * 6 + 600)
for lab, cs_, cost, hold in (("① 비트코인 일봉 9년", D, 0.2, 30), ("② 비트코인 4시간봉 9년 (5·25·75봉)", H4, 0.2, 180)):
    out.append(f"\n■ {lab} ({cs_[76]['t'][:10]} ~ {cs_[-1]['t'][:10]})")
    for name, kw in VB:
        tr = trades(cs_, cost=cost, hold=hold, **kw)
        eq = 1.0
        for x in tr:
            eq *= 1 + x["pct"] / 100
        out.append(summ(name, tr) + f" | 통장 전부 넣으면 {(eq - 1) * 100:+.0f}%")
out.append(f"참고: 비트 그냥 들고 있기 {(D[-1]['c'] / D[76]['c'] - 1) * 100:+.0f}%")
pool, names, _, note = pump.hist_pool(dict(days=730, topN=150, minValue=1e9), lambda *a: None, cap=200)
for lab, unit, days, hold in (("③ 빗썸 알트 일봉 2년", "D", 730, 30), ("④ 빗썸 알트 4시간봉 1년", 240, 365, 180)):
    out.append(f"\n■ {lab} (코인 {len(pool)}개)")
    for name, kw in VB + (("5>25>75 · 그날 거래대금 30억↑", dict(mas=[5, 25, 75], minval=3e9 if unit == "D" else 3e9 / 6)),):
        allt = []
        for m in pool:
            if m == "KRW-BTC":
                continue
            try:
                cs = dt.fetch_days(m, days + 90) if unit == "D" else dt.fetch(m, 240, days * 6 + 100)
            except Exception:
                continue
            if len(cs) < 150:
                continue
            allt += trades(cs, cost=0.6, hold=hold, **kw)
        allt.sort(key=lambda x: x["t"])
        out.append(summ(name, allt))
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
