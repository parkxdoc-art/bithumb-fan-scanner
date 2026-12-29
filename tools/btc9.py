"""12/30 엉아: 비트코인 9년 캔들(빗썸 원화)로 '롱(사서 들고 있기)'만 해서 수익 나는 방법 찾기
비교 기준 = 그냥 사서 9년 들고 있기. 수수료+밀림 왕복 0.2% · 레버리지 없음 · 안 들고 있을 땐 현금(이자 0)
보는 것: 9년 수익률 · 1년 평균(CAGR) · 가장 크게 빠진 폭(MDD) · 매매 수 · 승률 · 들고 있던 시간 · 해마다 수익"""
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
from scanner import ema, sma  # noqa: E402

t0 = time.time()
COST = 0.002
D = dt.fetch_days("KRW-BTC", 9 * 365 + 260)
H4 = dt.fetch("KRW-BTC", 240, 9 * 365 * 6 + 1500)
print("일봉", len(D), D[0]["t"][:10], "~", D[-1]["t"][:10], "· 4시간봉", len(H4), H4[0]["t"][:10], flush=True)


def rsi(cl, n):
    return dt.rsi_series(cl, n)


def run(cs, pos, start):
    """pos[i] = i번째 봉 종가에 판단한 '다음 봉부터 들고 있을지'(True/False) → 다음 봉 시가에 사고팖"""
    eq, peak, mdd, inpos, ent, trades, wins, held = 1.0, 1.0, 0.0, False, 0, 0, 0, 0
    yr = {}
    y0 = None
    eq_y = 1.0
    for i in range(start, len(cs) - 1):
        y = cs[i]["t"][:4]
        if y != y0:
            if y0:
                yr[y0] = eq / eq_y - 1
            y0, eq_y = y, eq
        want = pos[i]
        o = cs[i + 1]["o"]
        if want and not inpos:
            inpos, ent = True, o
            eq *= 1 - COST / 2
        elif not want and inpos:
            inpos = False
            trades += 1
            wins += o > ent
            eq *= 1 - COST / 2
        if inpos:
            held += 1
            nxt = cs[i + 2]["o"] if i + 2 < len(cs) else cs[i + 1]["c"]
            eq *= nxt / o
        peak = max(peak, eq)
        mdd = min(mdd, eq / peak - 1)
    if y0:
        yr[y0] = eq / eq_y - 1
    yrs = (len(cs) - 1 - start) / (365 if cs is D else 365 * 6)
    cagr = eq ** (1 / yrs) - 1 if eq > 0 else -1
    return dict(eq=eq, cagr=cagr, mdd=mdd, trades=trades, win=wins / trades if trades else 0, held=held / (len(cs) - 1 - start), yr=yr)


R = []
dc = [x["c"] for x in D]
dh = [x["h"] for x in D]
dl = [x["l"] for x in D]
S = 220   # 200일선 계산에 필요한 앞부분은 빼고 시작 (모든 방법 같은 날 시작)
s200, s50, s20, s5 = sma(dc, 200), sma(dc, 50), sma(dc, 20), sma(dc, 5)
e20, e50, e100 = ema(dc, 20), ema(dc, 50), ema(dc, 100)
r2, r14 = rsi(dc, 2), rsi(dc, 14)
N = len(D)
ok = lambda a: a is not None
R.append(("그냥 사서 9년 들고 있기 (기준)", run(D, [True] * N, S)))
R.append(("일봉 종가 > 200일선일 때만", run(D, [ok(s200[i]) and dc[i] > s200[i] for i in range(N)], S)))
R.append(("일봉 종가 > 100일 EMA일 때만", run(D, [ok(e100[i]) and dc[i] > e100[i] for i in range(N)], S)))
R.append(("일봉 종가 > 50일선일 때만", run(D, [ok(s50[i]) and dc[i] > s50[i] for i in range(N)], S)))
R.append(("일봉 20 EMA > 50 EMA일 때만", run(D, [ok(e50[i]) and e20[i] > e50[i] for i in range(N)], S)))
R.append(("골든크로스 (50일선 > 200일선)", run(D, [ok(s200[i]) and s50[i] > s200[i] for i in range(N)], S)))
# 터틀: 20일 고점 돌파 사고 10일 저점 깨면 팔기
pos, h = [False] * N, False
for i in range(20, N):
    if not h and dc[i] > max(dh[i - 20:i]):
        h = True
    elif h and dc[i] < min(dl[i - 10:i]):
        h = False
    pos[i] = h
R.append(("터틀 (20일 고점 돌파 → 10일 저점 깨면 정리)", run(D, pos, S)))
pos, h = [False] * N, False
for i in range(55, N):
    if not h and dc[i] > max(dh[i - 55:i]):
        h = True
    elif h and dc[i] < min(dl[i - 20:i]):
        h = False
    pos[i] = h
R.append(("터틀 느리게 (55일 돌파 → 20일 저점)", run(D, pos, S)))
# 상승장 눌림: 200일선 위 + RSI(2) 10 아래면 사고 5일선 위 마감하면 팔기
pos, h = [False] * N, False
for i in range(N):
    if not h and ok(s200[i]) and dc[i] > s200[i] and r2[i] is not None and r2[i] < 10:
        h = True
    elif h and ok(s5[i]) and dc[i] > s5[i]:
        h = False
    pos[i] = h
R.append(("상승장 눌림 (200일선 위 + RSI2<10 → 5일선 위 팔기)", run(D, pos, S)))
# 200일선 위 + 50일선 위 (둘 다)
R.append(("200일선 위 + 50일선 위 둘 다", run(D, [ok(s200[i]) and dc[i] > s200[i] and dc[i] > s50[i] for i in range(N)], S)))
# 4주 모멘텀
R.append(("28일 전보다 오르면 들고 있기 (모멘텀)", run(D, [i >= 28 and dc[i] > dc[i - 28] for i in range(N)], S)))
R.append(("200일선 위 + 28일 모멘텀 +", run(D, [ok(s200[i]) and dc[i] > s200[i] and dc[i] > dc[i - 28] for i in range(N)], S)))
# 4시간봉: 20/50 EMA + 일봉 200일선 위
hc = [x["c"] for x in H4]
he20, he50 = ema(hc, 20), ema(hc, 50)
dmap = {x["t"][:10]: (ok(s200[k]) and dc[k] > s200[k]) for k, x in enumerate(D)}
from datetime import datetime, timedelta  # noqa: E402
prevd = lambda t: (datetime.fromisoformat(t[:10]) - timedelta(days=1)).strftime("%Y-%m-%d")
start4 = next(k for k, x in enumerate(H4) if x["t"][:10] >= D[S]["t"][:10])
R.append(("4시간 20 EMA > 50 EMA", run(H4, [ok(he50[i]) and he20[i] > he50[i] for i in range(len(H4))], start4)))
R.append(("4시간 20>50 EMA + 일봉 200일선 위", run(H4, [ok(he50[i]) and he20[i] > he50[i] and dmap.get(prevd(H4[i]["t"]), False) for i in range(len(H4))], start4)))

f = lambda v: f"{v * 100:+.0f}%"
out = [f"[빗썸] 비트코인 9년 롱만 하기 ({D[S]['t'][:10]} ~ {D[-1]['t'][:10]} · 수수료+밀림 왕복 0.2% · 레버리지 없음)",
       "방법 | 9년 수익 | 1년 평균 | 가장 크게 빠진 폭 | 매매 | 승률 | 들고 있던 시간 | 수익÷낙폭"]
for name, r in R:
    out.append(f"{name} | {f(r['eq'] - 1)} ({r['eq']:.1f}배) | {f(r['cagr'])} | {f(r['mdd'])} | {r['trades']}번 | {r['win'] * 100:.0f}% | {r['held'] * 100:.0f}% | {r['cagr'] / -r['mdd'] if r['mdd'] else 0:.2f}")
years = sorted({y for _, r in R for y in r["yr"]})
out.append("\n■ 해마다 수익 (" + " · ".join(years) + ")")
for name, r in R:
    out.append(f"{name[:22]}: " + " / ".join(f(r['yr'].get(y, 0)) for y in years))
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
