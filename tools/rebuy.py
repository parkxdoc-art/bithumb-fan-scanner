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
    v("H. -5% 손절 → 24시간 안에 산 값 -10% 오면 재매수 (재매수 손절 -5%)", rebuy=dict(stop=5, at=10, wait=24)),
    v("I. H인데 48시간 안", rebuy=dict(stop=5, at=10, wait=48)),
    v("J. H인데 6시간 안", rebuy=dict(stop=5, at=10, wait=6)),
    v("K. H인데 재매수 손절 -7%", rebuy=dict(stop=5, at=10, wait=24, stop2=7)),
    v("L. -5% 손절 → -8% 재매수", rebuy=dict(stop=5, at=8, wait=24)),
    v("M. -5% 손절 → -12% 재매수", rebuy=dict(stop=5, at=12, wait=24)),
    v("N. -5% 손절 → -15% 재매수", rebuy=dict(stop=5, at=15, wait=48)),
]
os.environ["BT_KIND"] = "pumpbt"
runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_bt.py"), run_name="__main__")
