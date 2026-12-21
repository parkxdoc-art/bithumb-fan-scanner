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
    v("J. -5% 손절 → 6시간 안 -10% 재매수", rebuy=dict(stop=5, at=10, wait=6)),
    v("J+B. J인데 비트 24시간 -2% 이하면 재매수 안 함", rebuy=dict(stop=5, at=10, wait=6, btc=True)),
    v("H+B. 24시간 안 -10% 재매수 + 비트 조건", rebuy=dict(stop=5, at=10, wait=24, btc=True)),
    v("L+B. 6시간 안 -8% 재매수 + 비트 조건", rebuy=dict(stop=5, at=8, wait=6, btc=True)),
    v("M+B. 6시간 안 -12% 재매수 + 비트 조건", rebuy=dict(stop=5, at=12, wait=6, btc=True)),
]
os.environ["BT_KIND"] = "pumpbt"
runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_bt.py"), run_name="__main__")
