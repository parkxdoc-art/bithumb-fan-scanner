"""1/1 엉아: 단타 손볼 곳 — ① 같은 시간엔 1개만 ② 비트 1시간 흐름 약하면 쉬기 ③ 최근 3개월 진 단타의 공통점
BT_BODY {"days": 365|730|1095} 로 나눠서 동시에"""
import json
import os
import sys
from statistics import median

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402

b = json.loads(os.environ.get("BT_BODY") or "{}")
days = int(b.get("days", 365))
fn, mk, _ = app.KINDS["bt"]
res = fn(mk({"days": days}), progress=lambda d, t, m: None)
T = sorted(res["trades"], key=lambda t: t["entryTime"])
INV = 100000
won = lambda ts: sum(t["pct"] for t in ts) / 100 * INV
n = len(T)
edges = [T[n * k // 4]["entryTime"] for k in range(4)] + ["9999"] if n >= 4 else ["0000"] * 5
q4 = lambda ts: [round(won([t for t in ts if edges[k] <= t["entryTime"] < edges[k + 1]]) / 1e4, 1) for k in range(4)]


def line(name, ts):
    if not ts:
        return f"■ {name}: 0번"
    eq = pk = dd = 0
    for t in sorted(ts, key=lambda t: t["exitTime"]):
        eq += t["pct"] / 100 * INV
        pk = max(pk, eq)
        dd = min(dd, eq - pk)
    w = sum(1 for t in ts if t["pct"] > 0)
    top5 = sum(sorted(t["pct"] for t in ts)[:-5]) / 100 * INV
    stress = sum(t["pct"] - 0.2 for t in ts) / 100 * INV
    return (f"■ {name}: {len(ts)}번 · 승률 {w / len(ts) * 100:.0f}% · 합 {won(ts) / 1e4:+.1f}만 · 최대낙폭 {dd / 1e4:.1f}만 · "
            f"구간 {' / '.join(f'{x:+.1f}' for x in q4(ts))} · 큰5빼도 {top5 / 1e4:+.1f}만 · 비용↑ {stress / 1e4:+.1f}만")


out = [f"단타 최근 {days}일 · 한 번 10만 원 기준"]
out.append(line("⭐ 지금", T))
# ① 같은 시간(같은 봉)에 여러 개면 손절폭이 제일 좁은 1개만
by = {}
for t in T:
    by.setdefault(t["entryTime"][:13], []).append(t)
one = [min(v, key=lambda t: t.get("stopPct") or 99) for v in by.values()]
out.append(f"(같은 시간에 2개 이상 산 적 {sum(1 for v in by.values() if len(v) > 1)}번)")
out.append(line("① 같은 시간엔 1개만 (손절폭 좁은 것)", one))
one2 = [max(v, key=lambda t: t.get("rvol") or 0) for v in by.values()]
out.append(line("① 같은 시간엔 1개만 (거래량 센 것)", one2))
# ② 비트 1시간 흐름 — 단타 결과에 비트 정보가 비어 있어서 직접 계산 (비트 1시간봉 · 20봉·50봉 평균선 · 24시간 등락)
import daytrade as dt  # noqa: E402
from bisect import bisect_right  # noqa: E402
bc = dt.fetch("KRW-BTC", 60, days * 24 + 200)
bt_ = [x["t"][:16] for x in bc]
cl_ = [x["c"] for x in bc]
def ema(xs, n):
    k, e, o = 2 / (n + 1), None, []
    for x in xs:
        e = x if e is None else e + k * (x - e)
        o.append(e)
    return o
e20, e50 = ema(cl_, 20), ema(cl_, 50)
def bstate(t):
    i = bisect_right(bt_, str(t.get("signalTime") or t["entryTime"])[:16]) - 1
    if i < 50:
        return None
    return dict(g20=(cl_[i] / e20[i] - 1) * 100, up=e20[i] > e50[i], c24=(cl_[i] / cl_[i - 24] - 1) * 100)
for t in T:
    t["_b"] = bstate(t)
ok = lambda t, f: t["_b"] is None or f(t["_b"])
out.append(line("② 비트 1시간 20봉선 아래면 쉬기", [t for t in T if ok(t, lambda s: s["g20"] >= 0)]))
out.append(line("② 비트 1시간 20봉선 -1% 아래면 쉬기", [t for t in T if ok(t, lambda s: s["g20"] >= -1)]))
out.append(line("② 비트 1시간 20<50 (하락 흐름)이면 쉬기", [t for t in T if ok(t, lambda s: s["up"])]))
out.append(line("② 비트 24시간 -2% 아래면 쉬기", [t for t in T if ok(t, lambda s: s["c24"] >= -2)]))


# ③ 최근 3개월 진 단타의 공통점
cut = max(t["entryTime"] for t in T)[:7]
from datetime import datetime, timedelta
c3 = (datetime.fromisoformat(max(t["entryTime"] for t in T)[:10]) - timedelta(days=91)).strftime("%Y-%m-%d")
R3 = [t for t in T if t["entryTime"] >= c3]
E9 = [t for t in T if t["entryTime"] < c3]
out.append(f"\n[최근 3개월 ({c3}~) {len(R3)}번 · 합 {won(R3) / 1e4:+.1f}만 · 그 전 {len(E9)}번 {won(E9) / 1e4:+.1f}만]")
keys = ["btcH1Gap", "btcDGap", "coinDGap", "coinH4Gap", "rvol", "rsi", "vwapGap", "emaGap", "atrPct", "stopPct", "fanGap", "chg24h", "range24h", "hour", "bars"]
L3 = [t for t in R3 if t["pct"] <= 0]
W3 = [t for t in R3 if t["pct"] > 0]
for k in keys:
    a = [t[k] for t in L3 if t.get(k) is not None]
    w = [t[k] for t in W3 if t.get(k) is not None]
    if len(a) >= 5 and len(w) >= 5:
        out.append(f"  {k}: 진 것 {median(a):.2f} · 이긴 것 {median(w):.2f}")
why = {}
for t in R3:
    why.setdefault(t["why"], [0, 0])
    why[t["why"]][0] += 1
    why[t["why"]][1] += t["pct"]
out.append("  최근 3개월 끝난 방식: " + " · ".join(f"{k} {v[0]}번 {v[1]:+.0f}%p" for k, v in why.items()))
# 최근 3개월 손해 무리를 거르면서 그 전 9개월도 안 나빠지는 한 줄 조건
cands = []
for k in keys:
    xs = sorted({round(t[k], 2) for t in T if t.get(k) is not None})
    qs = [xs[len(xs) * q // 10] for q in range(1, 10)] if len(xs) >= 10 else xs
    for e in qs:
        for side in ("이상", "미만"):
            bad = lambda t: t.get(k) is not None and ((t[k] >= e) if side == "이상" else (t[k] < e))
            g3 = [t for t in R3 if bad(t)]
            g9 = [t for t in E9 if bad(t)]
            if len(g3) < 5 or won(g3) >= 0 or won(g9) > 0 or len(g3) + len(g9) > n * 0.4:
                continue
            cands.append((won(g3) + won(g9), k, e, side, len(g3), won(g3), len(g9), won(g9)))
cands.sort()
seen = set()
for c in cands:
    if c[1] in seen:
        continue
    seen.add(c[1])
    out.append(f"  후보: {c[1]} {c[2]} {c[3]}은 안 삼 → 최근 3개월 {c[4]}번 {c[5] / 1e4:+.1f}만 · 그 전 {c[6]}번 {c[7] / 1e4:+.1f}만 빠짐")
    kk, ee, sd = c[1], c[2], c[3]
    keep = [t for t in T if not (t.get(kk) is not None and ((t[kk] >= ee) if sd == "이상" else (t[kk] < ee)))]
    out.append("    " + line(f"거른 뒤", keep))
    if len(seen) >= 6:
        break
print("===== 결과 =====\n" + "\n".join(out))
