"""12/25: 🚀 급등주 4년에서 손해 본 해(2023~2025)를 거를 '시장 흐름' 조건 찾기 — 비트코인 20일선·50일선 위일 때만 사기 등 (4년 · 1년씩 4구간)"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import pump  # noqa: E402

B = pump.BT_VARIANTS[0]
nm, rule, sl, tp, tr, mh, ch, cp, mo, op = B


def V(name, rule_=rule, **fm):
    return (name, rule_, sl, tp, tr, mh, ch, cp, mo, dict(op, fmin=dict(op["fmin"], **fm)))


VS = [V("최종 (지금)"),
      V("비트 20일선 위", **{"비트코인20일선거리%": 0}),
      V("비트 50일선 위", **{"비트코인50일선거리%": 0}),
      V("비트 20일선·50일선 둘 다 위", **{"비트코인20일선거리%": 0, "비트코인50일선거리%": 0}),
      V("비트 20일선 +3% 위", **{"비트코인20일선거리%": 3}),
      V("비트 1시간 EMA 위 + 20일선 위", rule_="core_btc", **{"비트코인20일선거리%": 0}),
      V("비트 24h 0% 이상 + 20일선 위", **{"비트코인24h등락%": 0, "비트코인20일선거리%": 0})]
pump.BT_VARIANTS = VS
fn, mk, _ = app.KINDS["pumpbt"]
t0 = time.time()
res = fn(mk({"days": 1460}), progress=lambda d, t, m: None)
out = [f"[빗썸] 🚀 급등주 4년 · 시장 흐름 조건 (코인 {res['coins']}개 · 150만×2칸 · 해마다 = 오래된 해→최근)"]
for v in res["variants"]:
    out.append(f"{v['name']}: {v['trades']}번 · 승률 {v['winRate']:.0f}% · 총 {v['totalWon'] / 1e4:+.0f}만 · 최대낙폭 {v['maxDDWon'] / 1e4:.0f}만 · "
               f"해마다 {'/'.join(f'{q / 1e4:+.0f}' for q in v['quarters'])} · 큰5빼면 {v['noTop5'] / 1e4:+.0f}만 · 한 달 {v['perMonth']}번")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
