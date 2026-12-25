"""12/25 엉아: 🚀 빗썸 급등주 새 최종(지정가 -2% · 6시간)에서 하나씩만 바꿔 보기 — 더 좋아지는 게 있나 (1년 · 실전 규칙)"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import pump  # noqa: E402

B = pump.BT_VARIANTS[0]          # (이름, rule, 손절, 익절, trail, 최대시간, 확인시간, 확인%, morning, opt)
nm, rule, sl, tp, tr, mh, ch, cp, mo, op = B


def V(name, sl_=sl, tp_=tp, mh_=mh, ch_=ch, cp_=cp, **o):
    return (name, rule, sl_, tp_, tr, mh_, ch_, cp_, mo, dict(op, **o))


VS = [V("지금 (-2% · 6시간 · 손절 -5% · 익절 +15% · 12시간 +3% · 3일)")]
VS += [V(f"지정가 {b}%", buf=b) for b in (-1, -1.5, -2.5)]
VS += [V(f"손절 -{s}%", sl_=s) for s in (4, 6, 7)]
VS += [V(f"익절 +{t}%", tp_=t) for t in (12, 18, 20, 25)]
VS += [V(f"힘없음 확인 {h}시간 +{p}%", ch_=h, cp_=p) for h, p in ((8, 3), (16, 3), (24, 3), (12, 2), (12, 4), (12, 5))]
VS += [V(f"최대 {h}시간 들고 있기", mh_=h) for h in (48, 96, 120)]
VS += [V("♻️ 손절 뒤 -10% 6시간 안 재매수", rebuy=dict(stop=5, at=10, wait=6, stop2=5, btc=True)),
       V("♻️ 손절 뒤 -8% 6시간 안 재매수", rebuy=dict(stop=5, at=8, wait=6, stop2=5, btc=True)),
       V("♻️ 손절 뒤 -12% 12시간 안 재매수", rebuy=dict(stop=5, at=12, wait=12, stop2=5, btc=True))]
pump.BT_VARIANTS = VS
fn, mk, _ = app.KINDS["pumpbt"]
t0 = time.time()
res = fn(mk({}), progress=lambda d, t, m: None)
out = ["[빗썸] 🚀 급등주 하나씩 바꿔 보기 (1년 · 150만×2칸)"]
for v in res["variants"]:
    out.append(f"{v['name']}: {v['trades']}번 · 승률 {v['winRate']:.0f}% · 총 {v['totalWon'] / 1e4:+.0f}만 · 앞/뒤 {v['firstWon'] / 1e4:+.0f}/{v['secondWon'] / 1e4:+.0f}만 · "
               f"최대낙폭 {v['maxDDWon'] / 1e4:.0f}만 · 4구간 {'/'.join(f'{q / 1e4:+.0f}' for q in v['quarters'])} · 큰5빼면 {v['noTop5'] / 1e4:+.0f}만")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
