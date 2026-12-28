"""12/28 엉아: 단타 + '신호 전에 한 번 눌렸어야 삼' (피보 되돌림 깊이) — 지금 규칙과 같은 백테스트로 나란히 비교"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402

t0 = time.time()
fn, mk, _ = app.KINDS["bt"]
V = [("⭐ 지금 단타 규칙", {}),
     ("24봉 · 0.382 이상 눌렸어야", dict(dipLook=24, dipMin=0.382)),
     ("24봉 · 0.5 이상", dict(dipLook=24, dipMin=0.5)),
     ("24봉 · 0.382~0.786만", dict(dipLook=24, dipMin=0.382, dipMax=0.786)),
     ("24봉 · 0.236 이상", dict(dipLook=24, dipMin=0.236)),
     ("48봉 · 0.382 이상", dict(dipLook=48, dipMin=0.382)),
     ("12봉 · 0.382 이상", dict(dipLook=12, dipMin=0.382))]
out = ["[빗썸] 단타 + 신호 전 눌림 조건 (1년 · 같은 백테스트) — 통과: 4구간 모두 + · 큰 수익 5번 빼도 + · 30번↑"]
out.append("규칙 | 매매 | 승률 | 총 손익 | 최대 손실 구간 | 앞/뒤 | 3달씩 4구간 | 큰 수익 5번 빼면 | 체결 나쁘면")
m = lambda w: f"{w / 10000:+.1f}만"
for name, ov in V:
    r = fn(mk(ov), progress=lambda d, t, mm: None)
    x = r["exitCompare"][0]
    ok = all(q > 0 for q in x["quarters"]) and x["noTop5"] > 0 and x["trades"] >= 30
    out.append(f"{'✅' if ok else '❌'} {name} | {x['trades']} | {x['winRate']:.0f}% | {m(x['totalWon'])} | -{abs(x['maxDDWon']) / 10000:.1f}만 | "
               f"{m(x['firstWon'])}/{m(x['secondWon'])} | {' / '.join(m(q) for q in x['quarters'])} | {m(x['noTop5'])} | {m(x['stressWon'])}")
    print(out[-1], f"{(time.time() - t0) / 60:.0f}분", flush=True)
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
