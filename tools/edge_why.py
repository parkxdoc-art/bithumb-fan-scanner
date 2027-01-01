"""1/1 엉아 2: 거꾸로 보기 — 다음 24시간에 크게 오른 것(+10%↑)·크게 빠진 것(-10%↓)만 모아서, 그 직전 모습이 평소와 뭐가 달랐나
BT_BODY {"part": k, "parts": N} 코인을 N조각으로 나눠 동시에 · 결과는 JSON으로 찍고 모아서 봄
- 거래대금 24시간 10억↑ 인 때만 (실제로 살 수 있는 때) · 3봉마다 한 번 표본
- 앞 4년(~2022) / 뒤 4년(2023~) 따로 셈 → 둘 다 같은 방향이어야 믿을 만함"""
import json
import os
import sys
from bisect import bisect_right

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import scanner  # noqa: E402

b = json.loads(os.environ.get("BT_BODY") or "{}")
PART, PARTS = int(b.get("part", 0)), int(b.get("parts", 1))
pre = f"{scanner.EXCHANGE}_"
files = sorted(f for f in os.listdir(dt._CDIR) if f.startswith(pre) and f.endswith("_60.json"))
mkts = [f[len(pre):-8] for f in files]
mine = [m for i, m in enumerate(mkts) if i % PARTS == PART]


def load(m):
    got, _ = dt._cload(m, 60)
    rows = [dt._conv(x) for _, x in sorted(got.items())]
    return dt.continuous(rows, 60) if rows else []


def ema(xs, n):
    k, e, o = 2 / (n + 1), None, []
    for x in xs:
        e = x if e is None else e + k * (x - e)
        o.append(e)
    return o


def rsi(cl, n=14):
    o, ag, al = [None] * len(cl), 0.0, 0.0
    for i in range(1, len(cl)):
        d = cl[i] - cl[i - 1]
        g, l = max(d, 0), max(-d, 0)
        if i <= n:
            ag += g / n
            al += l / n
        else:
            ag = (ag * (n - 1) + g) / n
            al = (al * (n - 1) + l) / n
        if i >= n:
            o[i] = 100 - 100 / (1 + ag / al) if al else 100
    return o


btc = load("KRW-BTC")
bts = [x["t"][:13] for x in btc]
bcl = [x["c"] for x in btc]
be200 = ema(bcl, 200)

EDGES = {
    "1시간 등락%": [-3, -1.5, -0.5, 0.5, 1.5, 3, 6],
    "4시간 등락%": [-6, -3, -1, 1, 3, 6, 12],
    "24시간 등락%": [-10, -5, -2, 2, 5, 10, 20, 40],
    "7일 등락%": [-20, -10, -3, 3, 10, 20, 40, 80],
    "이번 봉 거래량/24시간 평균": [0.5, 1, 2, 3, 5, 10],
    "24시간 거래대금/7일 평균": [0.5, 0.8, 1.2, 2, 3, 5],
    "RSI(14)": [20, 30, 40, 50, 60, 70, 80],
    "20봉선 거리%": [-5, -2, -0.5, 0.5, 2, 5, 10],
    "200봉선 거리%": [-20, -10, -3, 0, 3, 10, 20, 40],
    "일봉 20일선 거리%": [-20, -10, -3, 0, 3, 10, 20, 40],
    "7일 고점 대비%": [-40, -25, -15, -8, -3, -0.01],
    "변동성 24h/7일": [0.5, 0.7, 0.9, 1.1, 1.5, 2, 3],
    "연속 양봉 수": [1, 2, 3, 4, 5],
    "시각(KST)": [3, 6, 9, 12, 15, 18, 21],
    "요일(월0)": [1, 2, 3, 4, 5, 6],
    "비트 24시간 등락%": [-5, -2, -0.5, 0.5, 2, 5],
    "비트 200봉선 위(1)": [0.5],
    "30일 등락%": [-40, -20, -5, 5, 20, 50, 100],
    "30일 고점 대비%": [-60, -40, -25, -10, -3],
    "30일 저점 대비%": [3, 10, 25, 50, 100],
    "3일 변동폭%": [5, 10, 20, 35, 60],
    "3일 거래대금/30일 평균": [0.5, 0.8, 1.2, 2, 4],
    "최근 24봉 중 양봉 수": [8, 10, 12, 14, 16],
    "30일 안 +30% 급등 있었나(1)": [0.5],
    "상장 후 일수": [30, 90, 180, 365, 730],
    "가격(원)": [10, 100, 1000, 10000, 100000],
    "24시간 거래대금(억)": [20, 50, 100, 300, 1000],
    "3일 신고가 돌파(1)": [0.5],
    "7일 신고가 돌파(1)": [0.5],
}
ST = {}      # (feat, bucket, era) -> [전체, 크게 오름(+10%↑), 크게 빠짐(-10%↓), 오름(+5%↑), 빠짐(-5%↓)]


def add(f, v, era, fw24, fw6, hit):
    if v is None:
        return
    k = (f, bisect_right(EDGES[f], v), era)
    s = ST.setdefault(k, [0, 0, 0, 0, 0])
    s[0] += 1
    s[1] += fw24 >= 0.10
    s[2] += fw24 <= -0.10
    s[3] += fw24 >= 0.05
    s[4] += fw24 <= -0.05


tot = 0
for m in mine:
    try:
        cs = load(m)
    except Exception:
        continue
    n = len(cs)
    if n < 600:
        continue
    cl = [x["c"] for x in cs]
    hi = [x["h"] for x in cs]
    lo = [x["l"] for x in cs]
    vo = [x["v"] for x in cs]
    e20, e200, e480 = ema(cl, 20), ema(cl, 200), ema(cl, 480)
    rs = rsi(cl)
    rng = [(hi[i] - lo[i]) / cl[i] if cl[i] else 0 for i in range(n)]
    cv = [cl[i] * vo[i] for i in range(n)]
    pv = [0.0]
    pr = [0.0]
    for i in range(n):
        pv.append(pv[-1] + cv[i])
        pr.append(pr[-1] + rng[i])
    streak = [0] * n
    for i in range(1, n):
        streak[i] = streak[i - 1] + 1 if cl[i] > cs[i]["o"] else 0
    hi30 = None
    for i in range(800, n - 25, 3):
        if cs[i].get("gap"):
            continue
        v24 = pv[i + 1] - pv[i - 23]
        if v24 < 1e9:
            continue
        c = cl[i]
        if not c:
            continue
        fw24 = cl[i + 24] / c - 1
        fw6 = cl[i + 6] / c - 1
        hit = None
        for j in range(i + 1, i + 25):
            if lo[j] <= c * 0.97:
                hit = False
                break
            if hi[j] >= c * 1.05:
                hit = True
                break
        era = "앞" if cs[i]["t"][:4] <= "2022" else "뒤"
        v168 = pv[i + 1] - pv[i - 167]
        r24 = (pr[i + 1] - pr[i - 23]) / 24
        r168 = (pr[i + 1] - pr[i - 167]) / 168
        k = bisect_right(bts, cs[i]["t"][:13]) - 1
        f = {
            "1시간 등락%": (c / cl[i - 1] - 1) * 100,
            "4시간 등락%": (c / cl[i - 4] - 1) * 100,
            "24시간 등락%": (c / cl[i - 24] - 1) * 100,
            "7일 등락%": (c / cl[i - 168] - 1) * 100,
            "이번 봉 거래량/24시간 평균": vo[i] / (sum(vo[i - 24:i]) / 24) if sum(vo[i - 24:i]) else None,
            "24시간 거래대금/7일 평균": v24 / (v168 / 7) if v168 else None,
            "RSI(14)": rs[i],
            "20봉선 거리%": (c / e20[i] - 1) * 100,
            "200봉선 거리%": (c / e200[i] - 1) * 100,
            "일봉 20일선 거리%": (c / e480[i] - 1) * 100,
            "7일 고점 대비%": (c / max(hi[i - 167:i + 1]) - 1) * 100,
            "변동성 24h/7일": r24 / r168 if r168 else None,
            "연속 양봉 수": streak[i],
            "시각(KST)": cs[i]["ts"].hour,
            "요일(월0)": cs[i]["ts"].weekday(),
            "비트 24시간 등락%": (bcl[k] / bcl[k - 24] - 1) * 100 if k >= 24 else None,
            "비트 200봉선 위(1)": (1 if bcl[k] > be200[k] else 0) if k >= 200 else None,
            "3일 신고가 돌파(1)": 1 if c > max(hi[i - 72:i]) else 0,
            "7일 신고가 돌파(1)": 1 if c > max(hi[i - 168:i]) else 0,
            "30일 등락%": (c / cl[i - 720] - 1) * 100,
            "30일 고점 대비%": (c / max(hi[i - 719:i + 1]) - 1) * 100,
            "30일 저점 대비%": (c / min(lo[i - 719:i + 1]) - 1) * 100,
            "3일 변동폭%": (max(hi[i - 71:i + 1]) / min(lo[i - 71:i + 1]) - 1) * 100,
            "3일 거래대금/30일 평균": ((pv[i + 1] - pv[i - 71]) / 3) / ((pv[i + 1] - pv[i - 719]) / 30) if pv[i + 1] - pv[i - 719] else None,
            "최근 24봉 중 양봉 수": sum(1 for j in range(i - 23, i + 1) if cl[j] > cs[j]["o"]),
            "30일 안 +30% 급등 있었나(1)": 1 if any(cl[j] / cl[j - 24] >= 1.3 for j in range(i - 696, i + 1, 6)) else 0,
            "상장 후 일수": (cs[i]["ts"] - cs[0]["ts"]).days,
            "가격(원)": c,
            "24시간 거래대금(억)": v24 / 1e8,
        }
        for name, v in f.items():
            add(name, v, era, fw24, fw6, hit)
        add("RSI(14)", None, era, 0, 0, None)
        tot += 1
out = {"|".join(map(str, k)): v for k, v in ST.items()}
print("WHYJSON " + json.dumps({"part": PART, "coins": len(mine), "samples": tot, "st": out}, ensure_ascii=False))
print("===== 결과 =====")
print(f"조각 {PART}/{PARTS} · 코인 {len(mine)}개 · 표본 {tot:,}개")
