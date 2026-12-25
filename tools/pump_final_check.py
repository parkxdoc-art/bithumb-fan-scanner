"""12/25 저녁: 바꾼 급등주 최종(BT_VARIANTS[0])이 4년·1년에서 시험 때와 같은 숫자가 나오는지 확인"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import pump  # noqa: E402

pump.BT_VARIANTS = pump.BT_VARIANTS[:2]
fn, mk, _ = app.KINDS["pumpbt"]
out = []
for days in (1460, 365):
    res = fn(mk({"days": days}), progress=lambda d, t, m: None)
    for v in res["variants"]:
        out.append(f"{days // 365}년 · {v['name'][:40]}: {v['trades']}번 · 승률 {v['winRate']:.0f}% · 총 {v['totalWon'] / 1e4:+.0f}만 · 최대낙폭 {v['maxDDWon'] / 1e4:.0f}만 · "
                   f"구간 {'/'.join(f'{q / 1e4:+.0f}' for q in v['quarters'])}")
print("===== 결과 =====\n" + "\n".join(out))
