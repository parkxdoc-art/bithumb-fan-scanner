"""12/25 엉아(리추얼): 🚀 급등주가 '한 번 크게 튄 뒤 횡보하는 자리'에서 신호를 많이 주는 것 같다 → 거꾸로 검사
실전 규칙 백테스트(1년) 매매마다, 신호 봉 기준으로 '이미 튀었나'를 재는 특징을 붙여서 칸별 승률·수익 + 앞/뒤 반년 확인"""
import os
import sys
import time
from bisect import bisect_right

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import daytrade as dt  # noqa: E402

t0 = time.time()
fn, mk, _ = app.KINDS["pumpbt"]
res = fn(mk({}), progress=lambda d, t, m: None)
P = res["trades"]
print(f"급등주 {len(P)}번 · {(time.time() - t0) / 60:.0f}분", flush=True)
T = []
cache = {}
for x in P:
    m = x["market"]
    if m not in cache:
        cache[m] = dt.fetch(m, 60, 24 * 400 + 200)
    cs = cache[m]
    idx = {c["t"]: k for k, c in enumerate(cs)}
    i = idx.get(x["signalTime"])
    if i is None or i < 72:
        continue
    c = cs[i]["c"]
    h24 = max(y["h"] for y in cs[i - 23:i + 1])
    h72 = max(y["h"] for y in cs[i - 71:i + 1])
    l72 = min(y["l"] for y in cs[i - 71:i + 1])
    wick = max((y["h"] - max(y["o"], y["c"])) / max(y["o"], y["c"]) * 100 for y in cs[i - 23:i + 1])
    big = max((y["c"] / y["o"] - 1) * 100 for y in cs[i - 23:i + 1])
    kmax = max(range(i - 23, i + 1), key=lambda k: cs[k]["h"])
    rng6 = (max(y["h"] for y in cs[i - 5:i + 1]) / min(y["l"] for y in cs[i - 5:i + 1]) - 1) * 100
    T.append(dict(t=x["entryTime"], m=m, pct=x["pct"], won=x["won"], why=x["why"], f={
        "24h 고점 대비 %": (c / h24 - 1) * 100,
        "72h 고점 대비 %": (c / h72 - 1) * 100,
        "72h 저점에서 오른 %": (c / l72 - 1) * 100,
        "24h 안 최대 윗꼬리 %": wick,
        "24h 안 최대 1시간 양봉 %": big,
        "24h 고점 뒤 지난 시간": i - kmax,
        "최근 6시간 폭 %(횡보)": rng6,
    }))
T.sort(key=lambda x: x["t"])
half = T[len(T) // 2]["t"]
A, B = [x for x in T if x["t"] < half], [x for x in T if x["t"] >= half]


def st_(xs):
    if not xs:
        return "0번"
    ws = [x["pct"] for x in xs]
    return f"{len(ws)}번 승률 {sum(w > 0 for w in ws) / len(ws) * 100:.0f}% 평균 {sum(ws) / len(ws):+.2f}% 합 {sum(x['won'] for x in xs) / 1e4:+.0f}만"


out = [f"[빗썸] 🚀 급등주 '이미 튄 뒤' 거꾸로 검사 · 전체 {st_(T)} (앞 {st_(A)} / 뒤 {st_(B)})", "특징별 4칸 (적은 값→큰 값) · 승률 / 평균 %"]
for k in T[0]["f"]:
    vals = sorted(x["f"][k] for x in T)
    cut = [vals[len(vals) * q // 4] for q in (1, 2, 3)]
    bins = [[] for _ in range(4)]
    for x in T:
        bins[bisect_right(cut, x["f"][k])].append(x)
    row = []
    for q, b in enumerate(bins):
        lo_ = f"{vals[0]:.3g}" if q == 0 else f"{cut[q - 1]:.3g}"
        hi_ = f"{vals[-1]:.3g}" if q == 3 else f"{cut[q]:.3g}"
        ws = [x["pct"] for x in b]
        a_ = [x["pct"] for x in b if x["t"] < half]
        b_ = [x["pct"] for x in b if x["t"] >= half]
        row.append(f"[{lo_}~{hi_}] {sum(w > 0 for w in ws) / max(len(ws), 1) * 100:.0f}% {sum(ws) / max(len(ws), 1):+.2f} (앞{sum(a_):+.0f}/뒤{sum(b_):+.0f})")
    out.append(f"· {k}: " + " | ".join(row))
for x in T:
    print("TRADE", x["t"], x["m"], round(x["pct"], 2), round(x["won"]), " ".join(f"{v:.2f}" for v in x["f"].values()))
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
