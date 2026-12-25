"""12/25 엉아: 🚀 빗썸 급등주 최종 + ♻️ 재매수를 1년이 아니라 4년 데이터로 (실전 규칙 · 그때그때 거래대금 상위 60위)
주의: 미국 지표 발표 날짜는 2025-12부터만 들어 있어서 그 전에는 '발표 전후 안 삼' 규칙이 빠짐 · 상장 폐지 코인은 봉이 없어 빠짐"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import pump  # noqa: E402

B = pump.BT_VARIANTS[0]
nm, rule, sl, tp, tr, mh, ch, cp, mo, op = B
VS = [("최종 (지정가 -2% · 6시간)", rule, sl, tp, tr, mh, ch, cp, mo, op),
      ("12/21 (지정가 3시간)", rule, sl, tp, tr, mh, ch, cp, mo, dict(op, wait=3)),
      ("♻️ 최종 + 손절 뒤 -10% 6시간 안 재매수", rule, sl, tp, tr, mh, ch, cp, mo, dict(op, rebuy=dict(stop=5, at=10, wait=6, stop2=5, btc=True))),
      ("♻️ 최종 + 손절 뒤 -8% 6시간 안 재매수", rule, sl, tp, tr, mh, ch, cp, mo, dict(op, rebuy=dict(stop=5, at=8, wait=6, stop2=5, btc=True))),
      ("♻️ 최종 + 손절 뒤 -12% 12시간 안 재매수", rule, sl, tp, tr, mh, ch, cp, mo, dict(op, rebuy=dict(stop=5, at=12, wait=12, stop2=5, btc=True)))]
pump.BT_VARIANTS = VS
fn, mk, _ = app.KINDS["pumpbt"]
t0 = time.time()
last = [0]


def prog(d, t, m):
    if time.time() - last[0] > 120:
        last[0] = time.time()
        print(f"{d}/{t} {m} {int(time.time() - t0)}초", flush=True)


res = fn(mk({"days": 1460}), progress=prog)
out = [f"[빗썸] 🚀 급등주 4년 (코인 {res['coins']}개 · {res.get('poolNote', '')[:60]} · 150만×2칸)", "4구간 = 1년씩 (오래된 해 → 최근)"]
for v in res["variants"]:
    out.append(f"{v['name']}: {v['trades']}번 · 승률 {v['winRate']:.0f}% · 총 {v['totalWon'] / 1e4:+.0f}만 · 앞 2년/뒤 2년 {v['firstWon'] / 1e4:+.0f}/{v['secondWon'] / 1e4:+.0f}만 · "
               f"최대낙폭 {v['maxDDWon'] / 1e4:.0f}만 · 해마다 {'/'.join(f'{q / 1e4:+.0f}' for q in v['quarters'])} · 큰5빼면 {v['noTop5'] / 1e4:+.0f}만 · 한 달 {v['perMonth']}번")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
