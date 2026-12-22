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
    v("자기 전 정리: 23시(22시 봉 마감)에 들고 있으면 팖", night=22),
    v("자기 전 정리: 24시", night=23),
    v("자기 전 정리: 새벽 1시", night=0),
]
os.environ["BT_KIND"] = "pumpbt"
runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_bt.py"), run_name="__main__")
