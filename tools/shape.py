"""1/1 엉아: 급등 직전 차트 모양 연구 (빗썸 전체 · 1시간봉→일봉 · 최대 8년)
BT_BODY {"phase": 1|2, "part": k, "parts": N, "cent": [...], "mu": [...], "sd": [...]}
phase 1: 14일 안에 2배 간 '급등 시작일'을 전부 찾고 직전 60일 모양(12개 숫자)을 찍음 → 모아서 묶음(군집)
phase 2: 묶음 중심값을 받아서, 전체 코인의 모든 날에서 '그 모양과 가까운 날'을 찾고 그 뒤 14일을 셈 (안 터진 것까지)"""
import json
import math
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import scanner  # noqa: E402

b = json.loads(os.environ.get("BT_BODY") or "{}")
PH, PART, PARTS = int(b.get("phase", 1)), int(b.get("part", 0)), int(b.get("parts", 1))
pre = f"{scanner.EXCHANGE}_"
mkts = [f[len(pre):-8] for f in sorted(os.listdir(dt._CDIR)) if f.startswith(pre) and f.endswith("_60.json")]
mine = [m for i, m in enumerate(mkts) if i % PARTS == PART]
NAMES = ["60일 등락(log)", "20일 등락(log)", "5일 등락(log)", "60일 고점 대비", "60일 저점 대비(log)", "변동성 줄어듦(10일/50일)",
         "거래량 늘어남(5일/55일, log)", "오늘 거래량/20일(log)", "60일 저점 뒤 지난 날(비율)", "20일선 거리", "20일선 기울기(10일)", "오늘 등락"]


def daily(m):
    got, _ = dt._cload(m, 60)
    rows = [dt._conv(x) for _, x in sorted(got.items())]
    if not rows:
        return []
    out, cur = [], None
    for r in rows:
        d = (r["ts"] - timedelta(hours=9)).date()      # 빗썸 일봉처럼 09:00 기준
        if cur is None or cur["d"] != d:
            if cur:
                out.append(cur)
            cur = dict(d=d, o=r["o"], h=r["h"], l=r["l"], c=r["c"], v=r["v"] * r["c"])
        else:
            cur["h"] = max(cur["h"], r["h"])
            cur["l"] = min(cur["l"], r["l"])
            cur["c"] = r["c"]
            cur["v"] += r["v"] * r["c"]
    if cur:
        out.append(cur)
    return out[:-1]


def sd(xs):
    if len(xs) < 2:
        return 0
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def feat(D, t):
    c = [x["c"] for x in D[t - 60:t + 1]]
    h = [x["h"] for x in D[t - 59:t + 1]]
    lo = [x["l"] for x in D[t - 59:t + 1]]
    v = [x["v"] for x in D[t - 60:t + 1]]
    if min(c) <= 0 or min(v[:-1]) < 0:
        return None
    rets = [c[i] / c[i - 1] - 1 for i in range(1, len(c))]
    ma = lambda k, e=0: sum(c[len(c) - k - e:len(c) - e]) / k
    va55 = sum(v[-60:-5]) / 55 or 1e-9
    va20 = sum(v[-21:-1]) / 20 or 1e-9
    il = min(range(60), key=lambda i: lo[i])
    s50 = sd(rets[-60:-10]) or 1e-9
    return [math.log(c[-1] / c[0]), math.log(c[-1] / c[-21]), math.log(c[-1] / c[-6]), c[-1] / max(h) - 1, math.log(c[-1] / min(lo)),
            min(3, sd(rets[-10:]) / s50), math.log(max(1e-3, (sum(v[-5:]) / 5) / va55)), math.log(max(1e-3, v[-1] / va20)),
            (59 - il) / 59, c[-1] / ma(20) - 1, ma(20) / ma(20, 10) - 1, rets[-1]]


def ok_liq(D, t):
    return sum(x["v"] for x in D[t - 19:t + 1]) / 20 >= 1e8        # 20일 평균 하루 거래대금 1억↑ (살 수는 있는 코인)


if PH == 1:
    ev, nday, nup = [], 0, 0
    for m in mine:
        D = daily(m)
        last = -999
        for t in range(61, len(D) - 14):
            if not ok_liq(D, t):
                continue
            nday += 1
            mx = max(x["c"] for x in D[t + 1:t + 15]) / D[t]["c"]
            if mx >= 2:
                nup += 1
                if t - last > 30:
                    f = feat(D, t)
                    if f:
                        ev.append(dict(m=m, d=str(D[t]["d"]), f=[round(x, 4) for x in f], mx=round(mx, 2),
                                       after=round(D[min(t + 30, len(D) - 1)]["c"] / D[t]["c"] - 1, 3)))
                last = t
    print("SHAPE1 " + json.dumps(dict(part=PART, ev=ev, nday=nday, nup=nup)))
    print("===== 결과 =====\n조각", PART, "급등 시작", len(ev), "전체 날", nday)
else:
    cf = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "shape_cent.json")))   # 1단계에서 묶은 중심값
    cent, mu, sg, rad = cf["cent"], cf["mu"], cf["sd"], cf["rad"]
    K = len(cent)
    st = {}   # (k, era) -> [n, up2, up50, dn20, sumret14, sum_maxret]
    base = {}
    for m in mine:
        D = daily(m)
        for t in range(61, len(D) - 14):
            if not ok_liq(D, t):
                continue
            f = feat(D, t)
            if not f:
                continue
            z = [max(-3, min(3, (f[i] - mu[i]) / sg[i])) for i in range(len(f))]
            era = "앞" if str(D[t]["d"])[:4] <= "2022" else "뒤"
            c0 = D[t]["c"]
            mx = max(x["c"] for x in D[t + 1:t + 15]) / c0 - 1
            mn = min(x["l"] for x in D[t + 1:t + 15]) / c0 - 1
            r14 = D[t + 14]["c"] / c0 - 1
            row = [1, mx >= 1, mx >= 0.5, mn <= -0.2, r14, mx]
            a = base.setdefault(era, [0] * 6)
            for i in range(6):
                a[i] += row[i]
            for k in range(K):
                dist = math.sqrt(sum((z[i] - cent[k][i]) ** 2 for i in range(len(z))))
                if dist <= rad[k]:
                    s = st.setdefault(f"{k}|{era}", [0] * 6)
                    for i in range(6):
                        s[i] += row[i]
    print("SHAPE2 " + json.dumps(dict(part=PART, st=st, base=base)))
    print("===== 결과 =====\n조각", PART)
