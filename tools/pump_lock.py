"""12/25 엉아: 🚀 급등주 '지키기'를 더 일찍 (지금 +7% 찍으면 +3% 지키기) → +4→+1, +5→+2, +5→+3, +6→+3 … · 지정가 3시간/6시간 (1년 실전 규칙)"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import pump  # noqa: E402

B0 = pump.BT_VARIANTS[0]
V = []
for wait in (3, 6):
    for lk in ((7, 3), (4, 1), (5, 2), (5, 3), (6, 2), (6, 3), (8, 4)):
        V.append((f"기다림 {wait}시간 · +{lk[0]}% 찍으면 +{lk[1]}% 지키기",) + tuple(B0[1:-1]) + (dict(B0[-1], wait=wait, lock=lk),))
pump.BT_VARIANTS = V
fn, mk, _ = app.KINDS["pumpbt"]
t0 = time.time()
res = fn(mk({}), progress=lambda d, t, m: None)
out = ["[빗썸] 🚀 급등주 지키기 일찍 (1년 · 실전 규칙 · 150만×2칸)"]
for v in res["variants"]:
    out.append(f"{v['name']}: {v['trades']}번 · 승률 {v['winRate']:.0f}% · 총 {v['totalWon'] / 1e4:+.0f}만 · 앞/뒤 {v['firstWon'] / 1e4:+.0f}/{v['secondWon'] / 1e4:+.0f}만 · "
               f"최대낙폭 {v['maxDDWon'] / 1e4:.0f}만 · 4구간 {'/'.join(f'{q / 1e4:+.0f}' for q in v['quarters'])} · 큰5빼면 {v['noTop5'] / 1e4:+.0f}만")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
