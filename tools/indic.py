"""1/1 엉아: 보조지표 분석 — 볼린저밴드 · 켈트너 스퀴즈 · MACD · 스토캐스틱 · ADX · OBV · MFI · CCI · 윌리엄스%R · 이평 배열 · 일목 구름 · 캔들 모양 · 하이킨아시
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


E = {
    "볼린저 %B": [-0.2, 0, 0.2, 0.5, 0.8, 1, 1.2],
    "볼린저 폭%": [5, 10, 20, 35, 60, 100],
    "볼린저 폭 120일 순위(0~1)": [0.05, 0.1, 0.2, 0.4, 0.6, 0.8],
    "스퀴즈 풀리며 상단 돌파(1)": [0.5],
    "켈트너 안에 볼린저(스퀴즈)(1)": [0.5],
    "MACD 골든크로스 오늘(1)": [0.5],
    "MACD 선 0 위(1)": [0.5],
    "MACD 히스토그램 %": [-3, -1, -0.3, 0.3, 1, 3],
    "히스토그램 3일 연속 증가(1)": [0.5],
    "스토캐스틱 %K": [10, 20, 40, 60, 80, 90],
    "스토캐스틱 20 아래서 위로(1)": [0.5],
    "ADX": [15, 20, 25, 35, 50],
    "+DI > -DI(1)": [0.5],
    "OBV 20일 변화(거래량 배수)": [-5, -2, -0.5, 0.5, 2, 5],
    "OBV 60일 신고가 · 가격은 아님(1)": [0.5],
    "MFI": [20, 30, 50, 70, 80],
    "CCI": [-200, -100, 0, 100, 200],
    "윌리엄스 %R": [-90, -80, -50, -20, -10],
    "이평 정배열 5>20>60>120(1)": [0.5],
    "이평 역배열(1)": [0.5],
    "일목 구름 위(1)": [0.5],
    "일목 구름 아래(1)": [0.5],
    "상승 장악형(1)": [0.5],
    "망치형(1)": [0.5],
    "도지(1)": [0.5],
    "장대양봉(몸통 평균 3배↑)(1)": [0.5],
    "하이킨아시 연속 양봉": [1, 2, 3, 5, 8],
    "ATR%(14)": [3, 5, 8, 12, 20],
}
ST = {}
for m in mine:
    try:
        D = daily(m)
    except Exception:
        continue
    n = len(D)
    if n < 200:
        continue
    o = [x["o"] for x in D]
    h = [x["h"] for x in D]
    lo = [x["l"] for x in D]
    c = [x["c"] for x in D]
    v = [x["v"] for x in D]
    val = [x["val"] for x in D]
    m20 = sma(c, 20)
    sd20 = [None] * n
    for i in range(19, n):
        w = c[i - 19:i + 1]
        mu = sum(w) / 20
        sd20[i] = math.sqrt(sum((x - mu) ** 2 for x in w) / 20)
    tr = [h[0] - lo[0]] + [max(h[i] - lo[i], abs(h[i] - c[i - 1]), abs(lo[i] - c[i - 1])) for i in range(1, n)]
    atr = wilder(tr, 14)
    e20 = ema(c, 20)
    atr20 = wilder(tr, 20)
    e12, e26 = ema(c, 12), ema(c, 26)
    macd = [a - b_ for a, b_ in zip(e12, e26)]
    sig = ema(macd, 9)
    hist = [a - b_ for a, b_ in zip(macd, sig)]
    kraw = [None] * n
    for i in range(13, n):
        hh, ll = max(h[i - 13:i + 1]), min(lo[i - 13:i + 1])
        kraw[i] = (c[i] - ll) / (hh - ll) * 100 if hh > ll else 50
    stk = [None] * n
    for i in range(15, n):
        stk[i] = sum(kraw[i - 2:i + 1]) / 3
    up = [0] + [max(h[i] - h[i - 1], 0) if h[i] - h[i - 1] > lo[i - 1] - lo[i] else 0 for i in range(1, n)]
    dn = [0] + [max(lo[i - 1] - lo[i], 0) if lo[i - 1] - lo[i] > h[i] - h[i - 1] else 0 for i in range(1, n)]
    sup, sdn = wilder(up, 14), wilder(dn, 14)
    dx = [None] * n
    for i in range(n):
        if atr[i] and sup[i] is not None:
            pdi, mdi = 100 * sup[i] / atr[i], 100 * sdn[i] / atr[i]
            dx[i] = (100 * abs(pdi - mdi) / (pdi + mdi) if pdi + mdi else 0, pdi, mdi)
    adx = [None] * n
    a = None
    for i in range(n):
        if dx[i] is None:
            continue
        a = dx[i][0] if a is None else (a * 13 + dx[i][0]) / 14
        adx[i] = a
    obv = [0.0]
    for i in range(1, n):
        obv.append(obv[-1] + (v[i] if c[i] > c[i - 1] else -v[i] if c[i] < c[i - 1] else 0))
    tp = [(h[i] + lo[i] + c[i]) / 3 for i in range(n)]
    m5, m60, m120 = sma(c, 5), sma(c, 60), sma(c, 120)
    tpm = sma(tp, 20)
    ha_o, ha_c = [o[0]], [(o[0] + h[0] + lo[0] + c[0]) / 4]
    for i in range(1, n):
        ha_c.append((o[i] + h[i] + lo[i] + c[i]) / 4)
        ha_o.append((ha_o[-1] + ha_c[-2]) / 2)
    ha_s = [0] * n
    for i in range(1, n):
        ha_s[i] = ha_s[i - 1] + 1 if ha_c[i] > ha_o[i] else 0
    bw = [(4 * sd20[i] / m20[i] * 100) if sd20[i] is not None and m20[i] else None for i in range(n)]
    for t in range(130, n - 14):
        if sum(val[t - 19:t + 1]) / 20 < 1e8 or not c[t]:
            continue
        up_, lw_ = m20[t] + 2 * sd20[t], m20[t] - 2 * sd20[t]
        pb = (c[t] - lw_) / (up_ - lw_) if up_ > lw_ else 0.5
        rk = sum(1 for x in bw[t - 119:t + 1] if x is not None and x < bw[t]) / 120
        rk5 = sum(1 for x in bw[t - 124:t - 4] if x is not None and x < bw[t - 5]) / 120
        mfi = None
        pos = sum(tp[j] * v[j] for j in range(t - 13, t + 1) if tp[j] > tp[j - 1])
        neg = sum(tp[j] * v[j] for j in range(t - 13, t + 1) if tp[j] < tp[j - 1])
        mfi = 100 - 100 / (1 + pos / neg) if neg else 100
        md = sum(abs(tp[j] - tpm[t]) for j in range(t - 19, t + 1)) / 20
        cci = (tp[t] - tpm[t]) / (0.015 * md) if md else 0
        hh14, ll14 = max(h[t - 13:t + 1]), min(lo[t - 13:t + 1])
        wr = (hh14 - c[t]) / (hh14 - ll14) * -100 if hh14 > ll14 else -50
        t9, k26 = (max(h[t - 8:t + 1]) + min(lo[t - 8:t + 1])) / 2, (max(h[t - 25:t + 1]) + min(lo[t - 25:t + 1])) / 2
        j = t - 26
        sa = ((max(h[j - 8:j + 1]) + min(lo[j - 8:j + 1])) / 2 + (max(h[j - 25:j + 1]) + min(lo[j - 25:j + 1])) / 2) / 2
        sb = (max(h[j - 51:j + 1]) + min(lo[j - 51:j + 1])) / 2
        body = abs(c[t] - o[t])
        avgb = sum(abs(c[q] - o[q]) for q in range(t - 20, t)) / 20 or 1e-12
        rg = h[t] - lo[t] or 1e-12
        avv = sum(v[t - 20:t]) / 20 or 1e-9
        f = {
            "볼린저 %B": pb, "볼린저 폭%": bw[t], "볼린저 폭 120일 순위(0~1)": rk,
            "스퀴즈 풀리며 상단 돌파(1)": 1 if rk5 < 0.2 and c[t] > up_ else 0,
            "켈트너 안에 볼린저(스퀴즈)(1)": 1 if up_ < e20[t] + 1.5 * atr20[t] and lw_ > e20[t] - 1.5 * atr20[t] else 0,
            "MACD 골든크로스 오늘(1)": 1 if hist[t] > 0 >= hist[t - 1] else 0, "MACD 선 0 위(1)": 1 if macd[t] > 0 else 0,
            "MACD 히스토그램 %": hist[t] / c[t] * 100,
            "히스토그램 3일 연속 증가(1)": 1 if hist[t] > hist[t - 1] > hist[t - 2] > hist[t - 3] else 0,
            "스토캐스틱 %K": stk[t], "스토캐스틱 20 아래서 위로(1)": 1 if stk[t - 1] is not None and stk[t - 1] < 20 <= stk[t] else 0,
            "ADX": adx[t], "+DI > -DI(1)": (1 if dx[t][1] > dx[t][2] else 0) if dx[t] else None,
            "OBV 20일 변화(거래량 배수)": (obv[t] - obv[t - 20]) / avv,
            "OBV 60일 신고가 · 가격은 아님(1)": 1 if obv[t] >= max(obv[t - 59:t + 1]) and c[t] < max(c[t - 59:t + 1]) else 0,
            "MFI": mfi, "CCI": cci, "윌리엄스 %R": wr,
            "이평 정배열 5>20>60>120(1)": 1 if m5[t] > m20[t] > m60[t] > m120[t] else 0,
            "이평 역배열(1)": 1 if m5[t] < m20[t] < m60[t] < m120[t] else 0,
            "일목 구름 위(1)": 1 if c[t] > max(sa, sb) else 0, "일목 구름 아래(1)": 1 if c[t] < min(sa, sb) else 0,
            "상승 장악형(1)": 1 if c[t - 1] < o[t - 1] and c[t] > o[t] and o[t] <= c[t - 1] and c[t] >= o[t - 1] else 0,
            "망치형(1)": 1 if (min(o[t], c[t]) - lo[t]) >= 2 * body and (h[t] - max(o[t], c[t])) <= body and c[t] < m20[t] else 0,
            "도지(1)": 1 if body <= 0.1 * rg else 0,
            "장대양봉(몸통 평균 3배↑)(1)": 1 if c[t] > o[t] and body >= 3 * avgb else 0,
            "하이킨아시 연속 양봉": ha_s[t], "ATR%(14)": atr[t] / c[t] * 100 if atr[t] else None,
        }
        c0 = c[t]
        mx = max(c[t + 1:t + 15]) / c0 - 1
        mn = min(lo[t + 1:t + 15]) / c0 - 1
        row = [1, mx >= 1, mx >= 0.5, mn <= -0.2, c[t + 14] / c0 - 1, c[t + 3] / c0 - 1]
        era = "앞" if str(D[t]["d"])[:4] <= "2022" else "뒤"
        for nm, x in f.items():
            if x is None:
                continue
            k = f"{nm}|{bisect_right(E[nm], x)}|{era}"
            s = ST.setdefault(k, [0] * 6)
            for i in range(6):
                s[i] += row[i]
print("INDJSON " + json.dumps(dict(part=PART, st=ST, e=E), ensure_ascii=False))
print("===== 결과 =====\n조각", PART)
