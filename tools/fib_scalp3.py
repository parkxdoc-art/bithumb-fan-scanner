"""12/27 엉아: 피보 짤먹 + '좋은 상황에서만' 필터
산 자리: 0.786 -0.5% / 파동 저점(1.0). 필터: 비트 1시간봉 20EMA 위 · 코인 1시간봉 상승(종가>20EMA>50EMA) · 파동 폭 5%↑ · 조합
(1시간봉은 그 시각 이미 마감된 봉만 사용) 수수료 왕복 0.08%"""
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
ENT = [(0.786, 0.5), (1.0, 0)]
EX = [(1.0, "1"), (1.0, "1.5"), (1.5, "lo"), (0.7, "1")]
FILT = ["필터 없음", "비트 상승", "코인 1시간 상승", "파동 5%↑", "비트+코인", "비트+파동5%", "코인+파동5%", "셋 다"]
SETS = [(5, 30, 36, 2.0, 12), (15, 60, 32, 3.0, 8)]


def hmap(c1):
    cl = [x["c"] for x in c1]
    e20, e50 = ema(cl, 20), ema(cl, 50)
    return {x["t"][:13]: (cl[k] > e20[k], cl[k] > e20[k] > e50[k]) for k, x in enumerate(c1) if k >= 50}


def prev_h(t):
    return (datetime.fromisoformat(t[:13] + ":00:00") - timedelta(hours=1)).isoformat()[:13]


pool, names, _, _ = pump.hist_pool(dict(days=60, topN=40, minValue=1e9), lambda *a: None, cap=50)
HB = 60 * 24 + 100
btc = hmap(dt.fetch("KRW-BTC", 60, HB))
out = [f"[빗썸] 피보 짤먹 + 좋은 상황 필터 (코인 {len(pool)}개 · 수수료 포함)"]
for unit, days, N, mv, H in SETS:
    bars = days * 1440 // unit
    R = defaultdict(lambda: defaultdict(float))
    for m in pool:
        try:
            cs = dt.fetch(m, unit, bars)
            coin = hmap(dt.fetch(m, 60, HB))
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
            big = h / lo - 1 >= 0.05
            done = set()
            j = i + 4
            while j < n - 1 and j < i + 4 + N * 2:
                c = cs[j]
                if c["h"] > h or c["l"] < lo * 0.97:
                    break
                for e in ENT:
                    r, off = e
                    px = (h - (h - lo) * r) * (1 - off / 100)
                    if e in done or c["l"] > px:
                        continue
                    done.add(e)
                    ph = prev_h(c["t"])
                    b = btc.get(ph, (False, False))[0]
                    co = coin.get(ph, (False, False))[1]
                    ok = {"필터 없음": True, "비트 상승": b, "코인 1시간 상승": co, "파동 5%↑": big, "비트+코인": b and co,
                          "비트+파동5%": b and big, "코인+파동5%": co and big, "셋 다": b and co and big}
                    res_all = {}
                    for tp, sk in EX:
                        st = px * 0.99 if sk == "1" else px * 0.985 if sk == "1.5" else min(lo * 0.99, px * 0.995)
                        res = None
                        if c["l"] <= st:
                            res = st / px * 100 - 100
                        else:
                            for k in range(j + 1, min(n, j + 1 + H)):
                                if cs[k]["l"] <= st:
                                    res = st / px * 100 - 100
                                    break
                                if cs[k]["h"] >= px * (1 + tp / 100):
                                    res = tp
                                    break
                            if res is None:
                                res = cs[min(n - 1, j + H)]["c"] / px * 100 - 100
                        res_all[(tp, sk)] = res - FEE
                    for f, yes in ok.items():
                        if not yes:
                            continue
                        x = R[(e, f)]
                        x["n"] += 1
                        x["half"] += c["t"] >= cs[n // 2]["t"]
                        for kk, v in res_all.items():
                            x["w%s" % (kk,)] += v > 0
                            x["s%s" % (kk,)] += v
                            if c["t"] >= cs[n // 2]["t"]:
                                x["b%s" % (kk,)] += v
                j += 1
            i += 4
    out.append(f"\n■ {unit}분봉 · {days}일 · 산 뒤 {H * unit}분 안 (평균 % · 뒤쪽 절반 합 %)")
    out.append("산 자리 · 필터 | 횟수 | 익절1·손절1 | 익절1·손절1.5 | 익절1.5·손절 저점아래 | 익절0.7·손절1")
    for e in ENT:
        for f in FILT:
            x = R[(e, f)]
            if not x["n"]:
                continue
            cells = " | ".join(f"{x['w%s' % (kk,)] / x['n'] * 100:.0f}% {x['s%s' % (kk,)] / x['n']:+.2f}% (뒤 {x['b%s' % (kk,)]:+.0f})" for kk in EX)
            out.append(f"{'0.786-0.5%' if e[0] < 1 else '저점'} · {f} | {int(x['n'])} | {cells}")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
