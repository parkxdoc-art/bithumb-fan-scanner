"""1/1 엉아: 분석에서 나온 +3% 오를 때 공통점 — 모든 코인 1시간봉 전부 (뽑기 없음): 이평 10가지(단순·지수) · 볼밴 · RSI · MACD · 캔들 · 거래량 / 24시간 안 +3% 닿았나 · 닿기 전 얼마나 빠졌나 — 매매 후보를 뽑아 JSON으로 (모아서 '한 번에 최대 N개'로 굴림)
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


MAS = (5, 10, 20, 30, 50, 60, 100, 120, 200, 240)
DE = [-5, -2, -0.5, 0.5, 2, 5]           # 이평과의 거리(%) 칸
AG = {}


def add(key, hit, clean, mae):
    a = AG.get(key)
    if a is None:
        a = AG[key] = [0, 0, 0, 0.0]
    a[0] += 1
    if hit:
        a[1] += 1
        a[3] += mae
        if clean:
            a[2] += 1


for m in mine:
    if m == "KRW-BTC":
        pass
    try:
        cs = load1h(m)
    except Exception:
        continue
    N = len(cs)
    if N < 300:
        continue
    o = [x["o"] for x in cs]; h = [x["h"] for x in cs]; lo = [x["l"] for x in cs]; c = [x["c"] for x in cs]; v = [x["v"] for x in cs]
    EM = {n: ema(c, n) for n in MAS}; SM = {n: sma(c, n) for n in MAS}
    rs = rsi_(c)
    e12, e26 = ema(c, 12), ema(c, 26)
    mac = [a - b for a, b in zip(e12, e26)]
    sig = ema(mac, 9)
    hist = [a - b for a, b in zip(mac, sig)]
    s20 = SM[20]
    pv = [0.0]; vs = [0.0]; cs2 = [0.0]; cq = [0.0]
    for i in range(N):
        pv.append(pv[-1] + c[i] * v[i]); vs.append(vs[-1] + v[i]); cs2.append(cs2[-1] + c[i]); cq.append(cq[-1] + c[i] * c[i])
    for i in range(250, N - 25):
        if cs[i].get("gap") or not c[i] or not o[i] or pv[i + 1] - pv[i - 23] < 1e8:
            continue
        e = o[i + 1]
        if not e:
            continue
        tgt = e * 1.03; mn = e; hit = False
        for q in range(i + 1, i + 25):
            if h[q] >= tgt:
                mn = min(mn, lo[q]) if lo[q] < e and False else mn
                hit = True
                break
            mn = min(mn, lo[q])
        mae = (mn / e - 1) * 100
        clean = hit and mae > -2
        era = "앞" if cs[i]["t"] < "2023" else "뒤"
        A = lambda k: add(k + "|" + era, hit, clean, mae)
        A("전체")
        if hit:
            A("닿기전하락|" + str(bk(mae, [-10, -5, -3, -2, -1, -0.5])))
        # 이평
        for n in MAS:
            for nm, arr in (("E", EM[n]), ("S", SM[n])):
                ma = arr[i]
                if not ma:
                    continue
                dgap = (c[i] / ma - 1) * 100
                up = arr[i] > arr[i - 3]
                A(f"{nm}{n}|{bk(dgap, DE)}|{'오름' if up else '내림'}")
                # 지지: 이번 봉 저가가 이평 ±0.5% 안에 닿고 이평 위에서 마감
                if lo[i] <= ma * 1.005 and c[i] > ma and lo[i] >= ma * 0.99:
                    A(f"{nm}{n}지지|{'오름' if up else '내림'}")
        # 정배열 (지수 5>20>60>120)
        A("정배열|" + ("예" if EM[5][i] > EM[20][i] > EM[60][i] > EM[120][i] else "역배열" if EM[5][i] < EM[20][i] < EM[60][i] < EM[120][i] else "섞임"))
        # 볼밴
        sm = (cs2[i + 1] - cs2[i - 19]) / 20
        var = max((cq[i + 1] - cq[i - 19]) / 20 - sm * sm, 0)
        sd = var ** 0.5
        if sd:
            pb = (c[i] - (sm - 2 * sd)) / (4 * sd)
            bw = 4 * sd / sm * 100
            A("볼밴%B|" + str(bk(pb, [-0.2, 0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.2])))
            A("볼밴폭|" + str(bk(bw, [2, 3, 4, 6, 8, 12, 18])))
            A("볼밴%B×폭|" + str(bk(pb, [0, 0.5, 1.0])) + "|" + str(bk(bw, [4, 8, 14])))
        # RSI
        if rs[i] is not None:
            A("RSI|" + str(bk(rs[i], [25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80])))
            A("RSI방향|" + str(bk(rs[i], [30, 50, 70])) + "|" + ("오름" if rs[i] > (rs[i - 1] or 0) else "내림"))
        # MACD
        A("MACD|" + ("0위" if mac[i] > 0 else "0아래") + "|" + ("히스토 오름" if hist[i] > hist[i - 1] else "히스토 내림"))
        gc = any(hist[k - 1] <= 0 < hist[k] for k in range(i - 2, i + 1))
        dc = any(hist[k - 1] >= 0 > hist[k] for k in range(i - 2, i + 1))
        A("MACD교차|" + ("골든(3봉 안)" if gc else "데드(3봉 안)" if dc else "없음") + "|" + ("0위" if mac[i] > 0 else "0아래"))
        # 캔들
        rg = h[i] - lo[i]
        if rg > 0:
            body = (c[i] - o[i]) / o[i] * 100
            A("몸통|" + str(bk(body, [-3, -1.5, -0.7, -0.2, 0.2, 0.7, 1.5, 3])))
            A("윗꼬리|" + str(bk((h[i] - max(o[i], c[i])) / rg, [0.1, 0.25, 0.4, 0.6])))
            A("아랫꼬리|" + str(bk((min(o[i], c[i]) - lo[i]) / rg, [0.1, 0.25, 0.4, 0.6])))
            A("봉크기|" + str(bk(rg / o[i] * 100, [0.5, 1, 1.5, 2, 3, 5, 8])))
            lw = (min(o[i], c[i]) - lo[i]) / rg; uw = (h[i] - max(o[i], c[i])) / rg; bb = abs(c[i] - o[i]) / rg
            kind = ("망치(아랫꼬리 긴)" if lw >= 0.6 and uw < 0.15 else "역망치(윗꼬리 긴)" if uw >= 0.6 and lw < 0.15 else
                    "도지" if bb < 0.1 else "장대양봉" if c[i] > o[i] and bb > 0.8 else "장대음봉" if c[i] < o[i] and bb > 0.8 else "보통양봉" if c[i] > o[i] else "보통음봉")
            A("캔들종류|" + kind)
            eng = c[i] > o[i] and c[i - 1] < o[i - 1] and c[i] >= o[i - 1] and o[i] <= c[i - 1]
            A("상승장악형|" + ("예" if eng else "아니오"))
        g = 0
        while g < 12 and c[i - g] > o[i - g]:
            g += 1
        r_ = 0
        while r_ < 12 and c[i - r_] < o[i - r_]:
            r_ += 1
        A("연속양봉|" + str(min(g, 6)))
        A("연속음봉|" + str(min(r_, 6)))
        A("직전3봉|" + "".join("양" if c[k] > o[k] else "음" for k in range(i - 2, i + 1)))
        va = (vs[i] - vs[i - 20]) / 20
        if va:
            A("거래량(20봉 평균 대비)|" + str(bk(v[i] / va, [0.3, 0.6, 1, 1.5, 2, 3, 5])))
        A("시간|" + str((cs[i]["ts"].hour + 1) % 24))
import base64, zlib
_z = base64.b64encode(zlib.compress(json.dumps({k: [a[0], a[1], a[2], round(a[3], 1)] for k, a in AG.items()}, ensure_ascii=False).encode(), 9)).decode()
for _i in range(0, len(_z), 30000):
    print(f"Z8 {PART} {_i // 30000} {_z[_i:_i + 30000]}")
print("===== 결과 =====\n조각", PART, "시점", sum(a[0] for k, a in AG.items() if k.startswith("전체")), flush=True)
