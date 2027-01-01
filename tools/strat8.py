"""1/1 엉아: 분석에서 나온 새 전략 7개를 한 번에 — 매매 후보를 뽑아 JSON으로 (모아서 '한 번에 최대 N개'로 굴림)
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


TR = []          # 매매 후보
DAYS = {}        # 날짜 -> [30일 수익 합, 코인 수, 20일선 위 수]
btc1 = load1h("KRW-BTC")
bts = [x["t"][:13] for x in btc1]; bcl = [x["c"] for x in btc1]


def add(s, m, a, b_, g, sc, extra=None):
    TR.append(dict(s=s, m=m, a=str(a)[:16], b=str(b_)[:16], p=round(g - 2 * COST, 5), sc=round(sc, 4), **(extra or {})))


def dexit(D, c, lo, m20, m10, k, stop, trail, maxd):
    """일봉 나가기: 손절(산 값 -stop) · trail 선(10일선/20일선 종가 이탈) · 최대 maxd일"""
    e = D[k]["o"]
    for j in range(k, min(k + maxd, len(D) - 1) + 1):
        if lo[j] <= e * (1 - stop):
            return j, -stop
        ln = m10[j] if trail == 10 else m20[j]
        if j > k and ln and c[j] < ln:
            return j, c[j] / e - 1
    j = min(k + maxd, len(D) - 1)
    return j, c[j] / e - 1


for m in mine:
    # ── 일봉 전략 ──
    try:
        D = daily(m)
    except Exception:
        continue
    n = len(D)
    if n >= 260:
        o = [x["o"] for x in D]; h = [x["h"] for x in D]; lo = [x["l"] for x in D]; c = [x["c"] for x in D]
        v = [x["v"] for x in D]; val = [x["val"] for x in D]
        m5, m10, m20, m60, m120 = sma(c, 5), sma(c, 10), sma(c, 20), sma(c, 60), sma(c, 120)
        sd20 = [None] * n
        for i in range(19, n):
            w = c[i - 19:i + 1]; mu = sum(w) / 20
            sd20[i] = math.sqrt(sum((x - mu) ** 2 for x in w) / 20)
        bw = [(4 * sd20[i] / m20[i]) if sd20[i] is not None and m20[i] else None for i in range(n)]
        busy = {}
        d0 = D[0]["d"]
        for t in range(130, n - 1):
            a20 = sum(val[t - 19:t + 1]) / 20
            if m != "KRW-BTC":
                dd = DAYS.setdefault(str(D[t]["d"]), [0.0, 0, 0])
                dd[0] += c[t] / c[t - 30] - 1; dd[1] += 1; dd[2] += 1 if c[t] > m20[t] else 0
            if a20 < 1e8 or not c[t] or t + 1 >= n:
                continue
            k = t + 1
            sig = {}
            # S3 거래량 시동
            v5 = sum(val[t - 4:t + 1]) / 5; v55 = sum(val[t - 59:t - 4]) / 55 or 1e-9
            yh = max(h[max(0, t - 364):t + 1])
            if v5 / v55 >= 3 and 1.05 <= c[t] / m20[t] <= 1.30 and 0.5 <= c[t] / yh <= 0.9 and a20 <= 3e10 and 0 <= c[t] / c[t - 20] - 1 <= 0.6:
                sig["S3 거래량 시동"] = (10, 0.15, 30, v5 / v55, dict(new=1 if 60 <= (D[t]["d"] - d0).days <= 180 else 0))
            # S4 스퀴즈 돌파 / 정배열
            rk5 = sum(1 for x in bw[t - 124:t - 4] if x is not None and bw[t - 5] is not None and x < bw[t - 5]) / 120
            up_ = m20[t] + 2 * sd20[t]
            if rk5 < 0.2 and c[t] > up_ and c[t - 1] <= m20[t - 1] + 2 * sd20[t - 1]:
                sig["S4a 스퀴즈 돌파"] = (20, 0.12, 40, -rk5, None)
            if m5[t] > m20[t] > m60[t] > m120[t] and not (m5[t - 1] > m20[t - 1] > m60[t - 1] > m120[t - 1]):
                sig["S4b 정배열 시작"] = (20, 0.12, 40, c[t] / m20[t], None)
            # S6 돈치안 55
            if c[t] > max(h[t - 55:t]) and c[t - 1] <= max(h[t - 56:t - 1]):
                sig["S6 돈치안 55일"] = (20, 0.15, 60, c[t] / m20[t], None)
            # S7 알트 약세 반등 후보 (시장 조건은 나중에): 20일선 위 · 10일 +0~30%
            if c[t] > m20[t] and 0 < c[t] / c[t - 10] - 1 < 0.3:
                sig["S7 알트 약세 반등(후보)"] = ("hold14", 0.15, 14, c[t] / c[t - 10], None)
            # S8 박스 돌파 · 컵앤핸들
            for bl in (20, 40, 60):
                bh, bb = max(h[t - bl:t]), min(lo[t - bl:t])
                if bh / bb <= 1.25 and c[t] > bh >= c[t - 1]:
                    sig["S8a 박스 돌파"] = (20, max(0.05, min(0.15, 1 - bb / c[t])), 40, -bh / bb, None)
                    break
            for lh in range(t - 120, t - 29):
                if lh < 3 or h[lh] != max(h[lh - 3:lh + 4]):
                    continue
                bot = min(lo[lh:t])
                if not (0.5 <= bot / h[lh] <= 0.85):
                    continue
                rec = [j for j in range(lh + 5, t - 4) if h[j] >= h[lh] * 0.95]
                if rec and 5 <= t - rec[-1] <= 20 and 0.85 <= min(lo[rec[-1]:t]) / h[rec[-1]] <= 0.95 and c[t] > h[lh] >= c[t - 1]:
                    sig["S8b 컵앤핸들"] = (20, 0.12, 40, c[t] / h[lh], None)
                    break
            for s, (tr_, stop, maxd, sc, ex) in sig.items():
                if busy.get(s, -1) >= t:
                    continue
                if tr_ == "hold14":
                    e = o[k]; j = min(k + 14, n - 1); g = c[j] / e - 1
                    if min(lo[k:j + 1]) <= e * (1 - stop):
                        g = -stop
                else:
                    j, g = dexit(D, c, lo, m20, m10, k, stop, tr_, maxd)
                add(s, m, D[k]["d"], D[j]["d"], g, sc, ex)
                busy[s] = j
    # ── 1시간 전략 ──
    if m == "KRW-BTC":
        continue
    try:
        cs = load1h(m)
    except Exception:
        continue
    N = len(cs)
    if N < 900:
        continue
    cl = [x["c"] for x in cs]; hi = [x["h"] for x in cs]; lw = [x["l"] for x in cs]; vo = [x["v"] for x in cs]
    e20, e200 = ema(cl, 20), ema(cl, 200)
    rs = rsi_(cl)
    pv = [0.0]
    for i in range(N):
        pv.append(pv[-1] + cl[i] * vo[i])
    busy1 = busy2 = -1
    for i in range(760, N - 50):
        if cs[i].get("gap") or not cl[i]:
            continue
        v24 = pv[i + 1] - pv[i - 23]
        if v24 < 1e9:
            continue
        kk = bisect_right(bts, cs[i]["t"][:13]) - 1
        b24 = (bcl[kk] / bcl[kk - 24] - 1) * 100 if kk >= 24 else 0
        d20 = (cl[i] / e20[i] - 1) * 100
        if i > busy1 and b24 <= -5 and rs[i] is not None and rs[i] < 30 and d20 <= -3:
            e = cs[i + 1]["o"]; j = i + 25
            add("S1 패닉 반등", m, cs[i + 1]["t"], cs[j]["t"], cl[j] / e - 1, -d20, dict(day=cs[i]["t"][:10]))
            busy1 = j
        if i > busy2:
            r24 = (cl[i] / cl[i - 24] - 1) * 100
            if 2 <= r24 < 10 and 0.5 <= d20 < 5 and 3 <= (cl[i] / e200[i] - 1) * 100 < 20 and rs[i] and 50 <= rs[i] < 70:
                if cl[i] >= max(hi[i - 719:i + 1]) * 0.9 and sum(1 for q in range(i - 23, i + 1) if cl[q] > cs[q]["o"]) >= 14:
                    v168 = pv[i + 1] - pv[i - 167]
                    vr = v24 / (v168 / 7) if v168 else 0
                    if 0.8 <= vr < 2:
                        e = cs[i + 1]["o"]; g, j = None, i + 48
                        for q in range(i + 1, i + 49):
                            if lw[q] <= e * 0.96:
                                g, j = -0.04, q; break
                            if hi[q] >= e * 1.08:
                                g, j = 0.08, q; break
                        if g is None:
                            g = cl[i + 48] / e - 1
                        add("S2 건강한 상승", m, cs[i + 1]["t"], cs[j]["t"], g, cl[i] / max(hi[i - 719:i + 1]))
                        busy2 = j
os.makedirs("bt_out", exist_ok=True)
import base64, zlib
_z = base64.b64encode(zlib.compress(json.dumps(dict(part=PART, tr=TR, days=DAYS), ensure_ascii=False).encode(), 9)).decode()
for _i in range(0, len(_z), 30000):
    print(f"Z8 {PART} {_i // 30000} {_z[_i:_i + 30000]}")
print("===== 결과 =====\n조각", PART, "코인", len(mine), "후보", len(TR), flush=True)
