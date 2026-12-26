"""12/26 2차: 🚀 급등주 8년 — 시장 분위기 조건별 (2020~2021 상승장에서 너무 많이 막혔나) — 해마다 성적 · 특이점 찾기 (매매 기록도 남김)
주의: 미국 지표 날짜는 2025-12부터만 · 상장 폐지 코인 없음 · 빗썸 1시간봉이 있는 만큼만 (오래된 해는 코인 수가 적을 수 있음)"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import pump  # noqa: E402

B = pump.BT_VARIANTS[0]
nm, rule, sl, tp, tr, mh, ch, cp, mo, op = B


def V(name, mkt="same", fmax=None):
    d = dict(op)
    if mkt != "same":
        d["mkt"] = mkt
    if fmax is not None:
        d["fmax"] = fmax
    return (name, rule, sl, tp, tr, mh, ch, cp, mo, d)


FM = op["fmax"]
NOB = {k: v for k, v in FM.items() if k != "비트코인50일선거리%"}
pump.BT_VARIANTS = [V("최종"), V("과열 장 8개", mkt=dict(alt7=-6, hot7=8)), V("과열 장 10개", mkt=dict(alt7=-6, hot7=10)),
                    V("과열 장 조건 없음", mkt=dict(alt7=-6)), V("알트7일 조건 없음", mkt=dict(hot7=6)),
                    V("비트 50일선 조건 없음", fmax=NOB), V("시장 분위기 3개 다 없음", mkt=None, fmax=NOB),
                    V("+ 비트 20일선 아래면 안 삼", fmax=FM) if False else V("과열 장 8개 + 비트 50일선 조건 없음", mkt=dict(alt7=-6, hot7=8), fmax=NOB)]
fn, mk, _ = app.KINDS["pumpbt"]
t0 = time.time()
last = [0]


def prog(d, t, m):
    if time.time() - last[0] > 300:
        last[0] = time.time()
        print(f"{d}/{t} {m} {int(time.time() - t0)}초", flush=True)


res = pump.backtest({"days": 2920, "allTrades": True}, progress=prog)
k = int(res["params"]["capital"] // res["params"]["invest"])
out = [f"[빗썸] 🚀 급등주 8년 (코인 {res['coins']}개 · 150만×2칸) · {res.get('poolNote', '')[:80]}"]
for vi, v in enumerate(res["variants"]):
    ts = res["allTrades"][vi]
    yrs = {}
    for t in ts:
        y = t["entryTime"][:4]
        a = yrs.setdefault(y, [0, 0, 0])
        a[0] += 1
        a[1] += t["won"] > 0
        a[2] += t["won"]
    eq = pk = dd = 0
    for t in sorted(ts, key=lambda t: t["exitTime"]):
        eq += t["won"]
        pk = max(pk, eq)
        dd = min(dd, eq - pk)
    out.append(f"{v['name'][:50]}: {len(ts)}번 · 승률 {sum(t['won'] > 0 for t in ts) / max(len(ts), 1) * 100:.0f}% · 총 {sum(t['won'] for t in ts) / 1e4:+.0f}만 · 최대낙폭 {dd / 1e4:.0f}만")
    out.append("   해마다: " + " · ".join(f"{y} {a[0]}번 {a[1] / max(a[0], 1) * 100:.0f}% {a[2] / 1e4:+.0f}만" for y, a in sorted(yrs.items())))
    if vi == 99:
        for t in ts:
            print("TRADE " + json.dumps(dict(t=t["entryTime"], x=t["exitTime"], m=t["market"], p=round(t["pct"], 2), w=round(t["won"]), why=t["why"],
                                             a7=t.get("alt7"), h7=t.get("hot7")), ensure_ascii=False))
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
