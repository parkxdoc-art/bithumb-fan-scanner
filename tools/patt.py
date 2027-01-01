"""1/1 엉아: 차트 패턴 · 캔들 모양 분석 — 헤드앤숄더(역) · 쌍바닥/쌍봉 · 컵앤핸들 · 삼각형 · 쐐기 · 깃발 · 박스 돌파 + 캔들 20가지
전고점·전저점(좌우 3일보다 높/낮은 날, 3일 뒤에야 확정 → 미래 안 봄)으로 모양을 찾고, 돌파/이탈한 날을 신호로 봄
일봉(1시간봉을 09:00 기준으로 묶음) · 빗썸 전체 · 최대 8년 · 20일 평균 거래대금 1억↑ 날만
결과: 그 뒤 14일 안에 2배 · +50% · -20% 확률, 14일 뒤 평균, 3일 뒤 평균 (앞4년/뒤4년)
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



PAT = ["역헤드앤숄더 목선 돌파", "헤드앤숄더 목선 이탈", "쌍바닥(W) 돌파", "쌍봉(M) 이탈", "컵앤핸들 돌파", "상승 삼각형 돌파",
       "하락 삼각형 이탈", "하락 쐐기 위로 돌파", "상승 쐐기 아래로 이탈", "상승 깃발 돌파", "박스(20~60일) 위로 돌파", "박스 아래로 이탈"]
CAN = ["관통형", "상승 잉태형", "집게 바닥", "역망치형", "잠자리 도지", "양봉 마루보주", "세 개 안쪽 상승", "상승 삼법",
       "먹구름형", "석별형(저녁별)", "교수형", "흑삼병", "하락 잉태형", "집게 천장", "음봉 마루보주", "비석 도지"]
E = {f"[패턴] {p}(1)": [0.5] for p in PAT}
E.update({f"[캔들] {p}(1)": [0.5] for p in CAN})
ST = {}
K = 3
for m in mine:
    try:
        D = daily(m)
    except Exception:
        continue
    n = len(D)
    if n < 200:
        continue
    o = [x["o"] for x in D]; h = [x["h"] for x in D]; lo = [x["l"] for x in D]; c = [x["c"] for x in D]
    v = [x["v"] for x in D]; val = [x["val"] for x in D]
    m20 = sma(c, 20)
    ph = [j for j in range(K, n - K) if h[j] == max(h[j - K:j + K + 1])]
    pl = [j for j in range(K, n - K) if lo[j] == min(lo[j - K:j + K + 1])]
    for t in range(130, n - 14):
        if sum(val[t - 19:t + 1]) / 20 < 1e8 or not c[t]:
            continue
        H = [j for j in ph if t - 120 <= j <= t - K]       # t 시점에 확정된 전고점
        L = [j for j in pl if t - 120 <= j <= t - K]
        f = {}
        up_t = c[t] > h[t - 1] and c[t] > o[t]
        # 역헤드앤숄더: 저점 3개(가운데가 제일 낮음, 양 어깨 10% 안) · 그 사이 고점 2개로 목선 · 오늘 처음 목선 위 마감
        ihs = hs = dbl = dtp = cup = asc = dsc = fw = rw = flag = bu = bd = 0
        if len(L) >= 3:
            a, b_, d_ = L[-3], L[-2], L[-1]
            if lo[b_] < lo[a] and lo[b_] < lo[d_] and abs(lo[a] - lo[d_]) / lo[b_] < 0.10 and t - d_ <= 20:
                hs1 = [j for j in H if a < j < b_]; hs2 = [j for j in H if b_ < j < d_]
                if hs1 and hs2:
                    neck = max(h[hs1[-1]], h[hs2[-1]])
                    if c[t] > neck >= c[t - 1]:
                        ihs = 1
            if abs(lo[b_] - lo[d_]) / lo[d_] < 0.04 and d_ - b_ >= 8 and t - d_ <= 20:
                mids = [j for j in H if b_ < j < d_]
                if mids:
                    mh = max(h[j] for j in mids)
                    if c[t] > mh >= c[t - 1] and mh / lo[d_] > 1.08:
                        dbl = 1
        if len(H) >= 3:
            a, b_, d_ = H[-3], H[-2], H[-1]
            if h[b_] > h[a] and h[b_] > h[d_] and abs(h[a] - h[d_]) / h[b_] < 0.10 and t - d_ <= 20:
                l1 = [j for j in L if a < j < b_]; l2 = [j for j in L if b_ < j < d_]
                if l1 and l2:
                    neck = min(lo[l1[-1]], lo[l2[-1]])
                    if c[t] < neck <= c[t - 1]:
                        hs = 1
            if abs(h[b_] - h[d_]) / h[d_] < 0.04 and d_ - b_ >= 8 and t - d_ <= 20:
                mids = [j for j in L if b_ < j < d_]
                if mids:
                    ml = min(lo[j] for j in mids)
                    if c[t] < ml <= c[t - 1] and h[d_] / ml > 1.08:
                        dtp = 1
        # 컵앤핸들: 30~120일 전 왼쪽 고점 → 15~50% 빠짐 → 왼쪽 고점 5% 안까지 회복 → 5~20일 손잡이 눌림 5~15% → 오늘 왼쪽 고점 돌파
        for lh in [j for j in H if 30 <= t - j <= 120][-3:]:
            bot = min(lo[lh:t])
            if not (0.5 <= bot / h[lh] <= 0.85):
                continue
            rec = [j for j in range(lh + 5, t - 4) if h[j] >= h[lh] * 0.95]
            if not rec:
                continue
            r0 = rec[-1]
            hdl = min(lo[r0:t])
            if 5 <= t - r0 <= 20 and 0.85 <= hdl / h[r0] <= 0.95 and c[t] > h[lh] >= c[t - 1]:
                cup = 1
                break
        # 삼각형 · 쐐기 (최근 전고점 2~3개, 전저점 2~3개)
        if len(H) >= 2 and len(L) >= 2 and t - H[-1] <= 15:
            h1, h2 = h[H[-2]], h[H[-1]]; l1, l2 = lo[L[-2]], lo[L[-1]]
            if abs(h1 - h2) / h2 < 0.02 and l2 > l1 * 1.02 and c[t] > max(h1, h2) >= c[t - 1]:
                asc = 1
            if abs(l1 - l2) / l2 < 0.02 and h2 < h1 * 0.98 and c[t] < min(l1, l2) <= c[t - 1]:
                dsc = 1
            sl_h = (h2 - h1) / (H[-1] - H[-2]); sl_l = (l2 - l1) / (L[-1] - L[-2]) if L[-1] != L[-2] else 0
            line_h = h2 + sl_h * (t - H[-1]); line_l = l2 + sl_l * (t - L[-1])
            line_h1 = h2 + sl_h * (t - 1 - H[-1]); line_l1 = l2 + sl_l * (t - 1 - L[-1])
            if h2 < h1 and l2 < l1 and sl_h < sl_l < 0 and c[t] > line_h and c[t - 1] <= line_h1:
                fw = 1
            if h2 > h1 and l2 > l1 and sl_l > sl_h > 0 and c[t] < line_l and c[t - 1] >= line_l1:
                rw = 1
        # 상승 깃발: 10일 안 +30% 장대 상승(깃대) → 3~15일 눌림(깃대의 50% 안 · 거래량 줄어듦) → 오늘 눌림 고점 돌파
        for fl_len in range(3, 16):
            s = t - fl_len
            if s - 10 < 0:
                break
            pole_lo = min(lo[s - 10:s]); pole_hi = max(h[s - 10:s + 1])
            if pole_hi / pole_lo < 1.3:
                continue
            fh = max(h[s:t]); fl_ = min(lo[s:t])
            if fl_ >= pole_hi - (pole_hi - pole_lo) * 0.5 and sum(v[s:t]) / fl_len < sum(v[s - 10:s]) / 10 and c[t] > fh >= c[t - 1]:
                flag = 1
                break
        # 박스: 20~60일 고저폭 25% 안 → 오늘 처음 박스 위/아래 마감
        for bl in (20, 40, 60):
            bh, bb = max(h[t - bl:t]), min(lo[t - bl:t])
            if bh / bb <= 1.25:
                if c[t] > bh >= c[t - 1]:
                    bu = 1
                if c[t] < bb <= c[t - 1]:
                    bd = 1
        for p, x in zip(PAT, (ihs, hs, dbl, dtp, cup, asc, dsc, fw, rw, flag, bu, bd)):
            f[f"[패턴] {p}(1)"] = x
        # 캔들
        B = lambda j: abs(c[j] - o[j]); R = lambda j: (h[j] - lo[j]) or 1e-12
        U = lambda j: h[j] - max(o[j], c[j]); W = lambda j: min(o[j], c[j]) - lo[j]
        g = lambda j: c[j] > o[j]; r = lambda j: c[j] < o[j]
        avgb = sum(B(j) for j in range(t - 20, t)) / 20 or 1e-12
        downtr = c[t - 1] < m20[t - 1]; uptr = c[t - 1] > m20[t - 1]
        cd = {
            "관통형": downtr and r(t - 1) and g(t) and o[t] < lo[t - 1] and c[t] > (o[t - 1] + c[t - 1]) / 2 and c[t] < o[t - 1],
            "상승 잉태형": downtr and r(t - 1) and B(t - 1) > avgb and g(t) and o[t] > c[t - 1] and c[t] < o[t - 1],
            "집게 바닥": downtr and abs(lo[t] - lo[t - 1]) / lo[t] < 0.002 and r(t - 1) and g(t),
            "역망치형": downtr and U(t) >= 2 * B(t) and W(t) <= B(t),
            "잠자리 도지": downtr and B(t) <= 0.1 * R(t) and W(t) >= 0.6 * R(t),
            "양봉 마루보주": g(t) and B(t) >= 0.95 * R(t) and B(t) > avgb,
            "세 개 안쪽 상승": downtr and r(t - 2) and g(t - 1) and o[t - 1] > c[t - 2] and c[t - 1] < o[t - 2] and g(t) and c[t] > o[t - 2],
            "상승 삼법": g(t - 4) and B(t - 4) > avgb and all(B(j) < B(t - 4) and lo[j] > lo[t - 4] and h[j] < h[t - 4] for j in (t - 3, t - 2, t - 1)) and g(t) and c[t] > c[t - 4],
            "먹구름형": uptr and g(t - 1) and r(t) and o[t] > h[t - 1] and c[t] < (o[t - 1] + c[t - 1]) / 2 and c[t] > o[t - 1],
            "석별형(저녁별)": uptr and g(t - 2) and B(t - 1) < 0.3 * B(t - 2) and r(t) and c[t] < (o[t - 2] + c[t - 2]) / 2,
            "교수형": uptr and W(t) >= 2 * B(t) and U(t) <= B(t),
            "흑삼병": all(r(j) and c[j] < c[j - 1] for j in (t - 2, t - 1, t)),
            "하락 잉태형": uptr and g(t - 1) and B(t - 1) > avgb and r(t) and o[t] < c[t - 1] and c[t] > o[t - 1],
            "집게 천장": uptr and abs(h[t] - h[t - 1]) / h[t] < 0.002 and g(t - 1) and r(t),
            "음봉 마루보주": r(t) and B(t) >= 0.95 * R(t) and B(t) > avgb,
            "비석 도지": uptr and B(t) <= 0.1 * R(t) and U(t) >= 0.6 * R(t),
        }
        for p, x in cd.items():
            f[f"[캔들] {p}(1)"] = 1 if x else 0
        c0 = c[t]
        mx = max(c[t + 1:t + 15]) / c0 - 1; mn = min(lo[t + 1:t + 15]) / c0 - 1
        row = [1, mx >= 1, mx >= 0.5, mn <= -0.2, c[t + 14] / c0 - 1, c[t + 3] / c0 - 1]
        era = "앞" if str(D[t]["d"])[:4] <= "2022" else "뒤"
        for nm, x in f.items():
            kk = f"{nm}|{bisect_right(E[nm], x)}|{era}"
            s_ = ST.setdefault(kk, [0] * 6)
            for i in range(6):
                s_[i] += row[i]
print("INDJSON " + json.dumps(dict(part=PART, st=ST, e=E), ensure_ascii=False))
print("===== 결과 =====\n조각", PART)
