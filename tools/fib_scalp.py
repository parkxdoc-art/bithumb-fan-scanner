"""12/27 엉아: 피보나치 짤먹 스캘핑 — 상승 파동 뒤 되돌림에서 피보 몇에 닿았을 때 살짝(+0.5% / +1%) 튀어 오르나
상승 파동: 고점(앞뒤 3봉 중 가장 높음) 전 N봉 안 최저점 → 고점, 폭 minMove 이상
되돌림: 고점 확정 뒤 저점 깨기 전까지 각 피보 가격에 처음 닿으면 그 가격에 지정가로 산 걸로 봄
결과: 그 뒤 H봉 안에 +익절이 먼저냐 -손절이 먼저냐 (같은 봉에서 손절가 닿으면 손절로 · 수수료 왕복 0.08%)"""
import os
import sys
import time
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import pump  # noqa: E402

t0 = time.time()
LV = [0.236, 0.382, 0.5, 0.618, 0.705, 0.786]
FEE = 0.08
SETS = [  # (봉, 일수, 파동 찾는 봉수, 최소 파동폭%, 결과 보는 봉수)
    (5, 30, 36, 2.0, 12),
    (15, 60, 32, 3.0, 8),
]
TPS = [0.5, 1.0]
SLS = [0.5, 1.0]
pool, names, _, _ = pump.hist_pool(dict(days=60, topN=40, minValue=1e9), lambda *a: None, cap=50)
print("코인", len(pool), flush=True)
out = ["[빗썸] 피보 되돌림 짤먹 확인 (코인 %d개)" % len(pool)]
for unit, days, N, mv, H in SETS:
    bars = days * 1440 // unit
    R = defaultdict(lambda: defaultdict(int))
    BUMP = defaultdict(list)
    waves = 0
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
            lk = min(range(i - N, i), key=lambda k: cs[k]["l"])
            lo = cs[lk]["l"]
            if lo <= 0 or h / lo - 1 < mv / 100:
                i += 1
                continue
            waves += 1
            done = set()
            j = i + 4
            while j < n - 1 and j < i + 4 + N * 2:
                c = cs[j]
                if c["h"] > h or c["l"] < lo:
                    break
                for r in LV:
                    px = h - (h - lo) * r
                    if r in done or c["l"] > px:
                        continue
                    done.add(r)
                    R[r]["n"] += 1
                    # 산 뒤 H봉 안 최고 반등
                    hi = max(cs[k]["h"] for k in range(j + 1, min(n, j + 1 + H))) if j + 1 < n else px
                    BUMP[r].append(hi / px * 100 - 100)
                    for tp in TPS:
                        for sl in SLS:
                            res = None
                            if c["l"] <= px * (1 - sl / 100):
                                res = -sl
                            else:
                                for k in range(j + 1, min(n, j + 1 + H)):
                                    if cs[k]["l"] <= px * (1 - sl / 100):
                                        res = -sl
                                        break
                                    if cs[k]["h"] >= px * (1 + tp / 100):
                                        res = tp
                                        break
                                if res is None:
                                    k = min(n - 1, j + H)
                                    res = cs[k]["c"] / px * 100 - 100
                            key = f"{tp}/{sl}"
                            R[r]["w" + key] += res > 0
                            R[r]["s" + key] += res - FEE
                j += 1
            i += 4
        print(f"{unit}분 {m} 끝", flush=True) if pool.index(m) % 10 == 9 else None
    out.append(f"\n■ {unit}분봉 · {days}일 · 상승 파동 {waves}개 (폭 {mv}%↑) · 산 뒤 {H}봉({H * unit}분) 안에 결과")
    out.append("피보 | 닿은 횟수 | 산 뒤 최고 반등 중간값 | +0.5% 이상 튄 비율 | +1% 이상 | 익절0.5·손절0.5 승률/평균 | 익절0.5·손절1 | 익절1·손절1")
    for r in LV:
        x = R[r]
        if not x["n"]:
            continue
        b = sorted(BUMP[r])
        med = b[len(b) // 2]
        p05 = sum(v >= 0.5 for v in b) / len(b) * 100
        p1 = sum(v >= 1 for v in b) / len(b) * 100
        cell = lambda k: f"{x['w' + k] / x['n'] * 100:.0f}% / {x['s' + k] / x['n']:+.2f}%"
        out.append(f"{r} | {x['n']} | {med:+.2f}% | {p05:.0f}% | {p1:.0f}% | {cell('0.5/0.5')} | {cell('0.5/1.0')} | {cell('1.0/1.0')}")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
