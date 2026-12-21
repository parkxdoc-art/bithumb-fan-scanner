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
    v("실전처럼: 손절·+3% 지키기를 그 시간 끝(정각 3분)에 팔면", late=True),
]
os.environ["BT_KIND"] = "pumpbt"
runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_bt.py"), run_name="__main__")
