"""12/25 엉아: 🚀 급등주를 '좀 더 떨어지면' 사기 — 지정가를 신호 종가 -2%(지금)보다 깊게 · 기다리는 시간도 바꿔 보기 (1년 실전 규칙)"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import pump  # noqa: E402

B0 = pump.BT_VARIANTS[0]
V = []
for buf in (-2, -3, -4, -5, -6, -8):
    for wait in (3, 6, 12):
        V.append((f"지정가 {buf}% · {wait}시간 기다림",) + tuple(B0[1:-1]) + (dict(B0[-1], buf=buf, wait=wait),))
pump.BT_VARIANTS = V
fn, mk, _ = app.KINDS["pumpbt"]
t0 = time.time()
res = fn(mk({}), progress=lambda d, t, m: None)
out = ["[빗썸] 🚀 급등주 지정가 깊이 · 기다리는 시간 (1년 · 실전 규칙 · 150만×2칸 기준 원 단위)"]
for v in res["variants"]:
    out.append(f"{v['name']}: {v['trades']}번 (안 채워짐 {v['misses']}) · 승률 {v['winRate']:.0f}% · 총 {v['totalWon'] / 1e4:+.0f}만 · 앞/뒤 {v['firstWon'] / 1e4:+.0f}/{v['secondWon'] / 1e4:+.0f}만 · "
               f"최대낙폭 {v['maxDDWon'] / 1e4:.0f}만 · 4구간 {'/'.join(f'{q / 1e4:+.0f}' for q in v['quarters'])} · 큰5빼면 {v['noTop5'] / 1e4:+.0f}만")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
