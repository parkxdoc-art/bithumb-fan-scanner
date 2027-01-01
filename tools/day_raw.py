"""1/1 엉아: 분석에서 나온 단타 원자료 분석 — 우리 규칙 없이 모든 코인 1시간봉 전부: 8시간 안에 +3% 먼저(성공) / -2% 먼저(실패) · 그 전 상태 — 매매 후보를 뽑아 JSON으로 (모아서 '한 번에 최대 N개'로 굴림)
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


UP, DN, HZ = 0.03, 0.02, 8
btc = load1h("KRW-BTC")
bix = {x["t"][:13]: k for k, x in enumerate(btc)}
bc = [x["c"] for x in btc]; be20 = ema(bc, 20)
ROWS = []
EDG = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'day_edges.json')))
AGG = {}


def addc(key, res):
    a = AGG.setdefault(key, [0, 0, 0])
    a[0] += 1
    a[1] += res == 1
    a[2] += res == -1

import random
random.seed(PART)
for m in mine:
    if m == "KRW-BTC":
        continue
    try:
        cs = load1h(m)
    except Exception:
        continue
    N = len(cs)
    if N < 800:
        continue
    o = [x["o"] for x in cs]; h = [x["h"] for x in cs]; lo = [x["l"] for x in cs]; c = [x["c"] for x in cs]; v = [x["v"] for x in cs]
    e20, e80, e200 = ema(c, 20), ema(c, 80), ema(c, 200)
    rs = rsi_(c)
    pv = [0.0]
    for i in range(N):
        pv.append(pv[-1] + c[i] * v[i])
    vs = [0.0]
    for i in range(N):
        vs.append(vs[-1] + v[i])
    # 일봉 종가 (09시 기준) → 전날까지 확정된 일봉 20일선
    dcl, dkey = [], []
    for i in range(N):
        d = (cs[i]["ts"] - timedelta(hours=9)).date()
        if not dkey or dkey[-1] != d:
            dkey.append(d); dcl.append(c[i])
        else:
            dcl[-1] = c[i]
    de20 = ema(dcl, 20); dpos = {d: k for k, d in enumerate(dkey)}
    for i in range(720, N - HZ - 1):
        if cs[i].get("gap") or not c[i] or not lo[i]:
            continue
        v24 = pv[i + 1] - pv[i - 23]
        if v24 < 1e8:
            continue
        e = o[i + 1]; res = 0
        for q in range(i + 1, i + 1 + HZ):
            if lo[q] <= e * (1 - DN):
                res = -1; break
            if h[q] >= e * (1 + UP):
                res = 1; break
        r4 = c[min(i + 4, N - 1)] / e - 1
        dk = dpos[(cs[i]["ts"] - timedelta(hours=9)).date()] - 1
        kb = bix.get(cs[i]["t"][:13])
        rg = h[i] - lo[i] or 1e-12
        va20 = (vs[i] - vs[i - 20]) / 20 or 1e-12
        f = dict(
            t=cs[i]["t"][:13], res=res, val=round(v24 / 1e8, 1), r4=round(r4 * 100, 2),
            r1=round((c[i] / c[i - 1] - 1) * 100, 2), r4b=round((c[i] / c[i - 4] - 1) * 100, 2), r12=round((c[i] / c[i - 12] - 1) * 100, 2),
            r24=round((c[i] / c[i - 24] - 1) * 100, 2), r72=round((c[i] / c[i - 72] - 1) * 100, 2),
            body=round((c[i] - o[i]) / o[i] * 100, 2), up=round((h[i] - max(o[i], c[i])) / rg * 100), dnw=round((min(o[i], c[i]) - lo[i]) / rg * 100),
            rng=round(rg / o[i] * 100, 2), vr=round(v[i] / va20, 2), vr24=round(v24 / ((pv[i + 1] - pv[i - 167]) / 7 or 1e-12), 2),
            g=sum(1 for k in range(i - 4, i + 1) if c[k] > o[k]),
            rsi=round(rs[i] or 50), d20=round((c[i] / e20[i] - 1) * 100, 2), d80=round((c[i] / e80[i] - 1) * 100, 2), d200=round((c[i] / e200[i] - 1) * 100, 2),
            dd=round((dcl[dk] / de20[dk] - 1) * 100, 1) if dk >= 20 else None,
            hi24=round((c[i] / max(h[i - 23:i + 1]) - 1) * 100, 2), lo24=round((c[i] / min(lo[i - 23:i + 1]) - 1) * 100, 2),
            rg24=round((max(h[i - 23:i + 1]) / min(lo[i - 23:i + 1]) - 1) * 100, 1),
            hr=(cs[i]["ts"].hour + 1) % 24, wd=cs[i]["ts"].weekday(),
            b1=round((bc[kb] / bc[kb - 1] - 1) * 100, 2) if kb and kb > 24 else None,
            b24=round((bc[kb] / bc[kb - 24] - 1) * 100, 2) if kb and kb > 24 else None,
            bg=round((bc[kb] / be20[kb] - 1) * 100, 2) if kb and kb > 24 else None)
        era = "앞" if f["t"] < "2023" else "뒤"
        for k, ed in EDG.items():
            x = f.get(k)
            if x is None:
                continue
            addc(f"{k}|{bisect_right(ed, x)}|{era}", res)
        for k in ("hr", "wd", "g"):
            addc(f"{k}|{f[k]}|{era}", res)
        addc(f"전체||{era}", res)
        A = f["rg24"] >= 8
        T = 0.15 <= f["d80"] < 4.5 and 0 <= f["d20"] < 3.3 and 50 <= f["rsi"] < 65 and f["r4b"] < 3
        D = f["d80"] < -5.9
        night = 2 <= f["hr"] <= 6
        vb = "1~10억" if f["val"] < 10 else "10~100억" if f["val"] < 100 else "100억↑"
        C = {"건강한 상승 + 활발": T and A, "건강한 상승 + 활발 + 새벽 2~6시": T and A and night, "크게 빠진 뒤": D,
             "조용한 코인": f["rg24"] < 3.8, "어중간한 눌림": -3.35 <= f["d80"] < -1.85, "추격": f["r4b"] >= 3 or f["d20"] >= 3.3,
             "건강한 상승": T, "크게 빠진 뒤 + 새벽 2~6시": D and night}
        for cn, ok in C.items():
            if ok:
                addc(f"칸|{cn}|{era}", res)
                addc(f"칸|{cn} · {vb}|{era}", res)
        addc(f"돈|{vb}|{era}", res)
import base64, zlib
K = list(ROWS[0]) if ROWS else []
_z = base64.b64encode(zlib.compress(json.dumps(AGG, ensure_ascii=False).encode(), 9)).decode()
for _i in range(0, len(_z), 30000):
    print(f"Z8 {PART} {_i // 30000} {_z[_i:_i + 30000]}")
print("===== 결과 =====\n조각", PART, "전체 시점", sum(v[0] for k, v in AGG.items() if k.startswith("전체")), flush=True)
