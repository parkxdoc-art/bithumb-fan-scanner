"""12/27 엉아: 상승추세 속 피보 vs 하락추세 속 피보 — 어디서 피보 짤먹이 더 잘 되나
추세 = 그 시각 이미 마감된 4시간봉(또는 1시간봉) 기준: 종가>50EMA·20EMA>50EMA → 상승 / 종가<50EMA·20EMA<50EMA → 하락 / 나머지 횡보
셋업 3개: ① 0.618 지정가(익절1%·손절1%) ② 0.786 -0.5% 지정가(익절1.5%·손절 파동저점 아래) ③ 0.886 찍고 0.786 위 양봉 마감 → 다음 봉 시가(익절 0.5·손절 최저점 아래)
수수료 왕복 0.08% · 90일 · 코인 50개"""
import bisect
import os
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import pump  # noqa: E402
from scanner import ema  # noqa: E402

t0 = time.time()
FEE = 0.08
DAYS = 90
SETS = [(5, 36, 2.0, 24), (15, 32, 3.0, 12)]
SU = ["① 0.618 지정가", "② 0.786-0.5% 지정가", "③ 0.886 찍고 0.786 위 마감"]
TR = ["상승", "횡보", "하락"]


def regime(c, unit):
    cl = [x["c"] for x in c]
    e20, e50 = ema(cl, 20), ema(cl, 50)
    ends, rg = [], []
    for k, x in enumerate(c):
        if k < 50:
            continue
        end = (datetime.fromisoformat(x["t"][:19]) + timedelta(minutes=unit)).isoformat()[:19]
        r = "상승" if cl[k] > e50[k] and e20[k] > e50[k] else "하락" if cl[k] < e50[k] and e20[k] < e50[k] else "횡보"
        ends.append(end)
        rg.append(r)
    return ends, rg


def at(mp, t):
    ends, rg = mp
    k = bisect.bisect_right(ends, t[:19]) - 1
    return rg[k] if k >= 0 else None


def sim(cs, n, k0, e, st, tgt, H, same_bar_stop):
    if same_bar_stop and cs[k0 - 1]["l"] <= st:
        return st / e * 100 - 100
    for k in range(k0, min(n, k0 + H)):
        if cs[k]["l"] <= st:
            return (min(cs[k]["o"], st) if k > k0 else st) / e * 100 - 100
        if cs[k]["h"] >= tgt:
            return tgt / e * 100 - 100
    return cs[min(n - 1, k0 + H - 1)]["c"] / e * 100 - 100


pool, names, _, _ = pump.hist_pool(dict(days=DAYS, topN=40, minValue=1e9), lambda *a: None, cap=50)
out = [f"[빗썸] 상승추세 피보 vs 하락추세 피보 ({DAYS}일 · 코인 {len(pool)}개 · 수수료 포함)"]
for unit, N, mv, H in SETS:
    bars = DAYS * 1440 // unit
    R = defaultdict(list)
    for m in pool:
        try:
            cs = dt.fetch(m, unit, bars)
            m4 = regime(dt.fetch(m, 240, DAYS * 6 + 120), 240)
            m1 = regime(dt.fetch(m, 60, DAYS * 24 + 120), 60)
        except Exception:
            continue
        n = len(cs)
        i = N
        while i < n - 3 - H:
            h = cs[i]["h"]
            if not all(cs[k]["h"] < h for k in range(i - 3, i + 4) if k != i):
                i += 1
                continue
            lo = min(cs[k]["l"] for k in range(i - N, i))
            if lo <= 0 or h / lo - 1 < mv / 100:
                i += 1
                continue
            fib = lambda r: h - (h - lo) * r
            r4, r1 = at(m4, cs[i]["t"]), at(m1, cs[i]["t"])   # 고점 찍은 시각의 추세
            got = {}
            touch, dip = None, None
            for j in range(i + 4, min(n - 2, i + 4 + N * 2)):
                c = cs[j]
                if c["l"] < lo * 0.97 or (touch is None and c["h"] > h):
                    break
                if SU[0] not in got and c["l"] <= fib(0.618):
                    e = fib(0.618)
                    got[SU[0]] = sim(cs, n, j + 1, e, e * 0.99, e * 1.01, H, True)
                if SU[1] not in got and c["l"] <= fib(0.786) * 0.995:
                    e = fib(0.786) * 0.995
                    got[SU[1]] = sim(cs, n, j + 1, e, min(lo * 0.99, e * 0.995), e * 1.015, H, True)
                if SU[2] not in got:
                    if touch is None and c["l"] <= fib(0.886):
                        touch, dip = j, c["l"]
                    elif touch is not None:
                        dip = min(dip, c["l"])
                    if touch is not None:
                        if j - touch > 8:
                            got[SU[2]] = None
                        elif c["c"] > fib(0.786) and c["c"] > c["o"]:
                            e = cs[j + 1]["o"]
                            st, tg = dip * 0.997, fib(0.5)
                            got[SU[2]] = sim(cs, n, j + 1, e, st, tg, H, False) if st < e < tg * 0.998 else None
                if len(got) == 3:
                    break
            for su, v in got.items():
                if v is None:
                    continue
                for tfn, rg in (("4시간", r4), ("1시간", r1)):
                    if rg:
                        R[(su, tfn, rg)].append((cs[i]["t"], v - FEE))
            i += 4
    out.append(f"\n■ {unit}분봉 (승률 · 한 번 평균 · 3구간 합 · 큰 수익 5번 빼면)")
    for su in SU:
        for tfn in ("4시간", "1시간"):
            out.append(f"{su} · {tfn}봉 추세")
            for rg in TR:
                ts = sorted(R[(su, tfn, rg)])
                if len(ts) < 10:
                    continue
                vs = [v for _, v in ts]
                q = [sum(vs[k * len(vs) // 3:(k + 1) * len(vs) // 3]) for k in range(3)]
                sv = sorted(vs)
                out.append(f"   {rg}: {len(vs)}번 · {sum(v > 0 for v in vs) / len(vs) * 100:.0f}% · {sum(vs) / len(vs):+.2f}% · "
                           f"{' / '.join(f'{a:+.0f}' for a in q)} · {sum(sv[:-5]):+.0f}%")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
