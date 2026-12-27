"""12/27 엉아: 피보 0.618~0.786에서 '조금 더 떨어진' 가격에 사면? (닿고 더 밀렸다가 반등하는 걸 노림)
fib_scalp.py와 같은 파동 찾기. 산 가격 = 피보 가격 × (1 - 더 아래%). 0.886 · 저점(1.0)도 같이.
손절: 산 값 -1% / -1.5% / 파동 저점 -1% 아래. 익절 +0.5% / +1%. 수수료 왕복 0.08%"""
import os
import sys
import time
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import pump  # noqa: E402

t0 = time.time()
FEE = 0.08
ENT = [(0.618, 0), (0.618, 0.5), (0.618, 1.0), (0.705, 0), (0.705, 0.5), (0.705, 1.0),
       (0.786, 0), (0.786, 0.3), (0.786, 0.5), (0.786, 1.0), (0.786, 1.5), (0.886, 0), (1.0, 0)]
EX = [(0.5, "1"), (1.0, "1"), (1.0, "1.5"), (1.0, "lo"), (1.5, "lo")]
SETS = [(5, 30, 36, 2.0, 12), (15, 60, 32, 3.0, 8)]
pool, names, _, _ = pump.hist_pool(dict(days=60, topN=40, minValue=1e9), lambda *a: None, cap=50)
out = [f"[빗썸] 피보 0.618~0.786 '조금 더 아래' 짤먹 확인 (코인 {len(pool)}개 · 수수료 포함)"]
for unit, days, N, mv, H in SETS:
    bars = days * 1440 // unit
    R = defaultdict(lambda: defaultdict(float))
    for m in pool:
        try:
            cs = dt.fetch(m, unit, bars)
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
                    R[e]["n"] += 1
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
                        R[e]["w" + str(tp) + sk] += res > 0
                        R[e]["s" + str(tp) + sk] += res - FEE
                j += 1
            i += 4
    out.append(f"\n■ {unit}분봉 · {days}일 · 산 뒤 {H * unit}분 안")
    out.append("산 자리 | 횟수 | 익절0.5·손절1 | 익절1·손절1 | 익절1·손절1.5 | 익절1·손절 저점아래 | 익절1.5·손절 저점아래")
    for e in ENT:
        x = R[e]
        if not x["n"]:
            continue
        cells = " | ".join(f"{x['w' + str(tp) + sk] / x['n'] * 100:.0f}% {x['s' + str(tp) + sk] / x['n']:+.2f}%" for tp, sk in EX)
        out.append(f"{e[0]} -{e[1]}% | {int(x['n'])} | {cells}")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
