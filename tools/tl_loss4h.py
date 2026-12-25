"""12/25 엉아: 📐 지금 알림 규칙(빗썸 4시간봉 · 10억↑ · 터치 4↑ · 깊이 -15%)에서 성공률 더 올릴 방법 · 거꾸로 검사 (2년)
원래: 📐 추세선 1시간봉 '거꾸로 검사' — 들어가지 말았어야 할(손해 본) 거래가 어떤 특징이었는지 찾기
1시간봉 · 터치 5↑ · 거래량 2배 · 비트 1시간 50EMA 위 · 되돌림 진입 · 손절 -3% · 익절 +6% · 최대 10일 (빗썸 1년 735번)
- 진입 때 알 수 있는 특징 20여 개를 붙이고, 특징마다 5칸(적은 값 → 큰 값)으로 나눠 승률·평균 수익을 봄
- 운으로 고르는 걸 막으려고: '앞 반년'에서 제일 나쁜 칸을 찾고 → 그 칸을 빼면 '뒤 반년'도 좋아지는지 확인"""
import os
import sys
import time
from bisect import bisect_right
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import pump  # noqa: E402
import tl_alert as ta  # noqa: E402

DAYS, COST, SL, TP, HOLD = 730, 0.25, 3, 6, 60
BARS = DAYS * 6 + 300
t0 = time.time()
pool, names, _, note = pump.hist_pool(dict(days=DAYS, topN=9999, minValue=1e9), lambda *a: None, cap=9999)
def agg(cs):
    """1시간봉 → 2시간봉 (한국 시간 홀수 시 시작 · 4시간봉과 같은 기준) · 1시간봉 2개가 다 있는 것만"""
    out, g = [], {}
    for x in cs:
        st = x["ts"] - timedelta(hours=(x["ts"].hour - 1) % 2)
        g.setdefault(st, []).append(x)
    for st in sorted(g):
        b = g[st]
        if len(b) != 2:
            continue
        out.append(dict(o=b[0]["o"], h=max(y["h"] for y in b), l=min(y["l"] for y in b), c=b[1]["c"], v=b[0]["v"] + b[1]["v"],
                        t=b[0]["t"], ts=b[0]["ts"]))
    return out


btc = dt.fetch("KRW-BTC", 240, BARS)
btcup = ta.btc_up_map(btc)
bc = [x["c"] for x in btc]
be200 = ta.ema(bc, 200)
bidx = {x["t"]: k for k, x in enumerate(btc)}
ta.use_live()


def rsi(c, n=14):
    out = [50] * len(c)
    g = l = 0.0
    for i in range(1, len(c)):
        d = c[i] - c[i - 1]
        up, dn = max(d, 0), max(-d, 0)
        if i <= n:
            g += up / n
            l += dn / n
        else:
            g = (g * (n - 1) + up) / n
            l = (l * (n - 1) + dn) / n
        if i >= n:
            out[i] = 100 - 100 / (1 + g / l) if l else 100
    return out


T = []
for n, m in enumerate(pool):
    try:
        cs = dt.fetch(m, 240, BARS)
    except Exception:
        continue
    if len(cs) < 400:
        continue
    o = [x["o"] for x in cs]
    h = [x["h"] for x in cs]
    lo = [x["l"] for x in cs]
    c = [x["c"] for x in cs]
    v = [x["v"] for x in cs]
    R = rsi(c)
    e20, e50, e200 = ta.ema(c, 20), ta.ema(c, 50), ta.ema(c, 200)
    tr = [max(h[k] - lo[k], abs(h[k] - c[k - 1]), abs(lo[k] - c[k - 1])) if k else h[k] - lo[k] for k in range(len(cs))]
    atr = ta.ema(tr, 14)
    idx = {x["t"]: k for k, x in enumerate(cs)}
    tl, done = {"last": {m: cs[ta.W]["t"]}}, []
    ta.process(tl, m, m, cs, btcup, [], done=done)
    for x in done:
        ki, kj = idx[x["t"]], idx[x["tj"]]
        if kj + 1 >= len(cs) or kj < 200:
            continue
        e = o[kj + 1]
        st, tg, pct = e * (1 - SL / 100), e * (1 + TP / 100), None
        for jj in range(kj + 1, min(len(cs), kj + HOLD + 1)):
            if lo[jj] <= st:
                pct = (min(o[jj], st) if jj > kj + 1 else st) / e * 100 - 100 - COST
                break
            if h[jj] >= tg:
                pct = (max(o[jj], tg) if jj > kj + 1 else tg) / e * 100 - 100 - COST
                break
        if pct is None:
            pct = c[min(len(cs) - 1, kj + HOLD)] / e * 100 - 100 - COST
        alt = {}
        for sl_, tp_ in ((3, 3), (3, 4), (3, 5), (3, 7), (3, 8), (3, 10), (2, 4), (2, 6), (4, 6), (4, 8), (5, 8), (5, 10)):
            st2, tg2, p2 = e * (1 - sl_ / 100), e * (1 + tp_ / 100), None
            for jj in range(kj + 1, min(len(cs), kj + HOLD + 1)):
                if lo[jj] <= st2:
                    p2 = (min(o[jj], st2) if jj > kj + 1 else st2) / e * 100 - 100 - COST
                    break
                if h[jj] >= tg2:
                    p2 = (max(o[jj], tg2) if jj > kj + 1 else tg2) / e * 100 - 100 - COST
                    break
            if p2 is None:
                p2 = c[min(len(cs) - 1, kj + HOLD)] / e * 100 - 100 - COST
            alt[f"{sl_}/{tp_}"] = round(p2, 3)
        ka = max(range(ki - ta.W, ki - ta.L), key=lambda k: h[k])
        low = min(lo[ka:ki + 1])
        s = max((h[j] - h[ka]) / (j - ka) for j in range(ka + 1, ki))
        line_j = h[ka] + s * (kj - ka)
        bk = bidx.get(cs[kj]["t"])
        tt = cs[kj]["ts"] + timedelta(hours=4)
        T.append(dict(t=x["t"], m=m, pct=pct, alt=alt, f={
            "하락 깊이 %": (low / h[ka] - 1) * 100,
            "추세선 길이(봉)": ki - ka,
            "추세선 기울기 %/봉": s / h[ka] * 100,
            "돌파 봉 크기 %": (c[ki] / o[ki] - 1) * 100,
            "돌파 봉 윗꼬리 %": (h[ki] / max(o[ki], c[ki]) - 1) * 100,
            "돌파 거래량 배수": v[ki] / (sum(v[ki - 20:ki]) / 20 or 1),
            "돌파→진입 봉 수": kj - ki,
            "진입가 선 위 %": (e / line_j - 1) * 100,
            "눌림 거래량 / 돌파": v[kj] / max(v[ki], 1e-9),
            "돌파 RSI": R[ki],
            "진입 RSI": R[kj],
            "20EMA 대비 %": (c[kj] / e20[kj] - 1) * 100,
            "200EMA 대비 %": (c[kj] / e200[kj] - 1) * 100,
            "50EMA 기울기 %(24봉)": (e50[kj] / e50[kj - 6] - 1) * 100,
            "24시간 등락 %": (c[kj] / c[kj - 6] - 1) * 100,
            "7일 등락 %": (c[kj] / c[kj - 42] - 1) * 100,
            "변동성 ATR %": atr[kj] / c[kj] * 100,
            "24시간 거래대금 억": sum(c[k] * v[k] for k in range(kj - 5, kj + 1)) / 1e8,
            "비트 24시간 %": (bc[bk] / bc[bk - 6] - 1) * 100 if bk and bk >= 6 else 0,
            "비트 200EMA 대비 %": (bc[bk] / be200[bk] - 1) * 100 if bk else 0,
            "진입 시각(시)": tt.hour,
            "요일(월0~일6)": tt.weekday(),
        }))
    if n % 50 == 0:
        print(f"{n}/{len(pool)} {int(time.time() - t0)}초", flush=True)

T.sort(key=lambda x: x["t"])
half = T[len(T) // 2]["t"]
A, B = [x for x in T if x["t"] < half], [x for x in T if x["t"] >= half]


def st_(xs):
    if not xs:
        return "0번"
    ws = [x["pct"] for x in xs]
    return f"{len(ws)}번 승률 {sum(w > 0 for w in ws) / len(ws) * 100:.0f}% 평균 {sum(ws) / len(ws):+.2f}% 합 {sum(ws):+.0f}만"


out = [f"[빗썸] 📐 4시간봉 지금 규칙 거꾸로 검사 · 전체 {st_(T)} (앞 반년 {st_(A)} / 뒤 반년 {st_(B)})", "특징별 5칸 (적은 값→큰 값) · 칸마다 범위 / 승률 / 평균"]
picks = []
for k in T[0]["f"]:
    vals = sorted(x["f"][k] for x in T)
    cut = [vals[len(vals) * q // 5] for q in (1, 2, 3, 4)]
    bins = [[] for _ in range(5)]
    for x in T:
        bins[bisect_right(cut, x["f"][k])].append(x)
    row = []
    for q, b in enumerate(bins):
        lo_ = f"{vals[0]:.3g}" if q == 0 else f"{cut[q - 1]:.3g}"
        hi_ = f"{vals[-1]:.3g}" if q == 4 else f"{cut[q]:.3g}"
        ws = [x["pct"] for x in b]
        row.append(f"[{lo_}~{hi_}] {sum(w > 0 for w in ws) / max(len(ws), 1) * 100:.0f}% {sum(ws) / max(len(ws), 1):+.2f}")
    out.append(f"· {k}: " + " | ".join(row))
    # 앞 반년에서 제일 나쁜 '끝 쪽' 구간(아래 20·40% 또는 위 20·40%) 찾기 → 뒤 반년에서 확인
    av = sorted(x["f"][k] for x in A)
    best = None
    for side in ("아래", "위"):
        for q in (1, 2):
            th = av[len(av) * q // 5] if side == "아래" else av[len(av) * (5 - q) // 5]
            bad = (lambda x, th=th: x["f"][k] < th) if side == "아래" else (lambda x, th=th: x["f"][k] >= th)
            ga = sum(x["pct"] for x in A if not bad(x)) - sum(x["pct"] for x in A)
            if best is None or ga > best[0]:
                best = (ga, side, q, th, bad)
    ga, side, q, th, bad = best
    gb = sum(x["pct"] for x in B if not bad(x)) - sum(x["pct"] for x in B)
    picks.append((gb, k, side, q, th, ga, bad))
out.append("")
out.append("앞 반년에서 '이건 빼자' 고른 구간 → 뒤 반년에서도 좋아지나 (만 원)")
for gb, k, side, q, th, ga, bad in sorted(picks, key=lambda p: -p[0]):
    out.append(f"· {k} {side} {q * 20}% (기준 {th:.3g}) 빼기: 앞 {ga:+.0f}만 → 뒤 {gb:+.0f}만 · 뺀 뒤 뒤 반년 {st_([x for x in B if not bad(x)])}")
# 12/25: 조합 빼기 (앞 반년 기준값) + 거래 하나하나를 로그에 남겨서 다음엔 다시 안 돌리고 분석
import json  # noqa: E402
COMBO = [("7일 등락 %", "위", 3.13), ("하락 깊이 %", "아래", -12), ("200EMA 대비 %", "위", 2.62), ("50EMA 기울기 %(24봉)", "위", 0.515)]
out.append("")
out.append("여러 개 같이 빼기 (뒤 반년 = 고를 때 안 본 기간)")
for r in range(1, len(COMBO) + 1):
    cs_ = COMBO[:r]
    ok = lambda x, cs_=cs_: all((x["f"][k] < th) if sd == "위" else (x["f"][k] >= th) for k, sd, th in cs_)
    out.append(f"· {' + '.join(k for k, _, _ in cs_)} 빼기: 앞 {st_([x for x in A if ok(x)])} / 뒤 {st_([x for x in B if ok(x)])}")
for x in T:
    print("TRADE " + json.dumps(dict(t=x["t"], m=x["m"], p=round(x["pct"], 3), a=x["alt"], f={k: round(v, 4) for k, v in x["f"].items()}), ensure_ascii=False))
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
