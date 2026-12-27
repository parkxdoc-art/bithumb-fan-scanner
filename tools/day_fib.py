"""12/27 엉아: 단타(실전 규칙) 신호를 피보 되돌림 위치별로 나눠 보기 — 0.618~0.786 눌림에서 뜬 신호만 고르면 좋아지나
신호봉 기준 최근 look봉 상승 파동(저점→고점)에서: 지금 종가 위치 / 신호 전까지 가장 깊게 내려왔던 위치"""
import os
import sys
import time
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import daytrade as dt  # noqa: E402

t0 = time.time()
fn, mk, _ = app.KINDS["bt"]
p = mk({})
r = fn(p, progress=lambda d, t, m: None)
T = r["trades"]
tf = p["tf"]
print("단타", len(T), f"{(time.time() - t0) / 60:.0f}분", flush=True)
mid = sorted(t["entryTime"] for t in T)[len(T) // 2]
CS = {}


def deep(cs, i, look):
    a = max(0, i - look)
    hk = max(range(a, i + 1), key=lambda k: cs[k]["h"])
    if hk == a:
        return None
    lo = min(cs[k]["l"] for k in range(a, hk + 1))
    hi = cs[hk]["h"]
    if hi <= lo:
        return None
    dl = min(cs[k]["l"] for k in range(hk, i + 1))
    return (hi - dl) / (hi - lo)


B = [(-9, 0.001, "고점 (되돌림 없음)"), (0.001, 0.236, "0~0.236"), (0.236, 0.382, "0.236~0.382"), (0.382, 0.5, "0.382~0.5"),
     (0.5, 0.618, "0.5~0.618"), (0.618, 0.786, "0.618~0.786"), (0.786, 9, "0.786 아래 (깊음)")]
R = defaultdict(list)
for t in T:
    m = t["market"]
    if m not in CS:
        try:
            CS[m] = dt.fetch(m, tf, (p["days"] + 30) * 1440 // tf)
        except Exception:
            CS[m] = []
    cs = CS[m]
    idx = next((k for k, x in enumerate(cs) if x["t"][:16] == t["signalTime"][:16]), None)
    if idx is None:
        R[("err",)].append(t)
        continue
    for look in (24, 48):
        for kind, f in (("지금 위치", dt.fib_ret), ("가장 깊게 내려온 곳", deep)):
            v = f(cs, idx, look)
            if v is None:
                lab = "파동 없음"
            else:
                lab = next(lb for a, b, lb in B if a <= v < b)
            R[(look, kind, lab)].append(t)


def line(lab, ts):
    if not ts:
        return None
    w = [x["won"] for x in ts]
    return (f"   {lab}: {len(ts)}번 · 승률 {sum(v > 0 for v in w) / len(w) * 100:.0f}% · 합 {sum(w) / 10000:+.1f}만 · 한 번 평균 {sum(x['pct'] for x in ts) / len(ts):+.2f}% · "
            f"앞 {sum(x['won'] for x in ts if x['entryTime'] < mid) / 10000:+.1f}만 / 뒤 {sum(x['won'] for x in ts if x['entryTime'] >= mid) / 10000:+.1f}만")


out = [f"[빗썸] 단타 실전 규칙 신호를 피보 위치별로 (1년 · {len(T)}번 · 한 번 {p['invest'] / 10000:.0f}만 · 매칭 실패 {len(R[('err',)])}번)",
       line("전체", T)]
for look in (24, 48):
    for kind in ("지금 위치", "가장 깊게 내려온 곳"):
        out.append(f"\n■ 최근 {look}봉 파동 · 신호 때 {kind}")
        for _, _, lab in B + [(0, 0, "파동 없음")]:
            s = line(lab, R[(look, kind, lab)])
            if s:
                out.append(s)
        g = [t for _, _, lab in B[5:] for t in R[(look, kind, lab)]]
        out.append(line("👉 0.618 아래만 모으면", g) or "   👉 0.618 아래: 없음")
        g2 = [t for _, _, lab in B[:5] + [(0, 0, "파동 없음")] for t in R[(look, kind, lab)]]
        out.append(line("👉 0.618 위(얕은 눌림)만", g2) or "")
print("===== 결과 =====\n" + "\n".join(x for x in out if x) + f"\n({(time.time() - t0) / 60:.0f}분)")
