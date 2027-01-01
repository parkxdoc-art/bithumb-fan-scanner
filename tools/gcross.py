"""1/1 엉아: 분석에서 나온 이평 골든크로스 효과 (밴드 폭 같은 코인끼리 비교) — 모든 코인 1시간봉 전부 (뽑기 없음): 이평 10가지(단순·지수) · 볼밴 · RSI · MACD · 캔들 · 거래량 / 24시간 안 +3% 닿았나 · 닿기 전 얼마나 빠졌나 — 매매 후보를 뽑아 JSON으로 (모아서 '한 번에 최대 N개'로 굴림)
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



PAIRS = [(5, 10), (5, 20), (10, 20), (10, 30), (10, 60), (20, 50), (20, 60), (20, 120), (50, 100), (50, 200), (60, 120), (100, 200), (120, 240)]
NEED = sorted({x for p in PAIRS for x in p})
BW = [2, 3, 4, 6, 8, 12, 18]
AG = {}


def add(key, o5):
    a = AG.get(key)
    if a is None:
        a = AG[key] = [0, 0, 0, 0, 0.0]
    for q in range(5):
        a[q] += o5[q]


for m in mine:
    try:
        cs = load1h(m)
    except Exception:
        continue
    N = len(cs)
    if N < 300:
        continue
    o = [x["o"] for x in cs]; h = [x["h"] for x in cs]; lo = [x["l"] for x in cs]; c = [x["c"] for x in cs]; v = [x["v"] for x in cs]
    EM = {n: ema(c, n) for n in NEED}; SM = {n: sma(c, n) for n in NEED}
    rs = rsi_(c)
    e12, e26 = ema(c, 12), ema(c, 26)
    mac = [a - b for a, b in zip(e12, e26)]
    sg = ema(mac, 9)
    hist = [a - b for a, b in zip(mac, sg)]
    pv = [0.0]; cs2 = [0.0]; cq = [0.0]
    for i in range(N):
        pv.append(pv[-1] + c[i] * v[i]); cs2.append(cs2[-1] + c[i]); cq.append(cq[-1] + c[i] * c[i])
    for i in range(250, N - 25):
        if cs[i].get("gap") or not c[i] or not o[i + 1] or pv[i + 1] - pv[i - 23] < 1e8:
            continue
        e = o[i + 1]
        u3, d2, d3 = e * 1.03, e * 0.98, e * 0.97
        hit = clean = upf = 0; mn = e; seen2 = seen3 = False
        for q in range(i + 1, i + 25):
            if h[q] >= u3:
                hit = 1
                clean = 0 if seen2 else 1
                upf = 0 if seen3 else 1
                break
            mn = min(mn, lo[q])
            if lo[q] <= d2:
                seen2 = True
            if lo[q] <= d3:
                seen3 = True
        mae = (mn / e - 1) * 100 if hit else 0.0
        o5 = (1, hit, clean, upf, mae)
        era = "앞" if cs[i]["t"] < "2023" else "뒤"
        sm = (cs2[i + 1] - cs2[i - 19]) / 20
        sd = max((cq[i + 1] - cq[i - 19]) / 20 - sm * sm, 0) ** 0.5
        if not sd:
            continue
        bw = bisect_right(BW, 4 * sd / sm * 100)
        pb = (c[i] - (sm - 2 * sd)) / (4 * sd)
        add(f"BASE|{bw}|{era}", o5)
        rb = bisect_right([30, 50, 60, 70, 80], rs[i] or 50)
        mst = ("0위" if mac[i] > 0 else "0아래") + ("·히스토+" if hist[i] > 0 else "·히스토-")
        pbb = bisect_right([0.5, 0.8, 1.0, 1.2], pb)
        for kind, M in (("E", EM), ("S", SM)):
            for a_, b_ in PAIRS:
                f, s_ = M[a_], M[b_]
                if not (f[i] and s_[i] and f[i - 1] and s_[i - 1]):
                    continue
                if f[i - 1] <= s_[i - 1] and f[i] > s_[i]:
                    tag = f"{kind}{a_}/{b_}"
                    add(f"GC|{tag}|{bw}|{era}", o5)
                    add(f"GCr|{tag}|{rb}|{bw}|{era}", o5)
                    add(f"GCm|{tag}|{mst}|{bw}|{era}", o5)
                    add(f"GCb|{tag}|{pbb}|{bw}|{era}", o5)
                    add(f"GCt|{tag}|{'장기선 오름' if s_[i] > s_[i - 3] else '장기선 내림'}|{bw}|{era}", o5)
                elif f[i - 1] >= s_[i - 1] and f[i] < s_[i]:
                    add(f"DC|{kind}{a_}/{b_}|{bw}|{era}", o5)
import base64, zlib
_z = base64.b64encode(zlib.compress(json.dumps({k: [a[0], a[1], a[2], a[3], round(a[4], 1)] for k, a in AG.items()}, ensure_ascii=False).encode(), 9)).decode()
for _i in range(0, len(_z), 30000):
    print(f"Z8 {PART} {_i // 30000} {_z[_i:_i + 30000]}")
print("===== 결과 =====\n조각", PART, "키", len(AG), flush=True)
