"""12/25 밤 2차(비트 과열 근처 값): 🚀 급등주 '새 최종 + 시장 분위기(알트7일 -7 · 과열 6)'에서 하나씩 더 다듬기 (4년 · 1년)"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import pump  # noqa: E402

B = pump.BT_VARIANTS[0]
nm, rule, sl, tp, tr, mh, ch, cp, mo, op = B
base = dict(op, mkt=dict(alt7=-7, hot7=6))
RB = op["rebuy"]


def V(name, tp_=tp, ch_=ch, cp_=cp, fmax=None, fmin=None, **o):
    d = dict(base, **o)
    if fmax:
        d["fmax"] = dict(d["fmax"], **fmax)
    if fmin:
        d["fmin"] = dict(d["fmin"], **fmin)
    return (name, rule, sl, tp_, tr, mh, ch_, cp_, mo, d)


VS = [V("기준 (새 최종 + 시장 분위기)")]
VS += [V(f"비트 50일선 +{x}%↑ 안 삼", fmax={"비트코인50일선거리%": x}) for x in (6, 7, 8, 9, 10, 12, 15)]
VS += [V(f"알트7일 -6 + 비트 50일선 +{x}%↑ 안 삼", fmax={"비트코인50일선거리%": x}, mkt=dict(alt7=-6, hot7=6)) for x in (7, 8, 10)]
pump.BT_VARIANTS = VS
fn, mk, _ = app.KINDS["pumpbt"]
t0 = time.time()
R = {}
for days in (1460, 365):
    res = fn(mk({"days": days}), progress=lambda d, t, m: None)
    for v in res["variants"]:
        R.setdefault(v["name"], {})[days] = v
out = ["[빗썸] 🚀 급등주 다듬기 (150만×2칸)"]
for name, d in R.items():
    a, b = d[1460], d[365]
    out.append(f"{name}: 4년 {a['trades']}번 {a['winRate']:.0f}% {a['totalWon'] / 1e4:+.0f}만 ({'/'.join(f'{q / 1e4:+.0f}' for q in a['quarters'])}) DD {a['maxDDWon'] / 1e4:.0f} T5 {a['noTop5'] / 1e4:+.0f}"
               f" | 1년 {b['trades']}번 {b['winRate']:.0f}% {b['totalWon'] / 1e4:+.0f}만 ({'/'.join(f'{q / 1e4:+.0f}' for q in b['quarters'])}) DD {b['maxDDWon'] / 1e4:.0f}")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
