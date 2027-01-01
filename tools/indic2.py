"""1/1 엉아: 보조지표 분석 2 — 돈치안 · 슈퍼트렌드 · SAR · 아룬 · 골든크로스 · 회귀기울기 · RSI2 · 스토RSI · ROC · TRIX · 다이버전스 · CMF · A/D · 저점VWAP · NR7 · 인사이드바 · 갭 · 적삼병 · 샛별 · 유성 · 하락장악 · 고저점 구조 · 상대강도 순위 · 시장 폭 · 알트/비트 · 월·날짜
일봉(1시간봉을 09:00 기준으로 묶음) · 빗썸 전체 · 최대 8년 · 20일 평균 거래대금 1억↑ 날만
결과: 그 뒤 14일 안에 2배 · +50% · -20% 확률, 14일 뒤 평균, 3일 뒤 평균 (앞4년/뒤4년)
BT_BODY {"part": k, "parts": N}"""
import json
import math
import os
import sys
from bisect import bisect_right
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import scanner  # noqa: E402

b = json.loads(os.environ.get("BT_BODY") or "{}")
PART, PARTS = int(b.get("part", 0)), int(b.get("parts", 1))
pre = f"{scanner.EXCHANGE}_"
mkts = [f[len(pre):-8] for f in sorted(os.listdir(dt._CDIR)) if f.startswith(pre) and f.endswith("_60.json")]
mine = [m for i, m in enumerate(mkts) if i % PARTS == PART]


def daily(m):
    got, _ = dt._cload(m, 60)
    rows = [dt._conv(x) for _, x in sorted(got.items())]
    out, cur = [], None
    for r in rows:
        d = (r["ts"] - timedelta(hours=9)).date()
        if cur is None or cur["d"] != d:
            if cur:
                out.append(cur)
            cur = dict(d=d, o=r["o"], h=r["h"], l=r["l"], c=r["c"], v=r["v"], val=r["v"] * r["c"])
        else:
            cur["h"] = max(cur["h"], r["h"])
            cur["l"] = min(cur["l"], r["l"])
            cur["c"] = r["c"]
            cur["v"] += r["v"]
            cur["val"] += r["v"] * r["c"]
    if cur:
        out.append(cur)
    return out[:-1]


def ema(xs, n):
    k, e, o = 2 / (n + 1), None, []
    for x in xs:
        e = x if e is None else e + k * (x - e)
        o.append(e)
    return o


def sma(xs, n):
    o, s = [None] * len(xs), 0.0
    for i, x in enumerate(xs):
        s += x
        if i >= n:
            s -= xs[i - n]
        if i >= n - 1:
            o[i] = s / n
    return o


def wilder(xs, n):
    o, a = [None] * len(xs), None
    for i, x in enumerate(xs):
        if i == n - 1:
            a = sum(xs[:n]) / n
        elif i >= n:
            a = (a * (n - 1) + x) / n
        o[i] = a
    return o



# ── 1) 코인마다 일봉 지표 계산 (시장 전체 비교용 값도 모음) ──
E = {
    "돈치안 20일 신고가 돌파(1)": [0.5], "돈치안 55일 신고가 돌파(1)": [0.5], "돈치안 20일 신저가(1)": [0.5],
    "슈퍼트렌드 위(1)": [0.5], "슈퍼트렌드 오늘 위로 전환(1)": [0.5], "파라볼릭 SAR 위(1)": [0.5],
    "아룬 업-다운": [-80, -40, 0, 40, 80], "골든크로스 50/200 오늘~5일(1)": [0.5], "50일선 > 200일선(1)": [0.5],
    "20일 회귀 기울기 %/일": [-2, -0.5, 0, 0.5, 2, 5],
    "RSI(2)": [5, 10, 30, 70, 90, 95], "스토캐스틱 RSI": [0.1, 0.2, 0.5, 0.8, 0.9],
    "ROC 10일%": [-30, -10, 0, 10, 30, 60], "TRIX 위로 꺾임(1)": [0.5],
    "RSI 상승 다이버전스(1)": [0.5], "RSI 하락 다이버전스(1)": [0.5], "MACD 상승 다이버전스(1)": [0.5],
    "CMF(20)": [-0.2, -0.1, 0, 0.1, 0.2], "A/D 20일 신고가(1)": [0.5], "60일 저점 VWAP 위 거리%": [-20, -5, 0, 5, 20, 50],
    "NR7(1)": [0.5], "인사이드바(1)": [0.5], "NR7 다음날 고가 돌파(1)": [0.5], "갭 상승 3%↑(1)": [0.5],
    "적삼병(1)": [0.5], "샛별형(1)": [0.5], "유성형(1)": [0.5], "하락 장악형(1)": [0.5],
    "고점·저점 둘 다 높이기(최근 3구간)(1)": [0.5], "고점·저점 둘 다 낮추기(1)": [0.5],
    "상대강도 30일 순위(상위%)": [5, 10, 20, 40, 60, 80], "상대강도 90일 순위(상위%)": [5, 10, 20, 40, 60, 80],
    "시장 폭: 20일선 위 코인 비율%": [20, 35, 50, 65, 80], "시장 폭 5일 변화%p": [-20, -10, 0, 10, 20],
    "알트 평균 30일 - 비트 30일 %p": [-20, -10, 0, 10, 20], "월": [2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12], "날짜(일)": [6, 11, 16, 21, 26],
}
ROWS = {}     # 날짜 -> [(코인, 30일수익, 90일수익, 20일선위, 특징dict, 결과)]
BD = None
for m in mine:
    try:
        D = daily(m)
    except Exception:
        continue
    n = len(D)
    if m == "KRW-BTC":
        BD = {x["d"]: x["c"] for x in D}
    if n < 260:
        continue
    o = [x["o"] for x in D]; h = [x["h"] for x in D]; lo = [x["l"] for x in D]; c = [x["c"] for x in D]
    v = [x["v"] for x in D]; val = [x["val"] for x in D]
    m20, m50, m200 = sma(c, 20), sma(c, 50), sma(c, 200)
    tr = [h[0] - lo[0]] + [max(h[i] - lo[i], abs(h[i] - c[i - 1]), abs(lo[i] - c[i - 1])) for i in range(1, n)]
    atr10 = wilder(tr, 10)
    # 슈퍼트렌드(10, 3)
    st_up = [None] * n; st_dir = [1] * n; fu = fl = None
    for i in range(10, n):
        mid = (h[i] + lo[i]) / 2
        bu, bl = mid + 3 * atr10[i], mid - 3 * atr10[i]
        fu = bu if fu is None or bu < fu or c[i - 1] > fu else fu
        fl = bl if fl is None or bl > fl or c[i - 1] < fl else fl
        st_dir[i] = 1 if c[i] > fu else -1 if c[i] < fl else st_dir[i - 1]
    # 파라볼릭 SAR
    sar = [lo[0]] * n; bull = True; ep = h[0]; af = 0.02
    for i in range(1, n):
        s = sar[i - 1] + af * (ep - sar[i - 1])
        if bull:
            s = min(s, lo[i - 1], lo[i - 2] if i > 1 else lo[i - 1])
            if lo[i] < s:
                bull, s, ep, af = False, ep, lo[i], 0.02
            elif h[i] > ep:
                ep, af = h[i], min(0.2, af + 0.02)
        else:
            s = max(s, h[i - 1], h[i - 2] if i > 1 else h[i - 1])
            if h[i] > s:
                bull, s, ep, af = True, ep, h[i], 0.02
            elif lo[i] < ep:
                ep, af = lo[i], min(0.2, af + 0.02)
        sar[i] = s if bull else -s      # 부호로 방향 저장
    # RSI14 · RSI2
    def rsi_(n_):
        out = [None] * n; ag = al = 0.0
        for i in range(1, n):
            d = c[i] - c[i - 1]; g, l_ = max(d, 0), max(-d, 0)
            if i <= n_:
                ag += g / n_; al += l_ / n_
            else:
                ag = (ag * (n_ - 1) + g) / n_; al = (al * (n_ - 1) + l_) / n_
            if i >= n_:
                out[i] = 100 - 100 / (1 + ag / al) if al else 100
        return out
    r14, r2 = rsi_(14), rsi_(2)
    e12, e26 = ema(c, 12), ema(c, 26)
    macd = [a - b_ for a, b_ in zip(e12, e26)]
    t1 = ema(ema(ema(c, 15), 15), 15)
    trix = [None] + [(t1[i] / t1[i - 1] - 1) * 100 if t1[i - 1] else 0 for i in range(1, n)]
    mfm = [((c[i] - lo[i]) - (h[i] - c[i])) / (h[i] - lo[i]) if h[i] > lo[i] else 0 for i in range(n)]
    ad = [0.0]
    for i in range(1, n):
        ad.append(ad[-1] + mfm[i] * v[i])
    for t in range(210, n - 14):
        if sum(val[t - 19:t + 1]) / 20 < 1e8 or not c[t]:
            continue
        rg = (h[t] - lo[t]) or 1e-12; body = abs(c[t] - o[t])
        # 회귀 기울기
        ys = c[t - 19:t + 1]; xm = 9.5; ym = sum(ys) / 20
        slope = sum((i - xm) * (y - ym) for i, y in enumerate(ys)) / sum((i - xm) ** 2 for i in range(20)) / c[t] * 100
        sr = [r14[j] for j in range(t - 13, t + 1)]
        stor = (r14[t] - min(sr)) / (max(sr) - min(sr)) if max(sr) > min(sr) else 0.5
        # 다이버전스: 최근 10일 저가가 그 전 10~30일 저가보다 낮은데 RSI/MACD는 더 높음
        i1 = min(range(t - 9, t + 1), key=lambda j: lo[j]); i0 = min(range(t - 30, t - 10), key=lambda j: lo[j])
        j1 = max(range(t - 9, t + 1), key=lambda j: h[j]); j0 = max(range(t - 30, t - 10), key=lambda j: h[j])
        il = min(range(t - 59, t + 1), key=lambda j: lo[j])
        vw = sum(((h[j] + lo[j] + c[j]) / 3) * v[j] for j in range(il, t + 1)) / (sum(v[il:t + 1]) or 1e-12)
        ranges = [h[j] - lo[j] for j in range(t - 6, t + 1)]
        nr7p = (h[t - 1] - lo[t - 1]) <= min(h[j] - lo[j] for j in range(t - 7, t))
        seg = [(max(h[t - 29 + 10 * k:t - 19 + 10 * k]), min(lo[t - 29 + 10 * k:t - 19 + 10 * k])) for k in range(3)]
        ar_up = 100 * (25 - (t - max(range(t - 25, t + 1), key=lambda j: h[j]))) / 25
        ar_dn = 100 * (25 - (t - min(range(t - 25, t + 1), key=lambda j: lo[j]))) / 25
        f = {
            "돈치안 20일 신고가 돌파(1)": 1 if c[t] > max(h[t - 20:t]) else 0, "돈치안 55일 신고가 돌파(1)": 1 if c[t] > max(h[t - 55:t]) else 0,
            "돈치안 20일 신저가(1)": 1 if c[t] < min(lo[t - 20:t]) else 0,
            "슈퍼트렌드 위(1)": 1 if st_dir[t] == 1 else 0, "슈퍼트렌드 오늘 위로 전환(1)": 1 if st_dir[t] == 1 and st_dir[t - 1] == -1 else 0,
            "파라볼릭 SAR 위(1)": 1 if sar[t] > 0 else 0, "아룬 업-다운": ar_up - ar_dn,
            "골든크로스 50/200 오늘~5일(1)": 1 if m50[t] > m200[t] and m50[t - 5] <= m200[t - 5] else 0, "50일선 > 200일선(1)": 1 if m50[t] > m200[t] else 0,
            "20일 회귀 기울기 %/일": slope, "RSI(2)": r2[t], "스토캐스틱 RSI": stor, "ROC 10일%": (c[t] / c[t - 10] - 1) * 100,
            "TRIX 위로 꺾임(1)": 1 if trix[t] > trix[t - 1] and trix[t - 1] <= trix[t - 2] else 0,
            "RSI 상승 다이버전스(1)": 1 if lo[i1] < lo[i0] and r14[i1] > r14[i0] + 3 else 0,
            "RSI 하락 다이버전스(1)": 1 if h[j1] > h[j0] and r14[j1] < r14[j0] - 3 else 0,
            "MACD 상승 다이버전스(1)": 1 if lo[i1] < lo[i0] and macd[i1] > macd[i0] else 0,
            "CMF(20)": sum(mfm[j] * v[j] for j in range(t - 19, t + 1)) / (sum(v[t - 19:t + 1]) or 1e-12),
            "A/D 20일 신고가(1)": 1 if ad[t] >= max(ad[t - 19:t + 1]) else 0, "60일 저점 VWAP 위 거리%": (c[t] / vw - 1) * 100,
            "NR7(1)": 1 if rg <= min(ranges) else 0, "인사이드바(1)": 1 if h[t] <= h[t - 1] and lo[t] >= lo[t - 1] else 0,
            "NR7 다음날 고가 돌파(1)": 1 if nr7p and c[t] > h[t - 1] else 0, "갭 상승 3%↑(1)": 1 if o[t] >= c[t - 1] * 1.03 and c[t] > o[t] else 0,
            "적삼병(1)": 1 if all(c[j] > o[j] and c[j] > c[j - 1] for j in (t - 2, t - 1, t)) else 0,
            "샛별형(1)": 1 if c[t - 2] < o[t - 2] and abs(c[t - 1] - o[t - 1]) < 0.3 * abs(c[t - 2] - o[t - 2]) and c[t] > o[t] and c[t] > (o[t - 2] + c[t - 2]) / 2 else 0,
            "유성형(1)": 1 if (h[t] - max(o[t], c[t])) >= 2 * body and (min(o[t], c[t]) - lo[t]) <= body and c[t] > m20[t] else 0,
            "하락 장악형(1)": 1 if c[t - 1] > o[t - 1] and c[t] < o[t] and o[t] >= c[t - 1] and c[t] <= o[t - 1] else 0,
            "고점·저점 둘 다 높이기(최근 3구간)(1)": 1 if seg[0][0] < seg[1][0] < seg[2][0] and seg[0][1] < seg[1][1] < seg[2][1] else 0,
            "고점·저점 둘 다 낮추기(1)": 1 if seg[0][0] > seg[1][0] > seg[2][0] and seg[0][1] > seg[1][1] > seg[2][1] else 0,
            "월": D[t]["d"].month, "날짜(일)": D[t]["d"].day,
        }
        c0 = c[t]
        mx = max(c[t + 1:t + 15]) / c0 - 1; mn = min(lo[t + 1:t + 15]) / c0 - 1
        res = [1, mx >= 1, mx >= 0.5, mn <= -0.2, c[t + 14] / c0 - 1, c[t + 3] / c0 - 1]
        ROWS.setdefault(D[t]["d"], []).append((c[t] / c[t - 30] - 1, c[t] / c[t - 90] - 1, c[t] > m20[t], f, res))
# ── 2) 날짜마다 전체 코인 비교 (상대강도 순위 · 시장 폭 · 알트/비트) ──
ST = {}
dates = sorted(ROWS)
breadth = {d: sum(1 for r in ROWS[d] if r[2]) / len(ROWS[d]) * 100 for d in dates if len(ROWS[d]) >= 20}
bl = sorted(breadth)
for d in dates:
    rs = ROWS[d]
    if len(rs) < 20:
        continue
    s30 = sorted(r[0] for r in rs); s90 = sorted(r[1] for r in rs)
    k = bl.index(d)
    bch = breadth[d] - breadth[bl[k - 5]] if k >= 5 else None
    alt30 = sum(r[0] for r in rs) / len(rs) * 100
    b30 = None
    if BD and d in BD:
        from datetime import timedelta as _td
        p = BD.get(d - _td(days=30))
        b30 = (BD[d] / p - 1) * 100 if p else None
    era = "앞" if str(d)[:4] <= "2022" else "뒤"
    for r in rs:
        f = dict(r[3])
        f["상대강도 30일 순위(상위%)"] = 100 - bisect_right(s30, r[0]) / len(s30) * 100
        f["상대강도 90일 순위(상위%)"] = 100 - bisect_right(s90, r[1]) / len(s90) * 100
        f["시장 폭: 20일선 위 코인 비율%"] = breadth[d]
        f["시장 폭 5일 변화%p"] = bch
        f["알트 평균 30일 - 비트 30일 %p"] = alt30 - b30 if b30 is not None else None
        for nm, x in f.items():
            if x is None:
                continue
            kk = f"{nm}|{bisect_right(E[nm], x)}|{era}"
            s = ST.setdefault(kk, [0] * 6)
            for i in range(6):
                s[i] += r[4][i]
print("INDJSON " + json.dumps(dict(part=PART, st=ST, e=E), ensure_ascii=False))
print("===== 결과 =====\n코인", len(mine), "날짜", len(dates))
