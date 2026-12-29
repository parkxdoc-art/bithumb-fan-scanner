"""12/30 엉아 (2차: 손절 = 일봉 저점 선): 비트코인 9년 — 일봉 종가 20일선 위 + 1시간봉 200이평 위에서 '음봉을 잡아먹는 양봉(상승 장악형)' 종가에 매수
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
DLOW = {}
for x in H:
    d = x["t"][:10]
    DLOW[d] = min(DLOW.get(d, 9e18), x["l"])
prevd = lambda t: (datetime.fromisoformat(t[:10]) - timedelta(days=1)).strftime("%Y-%m-%d")


def test(rr=3.0, ma="SMA", stop="engulf", minr=0.0, need_d=True, need_h=True, hold=168, maxr=99.0, cost=None, trades=None):
    cst = COST if cost is None else cost
    eq, peak, mdd, n, w, Rs, i, yr = 1.0, 1.0, 0.0, 0, 0, [], 201, {}
    RK = []
    N = len(H)
    while i < N - 1:
        c, p = H[i], H[i - 1]
        mav = (S200 if ma == "SMA" else E200)[i]
        eng = p["c"] < p["o"] and c["c"] > c["o"] and c["c"] >= p["o"] and c["o"] <= p["c"]
        if not eng or (need_h and (mav is None or c["c"] <= mav)) or (need_d and not DUP.get(prevd(c["t"]), False)):
            i += 1
            continue
        e = c["c"]
        if stop == "engulf":
            st = c["l"]
        elif stop == "both":
            st = min(c["l"], p["l"])
        elif stop == "yday":                      # 전날 일봉 저점
            st = DLOW.get(prevd(c["t"]))
        else:                                     # 오늘 일봉 저점 (지금 봉까지)
            d = c["t"][:10]
            st = min(x["l"] for x in H[max(0, i - 24):i + 1] if x["t"][:10] == d)
        if st is None:
            i += 1
            continue
        st *= 0.999
        risk = (e - st) / e * 100
        if st >= e or risk < minr or risk > maxr:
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
        res -= cst
        if trades is not None:
            trades.append(dict(m="KRW-BTC", a=c["t"][:19], b=H[min(N - 1, k)]["t"][:19], pct=res))
        n += 1
        w += res > 0
        Rs.append(res / risk)
        RK.append(risk)
        eq *= 1 + res / 100
        peak = max(peak, eq)
        mdd = min(mdd, eq / peak - 1)
        y = c["t"][:4]
        yr[y] = yr.get(y, 1.0) * (1 + res / 100)
        i = k + 1
    yrs = (N - 201) / (365 * 24)
    return dict(risk=sum(RK) / len(RK) if RK else 0, n=n, win=w / n * 100 if n else 0, avgR=sum(Rs) / n if n else 0, eq=eq, cagr=(eq ** (1 / yrs) - 1) * 100 if eq > 0 else -100,
                mdd=mdd * 100, yr=yr, avgpct=(eq ** (1 / n) - 1) * 100 if n else 0)


if __name__ == "__main__":
    V = [("참고: 1차 (손절=장악봉 저점 · 1:3)", {}),
         ("⭐ 손절 = 오늘 일봉 저점 · 1:3", dict(stop="today")),
         ("⭐ 손절 = 전날 일봉 저점 · 1:3", dict(stop="yday")),
         ("오늘 저점 · 1:2", dict(stop="today", rr=2.0)),
         ("오늘 저점 · 1:1.5", dict(stop="today", rr=1.5)),
         ("전날 저점 · 1:2", dict(stop="yday", rr=2.0)),
         ("전날 저점 · 1:1.5", dict(stop="yday", rr=1.5)),
         ("오늘 저점 · 1:3 · 1시간 200이평 조건 빼기", dict(stop="today", need_h=False)),
         ("전날 저점 · 1:3 · 1시간 200이평 조건 빼기", dict(stop="yday", need_h=False)),
         ("오늘 저점 · 1:3 · 손절폭 1~5%만", dict(stop="today", minr=1.0, maxr=5.0)),
         ("전날 저점 · 1:3 · 손절폭 1~5%만", dict(stop="yday", minr=1.0, maxr=5.0)),
         ("오늘 저점 · 1:3 · 최대 14일", dict(stop="today", hold=336)),
         ("전날 저점 · 1:3 · 최대 14일", dict(stop="yday", hold=336))]
    out = [f"[빗썸] 비트코인 1시간봉 상승 장악형 ({H[201]['t'][:10]} ~ {H[-1]['t'][:10]} · 비용 왕복 {COST}% · 한 번에 전부 넣는다고 계산)",
           "규칙 | 매매 | 승률 | 한 번 평균(R) | 9년 수익 | 1년 평균 | 가장 크게 빠진 폭"]
    R0 = None
    for name, kw in V:
        r = test(**kw)
        R0 = R0 or r
        out.append(f"{name} | {r['n']}번 | {r['win']:.0f}% | {r['avgR']:+.2f}R · 평균 손절폭 {r.get('risk', 0):.1f}% | {(r['eq'] - 1) * 100:+.0f}% | {r['cagr']:+.1f}% | {r['mdd']:.0f}%")
    years = sorted(R0["yr"])
    out.append("\n■ 해마다")
    for name, kw in V[1:3]:
        r = test(**kw)
        out.append(f"{name[:18]}: " + " / ".join(f"{y} {(r['yr'].get(y, 1) - 1) * 100:+.0f}%" for y in years))
    out.append("\n■ 꾸준한지 (매매 수 같게 4구간 · 매매마다 % 합) · 체결 나쁠 때")
    for name, kw in V[1:3]:
        tr = []
        test(**kw, trades=tr)
        vs = [x["pct"] for x in tr]
        q = [sum(vs[k * len(vs) // 4:(k + 1) * len(vs) // 4]) for k in range(4)]
        q8 = [sum(vs[k * len(vs) // 8:(k + 1) * len(vs) // 8]) for k in range(8)]
        sv = sorted(vs)
        r1 = test(**kw, cost=COST + 1.0)
        r05 = test(**kw, cost=COST + 0.5)
        out.append(f"{name[:18]}: 4구간 " + " / ".join(f"{x:+.0f}%" for x in q) + f" · 8구간 " + " / ".join(f"{x:+.0f}" for x in q8)
                   + f" · 큰 수익 5번 빼면 {sum(sv[:-5]):+.0f}% · 체결 0.5% 나쁘면 9년 {(r05['eq'] - 1) * 100:+.0f}% · 1% 나쁘면 {(r1['eq'] - 1) * 100:+.0f}%"
                   + f" · 기간 {tr[0]['a'][:7]}~{tr[-1]['a'][:7]}")
    bh = H[-1]["c"] / H[201]["c"] - 1
    out.append(f"참고: 그냥 들고 있기 9년 {bh * 100:+.0f}%")
    print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
