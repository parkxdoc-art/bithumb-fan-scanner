"""12/28 엉아: 윗꼬리 매매 — 거래량 터지며 긴 윗꼬리 단 봉이 나온 뒤
A 꼬리 위 다시 뚫으면(종가가 꼬리 끝 위 마감) → 다음 봉 시가에 삼 · 손절 꼬리봉 몸통 아래 · 익절 +1.5R / 꼬리 길이만큼
B 꼬리 절반까지 다시 올라오면 산 걸로(지정가처럼 아래서 기다리다 위로 닿을 때가 아니라, 내려왔다가 다시 꼬리 절반 위로 마감하면 다음 봉 시가) · 익절 꼬리 끝 · 손절 꼬리봉 저점 아래
C 꼬리봉 몸통 윗부분(종가)까지 내려오면 지정가로 삼 · 익절 꼬리 절반 · 손절 꼬리봉 저점 아래
꼬리봉: 윗꼬리 ≥ 봉 길이 50% · 윗꼬리 ≥ 몸통 2배 · 윗꼬리 폭 ≥ wk% · 거래량 ≥ 20봉 평균 vm배 · 24h 거래대금 10억↑
비트 필터: 전날 비트 일봉 종가 > 20일선. 수수료+슬리피지 왕복 0.18%"""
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
COST = 0.18
SETS = [(60, 365, 24), (15, 120, 32)]          # 봉, 일수, 꼬리 뒤 기다리는 봉 수 (보유도 최대 이만큼)
WK = [3.0, 5.0]
VM = [3.0]

bd = dt.fetch_days("KRW-BTC", 420)
bcl = [x["c"] for x in bd]
be = ema(bcl, 20)
BTCUP = {x["t"][:10]: bcl[k] > be[k] for k, x in enumerate(bd) if k >= 20}


def btc_ok(t):
    d = (datetime.fromisoformat(t[:10]) - timedelta(days=1)).strftime("%Y-%m-%d")
    return BTCUP.get(d, False)


pool, names, _, _ = pump.hist_pool(dict(days=365, topN=60, minValue=1e9), lambda *a: None, cap=100)
out = [f"[빗썸] 윗꼬리 매매 확인 (코인 {len(pool)}개 · 비용 왕복 {COST}%)"]


def run_exit(cs, n, k0, e, st, tg, H):
    for k in range(k0, min(n, k0 + H)):
        c = cs[k]
        if c["l"] <= st:
            return (min(c["o"], st) if k > k0 else st) / e * 100 - 100
        if c["h"] >= tg:
            return (max(c["o"], tg) if k > k0 else tg) / e * 100 - 100
    return cs[min(n - 1, k0 + H - 1)]["c"] / e * 100 - 100


for unit, days, W in SETS:
    bars = days * 1440 // unit
    R = defaultdict(list)
    first = None
    for m in pool:
        try:
            cs = dt.fetch(m, unit, bars)
        except Exception:
            continue
        n = len(cs)
        if n < 200:
            continue
        vo = [x["v"] for x in cs]
        per = 1440 // unit
        val = [0.0] * n
        acc = 0.0
        for k in range(n):
            acc += cs[k]["c"] * vo[k]
            if k >= per:
                acc -= cs[k - per]["c"] * vo[k - per]
            val[k] = acc
        k = 21
        while k < n - 2:
            c = cs[k]
            rng = c["h"] - c["l"]
            body_top, body_bot = max(c["o"], c["c"]), min(c["o"], c["c"])
            wick = c["h"] - body_top
            body = body_top - body_bot
            avgv = sum(vo[k - 20:k]) / 20
            if rng <= 0 or wick < rng * 0.5 or wick < body * 2 or avgv <= 0 or val[k] < 1e9:
                k += 1
                continue
            wpct = wick / body_top * 100
            vm = vo[k] / avgv
            hit = False
            for wk in WK:
                for vmin in VM:
                    if wpct < wk or vm < vmin:
                        continue
                    hit = True
                    tags = [f"꼬리 {wk:.0f}%↑ · 거래량 {vmin:.0f}배↑"]
                    if btc_ok(c["t"]):
                        tags.append(f"꼬리 {wk:.0f}%↑ · 거래량 {vmin:.0f}배↑ · 비트 상승")
                    mid = body_top + wick / 2
                    # A 꼬리 끝 위 마감
                    res = {}
                    for j in range(k + 1, min(n - 1, k + 1 + W)):
                        if cs[j]["l"] < body_bot:
                            break
                        if cs[j]["c"] > c["h"]:
                            e = cs[j + 1]["o"]
                            st = body_bot * 0.997
                            if st < e:
                                res["A 꼬리 끝 재돌파 · 익절 1.5R"] = run_exit(cs, n, j + 1, e, st, e + (e - st) * 1.5, W)
                                res["A 꼬리 끝 재돌파 · 익절 꼬리 길이만큼"] = run_exit(cs, n, j + 1, e, st, e + wick, W)
                            break
                    # B 내려왔다가 꼬리 절반 위 마감
                    down = False
                    for j in range(k + 1, min(n - 1, k + 1 + W)):
                        if cs[j]["l"] < c["l"]:
                            break
                        if cs[j]["c"] < mid:
                            down = True
                        elif down and cs[j]["c"] > mid and cs[j]["c"] < c["h"]:
                            e = cs[j + 1]["o"]
                            st = c["l"] * 0.997
                            if st < e < c["h"]:
                                res["B 꼬리 절반 다시 위 · 익절 꼬리 끝"] = run_exit(cs, n, j + 1, e, st, c["h"], W)
                            break
                    # C 몸통 위(꼬리 시작)까지 내려오면 지정가
                    for j in range(k + 1, min(n - 1, k + 1 + W)):
                        if cs[j]["l"] <= body_top:
                            e = body_top
                            st = c["l"] * 0.997
                            if cs[j]["l"] <= st:
                                v = st / e * 100 - 100
                            else:
                                v = run_exit(cs, n, j + 1, e, st, mid, W)
                            res["C 몸통 위 지정가 · 익절 꼬리 절반"] = v
                            break
                    for tg in tags:
                        for su, v in res.items():
                            R[(tg, su)].append((c["t"], v - COST))
            k += 3 if hit else 1
    out.append(f"\n■ {unit}분봉 · {days}일 (매매 · 승률 · 한 번 평균 · 합 % · 3구간 합 · 큰 수익 5번 빼면)")
    for key in sorted(R, key=lambda x: (x[1], x[0])):
        ts = sorted(R[key])
        if len(ts) < 10:
            continue
        vs = [v for _, v in ts]
        q = [sum(vs[i * len(vs) // 3:(i + 1) * len(vs) // 3]) for i in range(3)]
        sv = sorted(vs)
        ok = all(x > 0 for x in q) and sum(sv[:-5]) > 0
        out.append(f"{'✅' if ok else '❌'} {key[1]} | {key[0]} | {len(vs)}번 · {sum(v > 0 for v in vs) / len(vs) * 100:.0f}% · "
                   f"{sum(vs) / len(vs):+.2f}% · {sum(vs):+.0f}% · {' / '.join(f'{x:+.0f}' for x in q)} · {sum(sv[:-5]):+.0f}%")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
