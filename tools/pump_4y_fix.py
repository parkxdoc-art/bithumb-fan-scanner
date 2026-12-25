"""12/25: 🚀 급등주 4년 거꾸로 검사에서 나온 후보를 실제 백테스트(2칸 · 그때 60위)로 확인
① 코인이 자기 20일선보다 +10% 넘게 위면 안 삼 (지금 '일봉 과열' 기준 15% → 10%) ② 아침 6~10시 신호 안 삼 · 근처 값도 같이"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import pump  # noqa: E402

B = pump.BT_VARIANTS[0]
nm, rule, sl, tp, tr, mh, ch, cp, mo, op = B


def V(name, ov=None, sk=None):
    o = dict(op)
    if ov is not None:
        o["fmax"] = dict(o.get("fmax", {}), **{"일봉EMA20거리%": ov})
    if sk:
        o["skipH"] = sk
    return (name, rule, sl, tp, tr, mh, ch, cp, mo, o)


VS = [V("최종 (지금 · 과열 15%)")]
VS += [V(f"과열 {x}%", ov=x) for x in (8, 10, 12)]
VS += [V(f"{a}~{b}시 신호 안 삼", sk=(a, b)) for a, b in ((6, 9), (6, 10), (6, 11))]
VS += [V(f"과열 {x}% + 6~10시 안 삼", ov=x, sk=(6, 10)) for x in (8, 10, 12)]
VS += [V("과열 10% + 6~9시 안 삼", ov=10, sk=(6, 9)), V("과열 10% + 6~11시 안 삼", ov=10, sk=(6, 11))]
pump.BT_VARIANTS = VS
fn, mk, _ = app.KINDS["pumpbt"]
t0 = time.time()
for days in (1460, 365):
    res = fn(mk({"days": days}), progress=lambda d, t, m: None)
    out = [f"[빗썸] 🚀 급등주 {days // 365}년 확인 (코인 {res['coins']}개 · 150만×2칸 · 4구간 = {'1년씩' if days > 400 else '3달씩'})"]
    for v in res["variants"]:
        out.append(f"{v['name']}: {v['trades']}번 · 승률 {v['winRate']:.0f}% · 총 {v['totalWon'] / 1e4:+.0f}만 · 최대낙폭 {v['maxDDWon'] / 1e4:.0f}만 · "
                   f"구간 {'/'.join(f'{q / 1e4:+.0f}' for q in v['quarters'])} · 큰5빼면 {v['noTop5'] / 1e4:+.0f}만 · 한 달 {v['perMonth']}번")
    print("===== 결과 =====\n" + "\n".join(out), flush=True)
print(f"({(time.time() - t0) / 60:.0f}분)")
