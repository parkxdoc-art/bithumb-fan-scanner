"""1/1 엉아: 분석에서 나온 새 단타 신호 후보 분석 — 활발 + 단순 5/20 골든크로스 + 20선 오름 + MACD 0선 위 + 8~11시 빼기 (모든 코인 전부 · 목표 3가지) — 모든 코인 1시간봉 전부 (뽑기 없음): 이평 10가지(단순·지수) · 볼밴 · RSI · MACD · 캔들 · 거래량 / 24시간 안 +3% 닿았나 · 닿기 전 얼마나 빠졌나 — 매매 후보를 뽑아 JSON으로 (모아서 '한 번에 최대 N개'로 굴림)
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


def rsi_(c, n_=14):
    out = [None] * len(c); ag = al = 0.0
    for i in range(1, len(c)):
        d = c[i] - c[i - 1]; g, l_ = max(d, 0), max(-d, 0)
        if i <= n_:
            ag += g / n_; al += l_ / n_
        else:
            ag = (ag * (n_ - 1) + g) / n_; al = (al * (n_ - 1) + l_) / n_
        if i >= n_:
            out[i] = 100 - 100 / (1 + ag / al) if al else 100
    return out


def bk(x, edges):
    return bisect_right(edges, x)




TG = {"+2/-1.5": (0.02, 0.015), "+3/-2": (0.03, 0.02), "+5/-3": (0.05, 0.03)}
AG = {}


def add(key, res):
    a = AG.get(key)
    if a is None:
        a = AG[key] = [0, 0, 0]
    a[0] += 1
    a[1] += res == 1
    a[2] += res == -1


for m in mine:
    try:
        cs = load1h(m)
    except Exception:
        continue
    N = len(cs)
    if N < 300:
        continue
    o = [x["o"] for x in cs]; h = [x["h"] for x in cs]; lo = [x["l"] for x in cs]; c = [x["c"] for x in cs]; v = [x["v"] for x in cs]
    s5, s20 = sma(c, 5), sma(c, 20)
    e12, e26 = ema(c, 12), ema(c, 26)
    mac = [a - b for a, b in zip(e12, e26)]
    pv = [0.0]
    for i in range(N):
        pv.append(pv[-1] + c[i] * v[i])
    for i in range(250, N - 25):
        if cs[i].get("gap") or not c[i] or not o[i + 1] or pv[i + 1] - pv[i - 23] < 1e8:
            continue
        if not (s5[i - 1] <= s20[i - 1] and s5[i] > s20[i]):
            continue
        h24 = max(h[i - 23:i + 1]); l24 = min(lo[i - 23:i + 1])
        act = (h24 / l24 - 1) * 100 >= 8
        up20 = s20[i] > s20[i - 3]
        m0 = mac[i] > 0
        hr = (cs[i]["ts"].hour + 1) % 24
        morning = 8 <= hr <= 11
        era = "앞" if cs[i]["t"] < "2023" else "뒤"
        e = o[i + 1]
        R = {}
        for tn, (up, dn) in TG.items():
            res = 0
            for q in range(i + 1, i + 25):
                if lo[q] <= e * (1 - dn):
                    res = -1; break
                if h[q] >= e * (1 + up):
                    res = 1; break
            R[tn] = res
        keys = ["5/20 골든크로스 전부"]
        if up20:
            keys.append("+ 20선 오름")
        if up20 and m0:
            keys.append("+ 20선 오름 + MACD 0위")
        if up20 and m0 and act:
            keys.append("+ 20선 오름 + MACD 0위 + 활발")
        if up20 and m0 and act and not morning:
            keys.append("⭐ + 20선 오름 + MACD 0위 + 활발 + 8~11시 빼기")
        if up20 and m0 and act and not morning and 2 <= hr <= 6:
            keys.append("⭐ 위 조건 + 새벽 2~6시만")
        if not up20 and not m0:
            keys.append("(비교) 20선 내림 + MACD 0아래")
        for k in keys:
            for tn, res in R.items():
                add(f"{k}|{tn}|{era}", res)
import base64, zlib
_z = base64.b64encode(zlib.compress(json.dumps(AG, ensure_ascii=False).encode(), 9)).decode()
for _i in range(0, len(_z), 30000):
    print(f"Z8 {PART} {_i // 30000} {_z[_i:_i + 30000]}")
print("===== 결과 =====\n조각", PART, flush=True)
