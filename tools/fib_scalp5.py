"""12/27 엉아 (90일 확인): 피보 짤먹 — 바닥 찍고 '다시 올라와 마감하면' 사기 (떨어지는 칼날 안 잡기)
셋업: 깊게 내려옴(dip) → 그 뒤 8봉 안에 양봉이 reclaim 피보 위로 마감 → 다음 봉 시가에 삼
손절: 내려온 최저점 -0.3% (또는 -1%). 익절: +1% / +1.5% / 피보 0.5 / 0.382 (최대 H봉 들고 감). 수수료 왕복 0.08%"""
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
SETUPS = [("0.886 찍고 → 0.786 위", 0.886, 0.786), ("저점 찍고 → 0.786 위", 1.0, 0.786)]
EX = [("0.5까지·손절 최저점", "0.5", "dip"), ("0.382까지·손절 최저점", "0.382", "dip"), ("익절1.5%·손절 최저점", 1.5, "dip")]
FILT = ["필터 없음", "비트 상승", "파동 5%↑", "비트+파동5%"]
SETS = [(5, 90, 36, 2.0, 24)]


def bmap(c1):
    cl = [x["c"] for x in c1]
    e20 = ema(cl, 20)
    return {x["t"][:13]: cl[k] > e20[k] for k, x in enumerate(c1) if k >= 20}


def prev_h(t):
    return (datetime.fromisoformat(t[:13] + ":00:00") - timedelta(hours=1)).isoformat()[:13]


pool, names, _, _ = pump.hist_pool(dict(days=90, topN=40, minValue=1e9), lambda *a: None, cap=50)
btc = bmap(dt.fetch("KRW-BTC", 60, 90 * 24 + 100))
out = [f"[빗썸] 피보 짤먹 — 바닥 찍고 다시 올라와 마감하면 사기 (코인 {len(pool)}개 · 수수료 포함)"]
for unit, days, N, mv, H in SETS:
    bars = days * 1440 // unit
    R = defaultdict(lambda: defaultdict(float))
    TR = defaultdict(list)
    for m in pool:
        try:
            cs = dt.fetch(m, unit, bars)
        except Exception:
            continue
        n = len(cs)
        half = cs[n // 2]["t"]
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
            fib = lambda r: h - (h - lo) * r
            for name, dr, rr in SETUPS:
                dpx = fib(dr) * (1.003 if dr == 1.0 else 1)
                touch, dip, e_k = None, None, None
                for j in range(i + 4, min(n - 2, i + 4 + N * 2)):
                    c = cs[j]
                    if c["l"] < lo * 0.97 or (touch is None and c["h"] > h):
                        break
                    if touch is None:
                        if c["l"] <= dpx:
                            touch, dip = j, c["l"]
                            if c["c"] > fib(rr) and c["c"] > c["o"]:
                                e_k = j + 1
                                break
                        continue
                    dip = min(dip, c["l"])
                    if j - touch > 8:
                        break
                    if c["c"] > fib(rr) and c["c"] > c["o"]:
                        e_k = j + 1
                        break
                if e_k is None or e_k >= n:
                    continue
                e = cs[e_k]["o"]
                t = cs[e_k]["t"]
                b = btc.get(prev_h(t), False)
                ok = {"필터 없음": True, "비트 상승": b, "파동 5%↑": big, "비트+파동5%": b and big}
                res = {}
                for en, tp, sk in EX:
                    st = dip * 0.997 if sk == "dip" else e * 0.99
                    tgt = e * (1 + tp / 100) if isinstance(tp, float) else fib(float(tp))
                    if st >= e or tgt <= e * 1.002:
                        res[en] = None
                        continue
                    r_ = None
                    for k in range(e_k, min(n, e_k + H)):
                        if cs[k]["l"] <= st:
                            r_ = (min(cs[k]["o"], st) if k > e_k else st) / e * 100 - 100
                            break
                        if cs[k]["h"] >= tgt:
                            r_ = tgt / e * 100 - 100
                            break
                    if r_ is None:
                        r_ = cs[min(n - 1, e_k + H - 1)]["c"] / e * 100 - 100
                    res[en] = r_ - FEE
                risk = (e - dip * 0.997) / e * 100
                for f, yes in ok.items():
                    if not yes:
                        continue
                    x = R[(name, f)]
                    x["n"] += 1
                    x["risk"] += risk
                    for en, v in res.items():
                        if v is None:
                            continue
                        TR[(name, f, en)].append((t, v))
                        x["c" + en] += 1
                        x["w" + en] += v > 0
                        x["s" + en] += v
                        if t >= half:
                            x["b" + en] += v
            i += 4
    out.append(f"\n■ {unit}분봉 · {days}일 · 최대 {H * unit}분 보유 (승률 · 한 번 평균 · 뒤쪽 절반 합)")
    out.append("셋업 · 필터 | 횟수 | 평균 손절폭 | " + " | ".join(en for en, _, _ in EX))
    for name, _, _ in SETUPS:
        for f in FILT:
            x = R[(name, f)]
            if not x["n"]:
                continue
            cells = " | ".join(
                f"{x['w' + en] / x['c' + en] * 100:.0f}% {x['s' + en] / x['c' + en]:+.2f}% (뒤 {x['b' + en]:+.0f})" if x["c" + en] else "-"
                for en, _, _ in EX)
            out.append(f"{name} · {f} | {int(x['n'])} | -{x['risk'] / x['n']:.1f}% | {cells}")
            for en, _, _ in EX:
                ts = sorted(TR[(name, f, en)])
                if len(ts) < 10:
                    continue
                q = [sum(v for _, v in ts[k * len(ts) // 3:(k + 1) * len(ts) // 3]) for k in range(3)]
                vs = sorted(v for _, v in ts)
                out.append(f"     └ {en}: 3구간(매매 수 같게) {' / '.join(f'{a:+.0f}%' for a in q)} · 큰 수익 5번 빼면 {sum(vs[:-5]):+.0f}% · 기간 {ts[0][0][:10]}~{ts[-1][0][:10]}")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
