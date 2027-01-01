"""1/1 엉아: 분석에서 나온 급등 뒤 크게 빠졌다가 바닥에서 반등 시작할 때 사기 (일봉 8년) — 매매 후보를 뽑아 JSON으로 (모아서 '한 번에 최대 N개'로 굴림)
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




COST = 0.0009
DDS = {"-50~-85%": (-0.85, -0.50), "-40~-70%": (-0.70, -0.40), "-60~-90%": (-0.90, -0.60)}
TRIG = {"바닥+15% · 10일선 위": (0.15, 10), "바닥+30%": (0.30, None), "바닥+15% · 20일선 위": (0.15, 20)}
EXITS = {"+50% 익절 · -15% 손절 · 30일": (0.50, 0.15, 30, None), "10일선 깨지면 · -15% · 60일": (None, 0.15, 60, 10),
         "+30% 익절 · -10% 손절 · 20일": (0.30, 0.10, 20, None), "+100% 익절 · 바닥 깨지면 · 60일": (1.0, "bot", 60, None)}
TR = []
for m in mine:
    try:
        D = daily(m)
    except Exception:
        continue
    n = len(D)
    if n < 60:
        continue
    o = [x["o"] for x in D]; h = [x["h"] for x in D]; lo = [x["l"] for x in D]; c = [x["c"] for x in D]; val = [x["val"] for x in D]
    ma = {10: sma(c, 10), 20: sma(c, 20)}
    P = [t for t in range(1, n) if c[t - 1] and c[t] / c[t - 1] - 1 >= 0.30 and val[t] >= 1e9]
    for ii, t in enumerate(P):
        pk = max(range(t, min(t + 8, n)), key=lambda j: h[j])
        nxt = next((u for u in P[ii + 1:] if u > pk), n)
        for dn, (dlo, dhi) in DDS.items():
            for tn, (up, mn) in TRIG.items():
                bot = None
                for j in range(pk + 1, min(nxt, pk + 181, n - 1)):
                    if bot is None or lo[j] < lo[bot]:
                        bot = j
                    dd = lo[bot] / h[pk] - 1
                    if not (dlo <= dd <= dhi) or j == bot:
                        continue
                    if c[j] >= lo[bot] * (1 + up) and (mn is None or (ma[mn][j] and c[j] > ma[mn][j])) and sum(val[j - 4:j + 1]) / 5 >= 3e8:
                        k = j + 1; e = o[k]
                        for en, (tp, sl, mx, tr_) in EXITS.items():
                            st = lo[bot] if sl == "bot" else e * (1 - sl)
                            g, q = None, None
                            for q in range(k, min(k + mx, n - 1) + 1):
                                if lo[q] <= st:
                                    g = min(o[q], st) / e - 1; break
                                if tp and h[q] >= e * (1 + tp):
                                    g = tp; break
                                if tr_ and q > k and ma[tr_][q] and c[q] < ma[tr_][q]:
                                    g = c[q] / e - 1; break
                            if g is None:
                                g = c[q] / e - 1
                            TR.append(dict(v=f"{dn} | {tn} | {en}", m=m[4:], a=str(D[k]["d"]), b=str(D[q]["d"]), p=round(g - 2 * COST, 4),
                                           sc=round(-(lo[bot] / h[pk] - 1), 3), pg=round(h[pk] / c[t - 1] - 1, 2)))
                        break
import base64, zlib
_z = base64.b64encode(zlib.compress(json.dumps(TR, ensure_ascii=False).encode(), 9)).decode()
for _i in range(0, len(_z), 30000):
    print(f"Z8 {PART} {_i // 30000} {_z[_i:_i + 30000]}")
print("===== 결과 =====\n조각", PART, "후보", len(TR), flush=True)
