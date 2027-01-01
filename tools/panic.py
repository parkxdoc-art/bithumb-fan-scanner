"""1/1 엉아: 분석에서 나온 패닉 반등 고치기 — 익절·손절 7가지 × 들어가는 법 2가지 — 매매 후보를 뽑아 JSON으로 (모아서 '한 번에 최대 N개'로 굴림)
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



V = {"24시간 그냥": (None, None, 24, None), "+3/-3": (0.03, 0.03, 24, None), "+5/-3": (0.05, 0.03, 24, None),
     "+5/-3 본전지키기": (0.05, 0.03, 24, (0.02, 0.003)), "+3/-5 48시간": (0.03, 0.05, 48, None),
     "+8/-4 48시간": (0.08, 0.04, 48, None), "+4/-3 지키기 48시간": (0.04, 0.03, 48, (0.02, 0.005))}


def ex(cs, k, e, tp, sl, mx, lk):
    st = e * (1 - sl) if sl else None
    N = len(cs)
    for q in range(k, min(k + mx, N - 1) + 1):
        c = cs[q]
        if st and c["l"] <= st:
            return q, min(c["o"], st) / e - 1
        if tp and c["h"] >= e * (1 + tp):
            return q, tp
        if lk and c["h"] >= e * (1 + lk[0]):
            st = max(st or 0, e * (1 + lk[1]))
    q = min(k + mx, N - 1)
    return q, cs[q]["c"] / e - 1


TR = []
btc1 = load1h("KRW-BTC")
bts = [x["t"][:13] for x in btc1]; bcl = [x["c"] for x in btc1]
for m in mine:
    if m == "KRW-BTC":
        continue
    try:
        cs = load1h(m)
    except Exception:
        continue
    N = len(cs)
    if N < 900:
        continue
    cl = [x["c"] for x in cs]; vo = [x["v"] for x in cs]
    e20 = ema(cl, 20); rs = rsi_(cl)
    pv = [0.0]
    for i in range(N):
        pv.append(pv[-1] + cl[i] * vo[i])
    busy = {}
    for i in range(760, N - 60):
        if cs[i].get("gap") or not cl[i] or pv[i + 1] - pv[i - 23] < 1e9:
            continue
        kk = bisect_right(bts, cs[i]["t"][:13]) - 1
        b24 = (bcl[kk] / bcl[kk - 24] - 1) * 100 if kk >= 24 else 0
        d20 = (cl[i] / e20[i] - 1) * 100
        if not (b24 <= -5 and rs[i] is not None and rs[i] < 30 and d20 <= -3):
            continue
        # 들어가는 법: 바로 / 양봉(앞 봉 고가 위 마감) 나온 다음 (6시간 안)
        ent = {"바로": i}
        for q in range(i + 1, min(i + 7, N - 50)):
            if cl[q] > cs[q]["o"] and cl[q] > cs[q - 1]["h"]:
                ent["양봉 확인"] = q
                break
        for en, j0 in ent.items():
            if busy.get(en, -1) >= i:
                continue
            k = j0 + 1; e = cs[k]["o"]; R = {}
            for vn, (tp, sl, mx, lk) in V.items():
                q, g = ex(cs, k, e, tp, sl, mx, lk)
                R[vn] = (cs[q]["t"][:16], round(g - 2 * COST, 5))
            TR.append(dict(en=en, m=m, a=cs[k]["t"][:16], sc=round(-d20, 3), R=R))
            busy[en] = k + 24
import base64, zlib
_z = base64.b64encode(zlib.compress(json.dumps(dict(part=PART, tr=TR), ensure_ascii=False).encode(), 9)).decode()
for _i in range(0, len(_z), 30000):
    print(f"Z8 {PART} {_i // 30000} {_z[_i:_i + 30000]}")
print("===== 결과 =====\n조각", PART, "후보", len(TR), flush=True)
