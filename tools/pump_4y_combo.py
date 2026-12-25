"""12/25 2차: 🚀 급등주 과열 10% + ♻️ 재매수 + 3시간 등락 조합 확인 — 하나씩만 바꿔서 4년 · 1년 둘 다 확인"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import pump  # noqa: E402

B = pump.BT_VARIANTS[0]
nm, rule, sl, tp, tr, mh, ch, cp, mo, op = B
base = dict(op, fmax=dict(op.get("fmax", {}), **{"일봉EMA20거리%": 10}))


def V(name, sl_=sl, tp_=tp, ch_=ch, cp_=cp, fmax=None, fmin=None, **o):
    d = dict(base, **o)
    if fmax:
        d["fmax"] = dict(d["fmax"], **fmax)
    if fmin:
        d["fmin"] = dict(d.get("fmin", {}), **fmin)
    return (name, rule, sl_, tp_, tr, mh, ch_, cp_, mo, d)


RB = dict(stop=5, at=10, wait=6, stop2=5, btc=True)
VS = [V("과열 10% (기준)"), V("♻️ 재매수", rebuy=RB),
      V("3시간 +0.5% 이상만", fmin={"3시간 등락%": 0.5}), V("3시간 +1% 이상만", fmin={"3시간 등락%": 1}),
      V("3시간 +1.5% 이상만", fmin={"3시간 등락%": 1.5}), V("3시간 +2% 이상만", fmin={"3시간 등락%": 2}),
      V("♻️ + 3시간 +1%↑", fmin={"3시간 등락%": 1}, rebuy=RB),
      V("♻️ + 3시간 +0.5%↑", fmin={"3시간 등락%": 0.5}, rebuy=RB),
      V("♻️ + EMA20-50 3%↑ 안 삼", fmax={"EMA20-50거리%": 3}, rebuy=RB),
      V("♻️ + 7일 +20%↑ 안 삼", fmax={"7일등락%": 20}, rebuy=RB),
      V("♻️ + 3시간 +1%↑ + EMA20-50 3%↑ 안 삼", fmin={"3시간 등락%": 1}, fmax={"EMA20-50거리%": 3}, rebuy=RB),
      V("♻️ + 3시간 +1%↑ + 7일 +20%↑ 안 삼", fmin={"3시간 등락%": 1}, fmax={"7일등락%": 20}, rebuy=RB),
      V("♻️ 과열 9% + 3시간 +1%↑", fmin={"3시간 등락%": 1}, fmax={"일봉EMA20거리%": 9}, rebuy=RB),
      V("♻️ 과열 11% + 3시간 +1%↑", fmin={"3시간 등락%": 1}, fmax={"일봉EMA20거리%": 11}, rebuy=RB)]
pump.BT_VARIANTS = VS
fn, mk, _ = app.KINDS["pumpbt"]
t0 = time.time()
R = {}
for days in (1460, 365):
    res = fn(mk({"days": days}), progress=lambda d, t, m: None)
    for v in res["variants"]:
        R.setdefault(v["name"], {})[days] = v
out = ["[빗썸] 🚀 급등주 4년 · 1년 (150만×2칸) — 4년: 총/해마다/최대낙폭/큰5빼면 · 1년: 총/승률"]
for name, d in R.items():
    a, b = d[1460], d[365]
    out.append(f"{name}: 4년 {a['trades']}번 승률 {a['winRate']:.0f}% {a['totalWon'] / 1e4:+.0f}만 ({'/'.join(f'{q / 1e4:+.0f}' for q in a['quarters'])}) DD {a['maxDDWon'] / 1e4:.0f} T5 {a['noTop5'] / 1e4:+.0f}"
               f" | 1년 {b['trades']}번 {b['winRate']:.0f}% {b['totalWon'] / 1e4:+.0f}만 ({'/'.join(f'{q / 1e4:+.0f}' for q in b['quarters'])})")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
