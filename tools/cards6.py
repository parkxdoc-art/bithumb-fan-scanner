"""1/2 엉아: 지표 카드 6장 분석 (매매 시험 아님) — 돈치안 20/10 · OBV가 따라온 신고가 · 비트 대비 강도(RS) 먼저 신고가 · RSI 40 지키기 · 미너비니 · 2xATR 손절
일봉(1시간봉을 09:00 기준으로 묶음): 신호 난 날 종가 → 14일 뒤 수익 · +20%/-20% 닿은 비율 · 같은 달 전체 평균과 비교용으로 달마다 저장
손절: 1시간봉 6칸마다, 다음 봉 시가에 샀다고 치고 48시간 · 손절 방법 7가지 · 손절 뒤 산 값 +3%까지 다시 오른 비율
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



import base64
import zlib

DAY, ST = {}, {}


def add(tab, key, row):
    a = tab.get(key)
    if a is None:
        a = tab[key] = [0.0] * len(row)
    for q, x in enumerate(row):
        a[q] += x


def rsi(c, n=14):
    out, ag, al = [None] * len(c), 0.0, 0.0
    for i in range(1, len(c)):
        g, l_ = max(c[i] - c[i - 1], 0), max(c[i - 1] - c[i], 0)
        if i <= n:
            ag += g / n
            al += l_ / n
        else:
            ag, al = (ag * (n - 1) + g) / n, (al * (n - 1) + l_) / n
        if i >= n:
            out[i] = 100 - 100 / (1 + ag / al) if al else 100.0
    return out


BD = {x["d"]: x["c"] for x in daily("KRW-BTC")}


def cards(m):
    D = daily(m)
    n = len(D)
    if n < 90:
        return
    o = [x["o"] for x in D]; h = [x["h"] for x in D]; lo = [x["l"] for x in D]; c = [x["c"] for x in D]
    v = [x["v"] for x in D]; val = [x["val"] for x in D]
    rs14 = rsi(c)
    s50, s150, s200 = sma(c, 50), sma(c, 150), sma(c, 200)
    obv = [0.0]
    for i in range(1, n):
        obv.append(obv[-1] + (v[i] if c[i] > c[i - 1] else -v[i] if c[i] < c[i - 1] else 0))
    rel = [c[i] / BD[D[i]["d"]] if BD.get(D[i]["d"]) else None for i in range(n)]
    isbtc = m == "KRW-BTC"
    mm_prev = False
    for t in range(61, n - 14):
        mm = None
        if t >= 365 and s200[t - 22]:
            mm = (c[t] > s50[t] > s150[t] > s200[t] > s200[t - 22]
                  and c[t] >= 0.75 * max(h[t - 364:t + 1]) and c[t] >= 1.3 * min(lo[t - 364:t + 1]))
        was, mm_prev = mm_prev, bool(mm)
        if sum(val[t - 19:t + 1]) / 20 < 1e8 or not c[t]:
            continue
        c0 = c[t]
        r14 = c[t + 14] / c0 - 1
        up20 = dn20 = 0
        for q in range(t + 1, t + 15):          # 먼저 닿은 쪽 (같은 날 둘 다면 나쁜 쪽)
            if lo[q] <= c0 * 0.8:
                dn20 = 1
                break
            if h[q] >= c0 * 1.2:
                up20 = 1
                break
        row = (1, r14, min(r14, 0.5), r14 > 0, up20, dn20, 0.0, 0)
        mo = str(D[t]["d"])[:7]
        tag = []
        hh20, pc60, hc60 = max(h[t - 20:t]), max(c[t - 60:t]), None
        # 1) 돈치안: 종가로 20일 고가를 처음 넘은 날 → 10일 저가 이탈(종가)까지 들고 간 수익도 같이
        if c0 > hh20 and not c[t - 1] > max(h[t - 21:t - 1]):
            q = t + 1
            while q < n - 1 and c[q] >= min(lo[q - 10:q]):
                q += 1
            tr = c[q] / c0 - 1 - 0.0018
            add(DAY, f"돈치안 20일 돌파|{mo}", (1, r14, min(r14, 0.5), r14 > 0, up20, dn20, tr, tr > 0))
        # 2) OBV: 60일 종가 신고가를 처음 넘은 날
        newp = c0 > pc60
        if newp and not c[t - 1] > max(c[t - 61:t - 1]):
            tag.append("신고가 · OBV도 신고가" if obv[t] > max(obv[t - 60:t]) else "신고가 · OBV는 못 따라옴")
        # 3) RS
        if not isbtc and all(rel[j] for j in range(t - 61, t + 1)):
            newr = rel[t] > max(rel[t - 60:t])
            gap = c0 / pc60 - 1
            if -0.15 <= gap <= 0:
                if newr and not rel[t - 1] > max(rel[t - 61:t - 1]):
                    tag.append("RS 먼저 신고가 (가격은 0~15% 아래)")
                if not newr:
                    tag.append("비교: 고점 0~15% 아래 · RS 신고가 아님")
            if newp and not c[t - 1] > max(c[t - 61:t - 1]):
                tag.append("가격 신고가 · RS도 신고가" if newr else "가격 신고가 · RS는 아님")
        # 4) RSI 범위
        R = rs14[t - 60:t]
        if R[0] is not None and max(R) >= 70:
            low = min(rs14[t - 10:t])
            if rs14[t] >= 50 > rs14[t - 1] and low < 50:
                tag.append("RSI 눌림 뒤 50 회복 · 40 지킴" if low >= 40 else "RSI 눌림 뒤 50 회복 · 40 깨졌었음")
            if rs14[t] < 40 <= rs14[t - 1]:
                tag.append("RSI 40 깨진 날")
            if 40 <= rs14[t] < 45 and low >= 40:
                tag.append("RSI 40~45 눌림 중 (아직 지킴)")
        # 5) 미너비니
        if mm is not None:
            tag.append("미너비니 조건 맞음" if mm else "미너비니 조건 안 맞음")
            if mm and not was:
                tag.append("미너비니 처음 맞은 날")
        add(DAY, f"전체|{mo}", row)
        for k in tag:
            add(DAY, f"{k}|{mo}", row)


NM = ["-3%", "-5%", "-8%", "1시간 2xATR", "1시간 4xATR", "24시간 바닥 바로 아래", "24시간 바닥 - 0.7ATR"]


def stops(m):
    got, _ = dt._cload(m, 60)
    rows = [dt._conv(x) for _, x in sorted(got.items())]
    cs = dt.continuous(rows, 60) if rows else []
    N = len(cs)
    if N < 400:
        return
    o = [x["o"] for x in cs]; h = [x["h"] for x in cs]; lo = [x["l"] for x in cs]; c = [x["c"] for x in cs]; v = [x["v"] for x in cs]
    tr = [h[0] - lo[0]] + [max(h[i], c[i - 1]) - min(lo[i], c[i - 1]) for i in range(1, N)]
    at = wilder(tr, 14)
    off = sum(map(ord, m)) % 6
    for i in range(200 + off, N - 50, 6):
        if cs[i].get("gap") or not o[i + 1] or not at[i]:
            continue
        if sum(c[j] * v[j] for j in range(i - 23, i + 1)) < 1e9:
            continue
        e = o[i + 1]
        l24, h24 = min(lo[i - 23:i + 1]), max(h[i - 23:i + 1])
        rg = (h24 / l24 - 1) * 100
        era = "앞" if cs[i]["t"] < "2023" else "뒤"
        grp = ["전체", "24시간 폭 " + ("5%↓" if rg < 5 else "5~10%" if rg < 10 else "10~20%" if rg < 20 else "20%↑")]
        a = at[i]
        P = [e * .97, e * .95, e * .92, e - 2 * a, e - 4 * a, l24 * 0.998, l24 - 0.7 * a]
        end = i + 49
        for nm, sp in zip(NM, P):
            dist = 1 - sp / e
            if dist < 0.005 or dist > 0.5:
                continue
            k = next((q for q in range(i + 1, end) if lo[q] <= sp), None)
            if k is None:
                ret, hit, back = c[end - 1] / e - 1, 0, 0
            else:
                ret, hit = min(sp, o[k]) / e - 1, 1
                back = 1 if max(h[k + 1:end], default=0) >= e * 1.03 else 0
            ret -= 0.0018
            for g in grp:
                add(ST, f"{nm}|{g}|{era}", (1, hit, back, ret, ret / dist, dist, ret * ret))


ok, err = 0, []
for m in mine:
    try:
        cards(m)
        stops(m)
        ok += 1
    except Exception as e:
        err.append(f"{m}:{type(e).__name__}:{str(e)[:40]}")
out = dict(day={k: [round(x, 4) for x in a] for k, a in DAY.items()}, st={k: [round(x, 4) for x in a] for k, a in ST.items()}, n=ok, err=err)
z = base64.b64encode(zlib.compress(json.dumps(out, ensure_ascii=False).encode(), 9)).decode()
for i in range(0, len(z), 30000):
    print(f"Z6 {PART} {i // 30000} {z[i:i + 30000]}")
print("===== 결과 =====\n조각", PART, "코인", ok, "오류", len(err), err[:5], flush=True)
