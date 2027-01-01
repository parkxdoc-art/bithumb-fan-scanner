"""1/1 엉아: 분석에서 나온 +3% 오른 상황 전부 모으기 — 모든 코인 1시간 시점 · 다음 봉 시가에서 24시간 안에 +3% 닿았나 (뽑기 없이 전부) — 매매 후보를 뽑아 JSON으로 (모아서 '한 번에 최대 N개'로 굴림)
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




def load1h(m):
    got, _ = dt._cload(m, 60)
    rows = [dt._conv(x) for _, x in sorted(got.items())]
    return dt.continuous(rows, 60) if rows else []


AG = {}
for m in mine:
    try:
        cs = load1h(m)
    except Exception:
        continue
    N = len(cs)
    if N < 60:
        continue
    o = [x["o"] for x in cs]; h = [x["h"] for x in cs]; c = [x["c"] for x in cs]; v = [x["v"] for x in cs]
    pv = [0.0]
    for i in range(N):
        pv.append(pv[-1] + c[i] * v[i])
    # 앞으로 24봉 최고가 (i+1 ~ i+24): 뒤에서부터 덱으로
    from collections import deque
    fh = [None] * N; dq = deque()
    for j in range(N - 1, -1, -1):
        # fh[j] = max h[j+1..j+24]
        while dq and dq[0] > j + 24:
            dq.popleft()
        fh[j] = h[dq[0]] if dq else None
        while dq and h[dq[-1]] <= h[j]:
            dq.pop()
        dq.append(j)
    for i in range(23, N - 25):
        if cs[i].get("gap") or pv[i + 1] - pv[i - 23] < 1e8 or not o[i + 1] or fh[i] is None:
            continue
        mx = fh[i] / o[i + 1] - 1
        key = f"{m[4:]}|{cs[i]['t'][:7]}"
        a = AG.setdefault(key, [0, 0, 0.0, 0.0])
        a[0] += 1
        if mx >= 0.03:
            a[1] += 1
            a[2] += mx
        a[3] = max(a[3], mx)
import base64, zlib
_z = base64.b64encode(zlib.compress(json.dumps({k: [v[0], v[1], round(v[2], 3), round(v[3], 3)] for k, v in AG.items()}).encode(), 9)).decode()
for _i in range(0, len(_z), 30000):
    print(f"Z8 {PART} {_i // 30000} {_z[_i:_i + 30000]}")
print("===== 결과 =====\n조각", PART, "시점", sum(v[0] for v in AG.values()), "+3%", sum(v[1] for v in AG.values()), flush=True)
