"""12/26 엉아: 🚀 급등주 최종(12/25 밤)을 8년 데이터로 — 해마다 성적 · 특이점 찾기 (매매 기록도 남김)
주의: 미국 지표 날짜는 2025-12부터만 · 상장 폐지 코인 없음 · 빗썸 1시간봉이 있는 만큼만 (오래된 해는 코인 수가 적을 수 있음)"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import pump  # noqa: E402

pump.BT_VARIANTS = pump.BT_VARIANTS[:2]          # 최종 · 시장 분위기 없는 것
fn, mk, _ = app.KINDS["pumpbt"]
t0 = time.time()
last = [0]


def prog(d, t, m):
    if time.time() - last[0] > 300:
        last[0] = time.time()
        print(f"{d}/{t} {m} {int(time.time() - t0)}초", flush=True)


res = fn(mk({"days": 2920, "allTrades": True}), progress=prog)
k = int(res["params"]["capital"] // res["params"]["invest"])
out = [f"[빗썸] 🚀 급등주 8년 (코인 {res['coins']}개 · 150만×2칸) · {res.get('poolNote', '')[:80]}"]
for vi, v in enumerate(res["variants"]):
    ts = pump.dt.cap_open(res["allTrades"][vi], k)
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
    if vi == 0:
        for t in ts:
            print("TRADE " + json.dumps(dict(t=t["entryTime"], x=t["exitTime"], m=t["market"], p=round(t["pct"], 2), w=round(t["won"]), why=t["why"],
                                             a7=t.get("alt7"), h7=t.get("hot7")), ensure_ascii=False))
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
