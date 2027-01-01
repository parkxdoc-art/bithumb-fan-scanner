"""1/1 엉아: 분석에서 나온 급등 → 하락 → 재급등 주기 (일봉 · 하루 +30% 이상 = 급등) — 매매 후보를 뽑아 JSON으로 (모아서 '한 번에 최대 N개'로 굴림)
S1 패닉 반등(1시간) · S2 건강한 상승(1시간) · S3 거래량 시동(일봉) · S4 스퀴즈 돌파/정배열(일봉) · S6 돈치안 55일(일봉) · S7 알트 약세 반등(일봉·시장 조건은 모아서) · S8 박스/컵/삼각형 돌파(일봉)
비용 편도 0.09% · 신호 다음 봉 시가에 삼 · 코인마다 전략별로 한 번에 하나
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




TH = 0.30
RW = []
for m in mine:
    try:
        D = daily(m)
    except Exception:
        continue
    n = len(D)
    if n < 30:
        continue
    o = [x["o"] for x in D]; h = [x["h"] for x in D]; lo = [x["l"] for x in D]; c = [x["c"] for x in D]; val = [x["val"] for x in D]
    P = [t for t in range(1, n) if c[t - 1] and c[t] / c[t - 1] - 1 >= TH and val[t] >= 1e9]
    for ii, t in enumerate(P):
        pk = max(range(t, min(t + 8, n)), key=lambda j: h[j])
        nxt = next((u for u in P[ii + 1:] if u > pk), None)
        end = nxt if nxt is not None and nxt - t <= 365 else None
        lim = end if end is not None else min(n, t + 366)
        if lim <= pk + 1:
            bot, bd = pk, 0
        else:
            bot = min(range(pk + 1, lim), key=lambda j: lo[j])
        row = dict(m=m[4:], d=str(D[t]["d"]), g=round((c[t] / c[t - 1] - 1) * 100, 1), pk=round((h[pk] / c[t - 1] - 1) * 100, 1),
                   pkd=pk - t, dd=round((lo[bot] / h[pk] - 1) * 100, 1), bdd=bot - t,
                   ok=1 if n - t > 365 or end is not None else 0)
        if end is not None:
            pk2 = max(range(end, min(end + 8, n)), key=lambda j: h[j])
            row.update(nd=end - t, ng=round((c[end] / c[end - 1] - 1) * 100, 1),
                       npk=round((h[pk2] / c[end - 1] - 1) * 100, 1), fromb=round((c[end] / lo[bot] - 1) * 100, 1), b2n=end - bot)
        RW.append(row)
import base64, zlib
_z = base64.b64encode(zlib.compress(json.dumps(RW, ensure_ascii=False).encode(), 9)).decode()
for _i in range(0, len(_z), 30000):
    print(f"Z8 {PART} {_i // 30000} {_z[_i:_i + 30000]}")
print("===== 결과 =====\n조각", PART, "급등", len(RW), flush=True)
