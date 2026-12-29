"""12/30 엉아: 비트코인 9년 — 일봉 종가 20일선 위 + 1시간봉 200이평 위에서 '음봉을 잡아먹는 양봉(상승 장악형)' 종가에 매수
손절 = 장악형 봉 저점(또는 두 봉 중 더 낮은 저점) · 익절 = 손절폭 × 3 (1:3) · 한 번에 하나 · 최대 7일 · 비용 왕복 0.2%
같은 봉에서 손절·익절 둘 다 닿으면 손절로 · 일봉은 이미 마감된 전날 봉만 씀"""
import os
import sys
import time
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
from scanner import ema, sma  # noqa: E402

t0 = time.time()
COST = 0.2
D = dt.fetch_days("KRW-BTC", 9 * 365 + 60)
H = dt.fetch("KRW-BTC", 60, 9 * 365 * 24 + 500)
print("일봉", len(D), D[0]["t"][:10], "· 1시간봉", len(H), H[0]["t"][:10], "~", H[-1]["t"][:16], flush=True)
dc = [x["c"] for x in D]
d20 = sma(dc, 20)
DUP = {x["t"][:10]: (d20[k] is not None and dc[k] > d20[k]) for k, x in enumerate(D)}
hc = [x["c"] for x in H]
S200, E200 = sma(hc, 200), ema(hc, 200)
prevd = lambda t: (datetime.fromisoformat(t[:10]) - timedelta(days=1)).strftime("%Y-%m-%d")


def test(rr=3.0, ma="SMA", stop="engulf", minr=0.0, need_d=True, need_h=True, hold=168):
    eq, peak, mdd, n, w, Rs, i, yr = 1.0, 1.0, 0.0, 0, 0, [], 201, {}
    N = len(H)
    while i < N - 1:
        c, p = H[i], H[i - 1]
        mav = (S200 if ma == "SMA" else E200)[i]
        eng = p["c"] < p["o"] and c["c"] > c["o"] and c["c"] >= p["o"] and c["o"] <= p["c"]
        if not eng or (need_h and (mav is None or c["c"] <= mav)) or (need_d and not DUP.get(prevd(c["t"]), False)):
            i += 1
            continue
        e = c["c"]
        st = c["l"] if stop == "engulf" else min(c["l"], p["l"])
        risk = (e - st) / e * 100
        if st >= e or risk < minr:
            i += 1
            continue
        tg = e + (e - st) * rr
        res, k = None, i + 1
        for k in range(i + 1, min(N, i + 1 + hold)):
            x = H[k]
            if x["l"] <= st:
                res = (min(x["o"], st)) / e * 100 - 100
                break
            if x["h"] >= tg:
                res = max(x["o"], tg) / e * 100 - 100 if x["o"] > tg else tg / e * 100 - 100
                break
        if res is None:
            res = H[min(N - 1, k)]["c"] / e * 100 - 100
        res -= COST
        n += 1
        w += res > 0
        Rs.append(res / risk)
        eq *= 1 + res / 100
        peak = max(peak, eq)
        mdd = min(mdd, eq / peak - 1)
        y = c["t"][:4]
        yr[y] = yr.get(y, 1.0) * (1 + res / 100)
        i = k + 1
    yrs = (N - 201) / (365 * 24)
    return dict(n=n, win=w / n * 100 if n else 0, avgR=sum(Rs) / n if n else 0, eq=eq, cagr=(eq ** (1 / yrs) - 1) * 100 if eq > 0 else -100,
                mdd=mdd * 100, yr=yr, avgpct=(eq ** (1 / n) - 1) * 100 if n else 0)


V = [("⭐ 엉아 규칙 (일봉 20일선 위 · 1시간 200 SMA 위 · 장악형 · 손절=장악봉 저점 · 1:3)", {}),
     ("같은데 200 EMA", dict(ma="EMA")),
     ("손절 = 두 봉 중 더 낮은 저점", dict(stop="both")),
     ("손절폭 0.5% 이상만 (너무 짧은 손절 빼기)", dict(minr=0.5)),
     ("손절폭 1% 이상만", dict(minr=1.0)),
     ("1:2", dict(rr=2.0)),
     ("1:1.5", dict(rr=1.5)),
     ("1:4", dict(rr=4.0)),
     ("일봉 조건 빼기", dict(need_d=False)),
     ("1시간 200이평 조건 빼기", dict(need_h=False)),
     ("조건 다 빼기 (장악형만)", dict(need_d=False, need_h=False))]
out = [f"[빗썸] 비트코인 1시간봉 상승 장악형 ({H[201]['t'][:10]} ~ {H[-1]['t'][:10]} · 비용 왕복 {COST}% · 한 번에 전부 넣는다고 계산)",
       "규칙 | 매매 | 승률 | 한 번 평균(R) | 9년 수익 | 1년 평균 | 가장 크게 빠진 폭"]
R0 = None
for name, kw in V:
    r = test(**kw)
    R0 = R0 or r
    out.append(f"{name} | {r['n']}번 | {r['win']:.0f}% | {r['avgR']:+.2f}R | {(r['eq'] - 1) * 100:+.0f}% | {r['cagr']:+.1f}% | {r['mdd']:.0f}%")
years = sorted(R0["yr"])
out.append("\n■ 엉아 규칙 해마다: " + " / ".join(f"{y} {(R0['yr'][y] - 1) * 100:+.0f}%" for y in years))
bh = H[-1]["c"] / H[201]["c"] - 1
out.append(f"참고: 그냥 들고 있기 9년 {bh * 100:+.0f}%")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
