"""12/30 엉아: 급등주 손절된 매매만 모아서 '살 때 이미 보이던 특징'으로 미리 거를 수 있나 (4년 · 해마다 나눠 확인)"""
import os
import sys
from statistics import median

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import pump  # noqa: E402

pump.BT_VARIANTS = [pump.BT_VARIANTS[0]]
fn, mk, _ = app.KINDS["pumpbt"]
res = fn(mk({"days": 1460}), progress=lambda d, t, m: None)
T = [t for t in res["trades"] if t.get("feat")]
T.sort(key=lambda t: t["entryTime"])
n = len(T)
edges = [T[n * k // 4]["entryTime"] for k in range(4)] + ["9999"]
seg = lambda t: next(k for k in range(4) if edges[k] <= t["entryTime"] < edges[k + 1])
year = lambda ts: [round(sum(t["won"] for t in ts if seg(t) == k) / 1e4, 1) for k in range(4)]
out = []
loss = [t for t in T if t["won"] <= 0]
stop = [t for t in T if "손절" in t["why"] and "필요" not in t["why"]]
win = [t for t in T if t["won"] > 0]
out.append(f"4년 매매 {n}번 · 총 {sum(t['won'] for t in T) / 1e4:+.1f}만 · 해마다 {year(T)}")
out.append(f"손절(-5%) {len(stop)}번 · 합계 {sum(t['won'] for t in stop) / 1e4:+.1f}만 · 진 매매 전체 {len(loss)}번 {sum(t['won'] for t in loss) / 1e4:+.1f}만")
why = {}
for t in T:
    w = t["why"].split("→")[-1]
    why.setdefault(w, [0, 0])
    why[w][0] += 1
    why[w][1] += t["won"]
out.append("어떻게 끝났나: " + " · ".join(f"{k} {v[0]}번 {v[1] / 1e4:+.0f}만" for k, v in sorted(why.items(), key=lambda x: x[1][1])))

keys = sorted({k for t in T for k, v in t["feat"].items() if isinstance(v, (int, float))})
out.append("\n[특징별 · 손절된 것 vs 이긴 것 가운데값]")
for k in keys:
    a = [t["feat"][k] for t in stop if t["feat"].get(k) is not None]
    b = [t["feat"][k] for t in win if t["feat"].get(k) is not None]
    if len(a) >= 10 and len(b) >= 10:
        out.append(f"  {k}: 손절 {median(a):.2f} · 이김 {median(b):.2f}")

cands = []
for k in keys:
    xs = sorted({round(t["feat"][k], 2) for t in T if t["feat"].get(k) is not None})
    if len(xs) < 10:
        qs = xs
    else:
        qs = [xs[len(xs) * q // 20] for q in range(1, 20)]
    for e in qs:
        for side in ("이상", "미만"):
            g = [t for t in T if t["feat"].get(k) is not None and ((t["feat"][k] >= e) if side == "이상" else (t["feat"][k] < e))]
            if len(g) < 12 or len(g) > n * 0.35:
                continue
            ys = year(g)
            if sum(1 for y in ys if y < 0) < 3 or sum(ys) >= 0:      # 4구간 중 3구간 이상 손해 · 합계 손해인 무리만
                continue
            keep = [t for t in T if t not in g]
            kw = sum(t["won"] for t in keep)
            top5 = sum(sorted(t["won"] for t in keep)[:-5])
            cands.append((sum(ys), k, e, side, len(g), sum(1 for t in g if t in stop), sum(t["won"] > 0 for t in g),
                          ys, len(keep), kw, year(keep), top5, sum(t["won"] > 0 for t in keep) / len(keep) * 100))
cands.sort()
seen = set()
out.append("\n[거르면 좋아지는 후보 · 빠지는 무리가 4구간 중 3구간 이상 손해]")
for c in cands:
    if c[1] in seen:
        continue
    seen.add(c[1])
    s, k, e, side, ng, ns, nw, ys, nk, kw, ky, top5, wr = c
    out.append(f"■ {k} {e} {side}은 안 삼 → 빠지는 것 {ng}번 (손절 {ns} · 이긴 것 {nw}) 합계 {s:+.1f}만 {ys}\n"
               f"   남는 것 {nk}번 · 승률 {wr:.0f}% · 총 {kw / 1e4:+.1f}만 · 해마다 {ky} · 큰5빼도 {top5 / 1e4:+.1f}만")
    if len(seen) >= 12:
        break
print("===== 결과 =====\n" + "\n".join(out))
