"""12/21 시험: 급등주 손절 -5% 대신 -3%에서 손절하고, -5%까지 더 떨어지면 다시 사기 (최종본 기준 비교)"""
import os
import runpy
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pump  # noqa: E402

base = pump.BT_VARIANTS[0]
nm, rule, sp, tg, trl, mh, ch, cp, mo, opt = base


def v(name, **o):
    return (name, rule, sp, tg, trl, mh, ch, cp, mo, dict(opt, **o))


pump.BT_VARIANTS = [
    base,
    v("A. -3% 손절만 (재매수 없음)", rebuy=dict(stop=3)),
    v("B. -3% 손절 → 24시간 안에 산 값 -5% 오면 재매수 (재매수 손절 -5%)", rebuy=dict(stop=3, at=5, wait=24)),
    v("C. B인데 6시간 안에만 재매수", rebuy=dict(stop=3, at=5, wait=6)),
    v("D. B인데 재매수 손절 -3%", rebuy=dict(stop=3, at=5, wait=24, stop2=3)),
    v("E. -3% 손절 → -6% 재매수 (24시간)", rebuy=dict(stop=3, at=6, wait=24)),
    v("F. -4% 손절 → -7% 재매수 (24시간)", rebuy=dict(stop=4, at=7, wait=24)),
    v("G. -3% 손절 → -8% 재매수 (24시간)", rebuy=dict(stop=3, at=8, wait=24)),
]
os.environ["BT_KIND"] = "pumpbt"
runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_bt.py"), run_name="__main__")
