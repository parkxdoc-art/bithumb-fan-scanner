"""12/25 엉아: 🚀 급등주 — 시장 분위기가 나쁠 때 신호 자체를 안 내기 (4년 · 1년 · 라이브와 같은 정의: 그 시각 거래대금 상위 60 코인)
alt7 = 그 60개의 7일 평균 등락이 이 값 아래면 안 삼 · hot7 = 최근 7일(6시간마다) 24h +10%↑ 코인 수 평균이 이 값 이상이면 안 삼(과열 장)"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import pump  # noqa: E402

B = pump.BT_VARIANTS[0]
nm, rule, sl, tp, tr, mh, ch, cp, mo, op = B
VS = [("새 최종",) + B[1:]]
for a7 in (-7, -5, None):
    for h7 in (5, 6, 7):
        VS.append((f"60개 · 알트7일 {a7 if a7 is not None else '-'} · 급등7일 {h7}", rule, sl, tp, tr, mh, ch, cp, mo, dict(op, mkt={k: v for k, v in (("alt7", a7), ("hot7", h7)) if v is not None})))
for a7 in (-9, -7, -5, None):
    for h7 in (8, 10, 12, None):
        if a7 is None and h7 is None:
            continue
        VS.append((f"전체 · 알트7일 {a7 if a7 is not None else '-'} · 급등7일 {h7 if h7 is not None else '-'}", rule, sl, tp, tr, mh, ch, cp, mo,
                   dict(op, mkt={k: v for k, v in (("alt7", a7), ("hot7", h7), ("n", 999)) if v is not None})))
pump.BT_VARIANTS = VS
fn, mk, _ = app.KINDS["pumpbt"]
t0 = time.time()
R = {}
for days in (1460, 365):
    res = fn(mk({"days": days}), progress=lambda d, t, m: None)
    for v in res["variants"]:
        R.setdefault(v["name"], {})[days] = v
out = ["[빗썸] 🚀 급등주 시장 분위기 조건 (150만×2칸) — 4년: 번 · 승률 · 총 (해마다) 최대낙폭 큰5빼면 | 1년: 총 (3달씩) 최대낙폭"]
for name, d in R.items():
    a, b = d[1460], d[365]
    out.append(f"{name}: 4년 {a['trades']}번 {a['winRate']:.0f}% {a['totalWon'] / 1e4:+.0f}만 ({'/'.join(f'{q / 1e4:+.0f}' for q in a['quarters'])}) DD {a['maxDDWon'] / 1e4:.0f} T5 {a['noTop5'] / 1e4:+.0f}"
               f" | 1년 {b['trades']}번 {b['winRate']:.0f}% {b['totalWon'] / 1e4:+.0f}만 ({'/'.join(f'{q / 1e4:+.0f}' for q in b['quarters'])}) DD {b['maxDDWon'] / 1e4:.0f}")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
