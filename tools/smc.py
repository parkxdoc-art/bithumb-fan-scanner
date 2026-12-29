"""12/29 엉아 (2차: + 비트 상승 · 거래량 터진 파동): SMC(스마트 머니) 겹침 매매 — 구조 돌파(BOS) 뒤 되돌림에서 피보 0.618~0.786 · FVG(가격 공백) · 상승 추세선이 겹칠 때만 삼
- 고점/저점: 앞뒤 3봉 중 가장 높은/낮은 봉 · BOS: 종가가 직전 고점 위 마감 · 파동: BOS 전 최근 저점 → BOS 뒤 고점(확정)
- FVG: 파동 안에서 봉[k-1] 고가 < 봉[k+1] 저가 (그 사이 빈 구간) · 추세선: 파동 저점과 그 전 더 낮은 저점을 이은 선
- 진입: 지정가(구간 윗선) 닿으면 삼 / 또는 확인형: 구간 닿은 뒤 양봉이 0.618 위로 마감하면 다음 봉 시가
- 손절: 파동 저점 -0.5% · 익절: 파동 고점(0) / 1.272 확장 · 최대 보유 48봉 · 비용 왕복 0.18% (수수료+밀림)"""
import os
import sys
import time
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import pump  # noqa: E402

t0 = time.time()
COST = 0.18
SETS = [(15, 365)]   # 12/29 3차: 15분봉 1년으로 확인
K = 3


def piv(cs, i, hi=True):
    v = cs[i]["h"] if hi else cs[i]["l"]
    return all((cs[j]["h"] < v if hi else cs[j]["l"] > v) for j in range(i - K, i + K + 1) if j != i)


def exit_(cs, k0, e, st, tg, H=48, same=True):
    n = len(cs)
    if same and cs[k0 - 1]["l"] <= st:
        return st / e * 100 - 100
    for k in range(k0, min(n, k0 + H)):
        c = cs[k]
        if c["l"] <= st:
            return (min(c["o"], st) if k > k0 else st) / e * 100 - 100
        if c["h"] >= tg:
            return tg / e * 100 - 100
    return cs[min(n - 1, k0 + H - 1)]["c"] / e * 100 - 100


from datetime import datetime, timedelta
from scanner import ema
bd = dt.fetch_days("KRW-BTC", 420)
_bc = [x["c"] for x in bd]
_be = ema(_bc, 20)
BTCD = {x["t"][:10]: _bc[k] > _be[k] for k, x in enumerate(bd) if k >= 20}
b1 = dt.fetch("KRW-BTC", 60, 365 * 24 + 100)
_c1 = [x["c"] for x in b1]
_e1 = ema(_c1, 20)
BTCH = {x["t"][:13]: _c1[k] > _e1[k] for k, x in enumerate(b1) if k >= 20}


def btc_ok(t):
    d = (datetime.fromisoformat(t[:10]) - timedelta(days=1)).strftime("%Y-%m-%d")
    h = (datetime.fromisoformat(t[:13] + ":00:00") - timedelta(hours=1)).isoformat()[:13]
    return BTCD.get(d, False) and BTCH.get(h, False)


pool, names, _, _ = pump.hist_pool(dict(days=365, topN=60, minValue=1e9), lambda *a: None, cap=80)
out = [f"[빗썸] SMC 겹침 매매 (코인 {len(pool)}개 · 비용 {COST}%)  통과: 4구간 모두 + · 큰 수익 5번 빼도 + · 30번↑"]
for unit, days in SETS:
    R = defaultdict(list)
    for m in pool:
        try:
            cs = dt.fetch(m, unit, days * 1440 // unit)
        except Exception:
            continue
        n = len(cs)
        if n < 200:
            continue
        lows = [i for i in range(K, n - K) if piv(cs, i, False)]
        highs = [i for i in range(K, n - K) if piv(cs, i, True)]
        used = -1
        for hi_k in highs:
            if hi_k <= used or hi_k + K + 1 >= n:
                continue
            prev_hi = [h for h in highs if h < hi_k]
            if not prev_hi:
                continue
            ph = prev_hi[-1]
            lw = [l for l in lows if ph < l < hi_k] or [l for l in lows if l < hi_k][-1:]
            if not lw:
                continue
            lk = min(lw, key=lambda l: cs[l]["l"])
            H, L = cs[hi_k]["h"], cs[lk]["l"]
            # BOS: 저점 뒤 고점까지 사이에 종가가 직전 고점(ph) 위 마감
            if not any(cs[j]["c"] > cs[ph]["h"] for j in range(lk + 1, hi_k + 1)) or L <= 0 or H / L - 1 < 0.04:
                continue
            f618, f786 = H - (H - L) * 0.618, H - (H - L) * 0.786
            # FVG (파동 안 · 피보 구간과 겹치는 것)
            fvg = None
            for k in range(lk + 1, hi_k):
                a, b = cs[k - 1]["h"], cs[k + 1]["l"]
                if b > a and a <= f618 and b >= f786:
                    fvg = (a, b)
                    break
            # 추세선: lk 전 더 낮은 저점과 lk를 잇기
            l0 = [l for l in lows if l < lk and cs[l]["l"] < L and lk - l <= 120]
            line = None
            if l0:
                a0 = l0[-1]
                slope = (L - cs[a0]["l"]) / (lk - a0)
                line = lambda k, a0=a0, s=slope: cs[a0]["l"] + s * (k - a0)
            vols = [x["v"] for x in cs]
            vbig = False
            for k in range(max(lk, 20), hi_k + 1):
                av = sum(vols[k - 20:k]) / 20
                if av > 0 and vols[k] >= av * 3:
                    vbig = True
                    break
            st = L * 0.995
            tg0, tg1 = H, H + (H - L) * 0.272
            touched = None
            for j in range(hi_k + K + 1, min(n - 1, hi_k + 100)):
                c = cs[j]
                if c["h"] > H or c["l"] < L:
                    break
                if c["l"] <= f618:
                    touched = j
                    break
            if touched is None:
                continue
            used = touched
            j = touched
            c = cs[j]
            has_fvg = fvg is not None and c["l"] <= fvg[1]
            near_tl = line is not None and abs(min(c["l"], f618) / line(j) - 1) <= 0.01
            tags = ["A 피보 0.618~0.786만"]
            if has_fvg:
                tags.append("B 피보 + FVG")
            if near_tl:
                tags.append("C 피보 + 추세선")
            if has_fvg and near_tl:
                tags.append("D 피보 + FVG + 추세선 (셋 다)")
            bok = btc_ok(c["t"])
            base = [x for x in tags if not x.startswith("A")]
            for x in base:
                if bok:
                    tags.append(x + " + 비트 상승")
                if vbig:
                    tags.append(x + " + 거래량 3배")
                if bok and vbig:
                    tags.append(x + " + 비트 + 거래량")
            top = min(f618, fvg[1]) if has_fvg else f618
            e_lim = min(c["o"], top)
            # 확인형: 닿은 뒤 6봉 안에 양봉이 0.618 위로 마감 → 다음 봉 시가
            ck = next((k for k in range(j, min(n - 1, j + 6)) if cs[k]["c"] > f618 and cs[k]["c"] > cs[k]["o"] and min(x["l"] for x in cs[j:k + 1]) > L), None)
            for tg_name, tg in (("익절 고점", tg0), ("익절 1.272", tg1)):
                v1 = exit_(cs, j + 1, e_lim, st, tg) - COST
                for tg_tag in tags:
                    R[(tg_tag, "지정가", tg_name)].append((c["t"], v1))
                if False and ck is not None and ck + 1 < n:
                    e2 = cs[ck + 1]["o"]
                    if st < e2 < tg:
                        v2 = exit_(cs, ck + 1, e2, st, tg, same=False) - COST
                        for tg_tag in tags:
                            R[(tg_tag, "확인 뒤", tg_name)].append((c["t"], v2))
    out.append(f"\n■ {unit}분봉 · {days}일 (매매 · 승률 · 한 번 평균 · 4구간 합 · 큰 수익 5번 빼면)")
    for key in sorted(R):
        ts = sorted(R[key])
        if len(ts) < 8:
            continue
        vs = [v for _, v in ts]
        if "비트" not in key[0]:
            continue
        q = [sum(vs[i * len(vs) // 4:(i + 1) * len(vs) // 4]) for i in range(4)]
        sv = sorted(vs)
        ok = all(x > 0 for x in q) and sum(sv[:-5]) > 0 and len(vs) >= 30
        out.append(f"{'✅' if ok else '❌'} {key[0]} · {key[1]} · {key[2]} | {len(vs)}번 · {sum(v > 0 for v in vs) / len(vs) * 100:.0f}% · "
                   f"{sum(vs) / len(vs):+.2f}% · {' / '.join(f'{x:+.0f}' for x in q)} · {sum(sv[:-5]):+.0f}%")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
