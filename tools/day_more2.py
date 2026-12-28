"""12/28 엉아: 단타 매매 횟수 늘리기 + 승률 올리기 — 조건을 하나씩 풀거나 더해서 같은 백테스트(1년)로 비교
통과: 3달씩 4구간 모두 + · 큰 수익 5번 빼도 + · 30번↑"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402

t0 = time.time()
fn, mk, _ = app.KINDS["bt"]
DIP = dict(dipLook=24, dipMin=0.382)
EV = dict(hourTo=23, minRange24=2.0)
V = [("⭐ 지금 단타 규칙", {}),
     ("① 저녁 7~11시 + 폭 2%", EV),
     ("② ① + 주말", dict(EV, weekendOff=False)),
     ("③ ① + 비트 0.5%", dict(EV, minBtcGap=0.5)),
     ("④ ① + 코인 100개", dict(EV, topN=100)),
     ("⑤ ① + 주말 + 비트 0.5%", dict(EV, weekendOff=False, minBtcGap=0.5))]
out = ["[빗썸] 단타 합친 조건 확인 (1년 · 한 번 50만 · 통과: 4구간 모두 + · 큰 수익 5번 빼도 + · 30번↑)",
       "규칙 | 매매 | 승률 | 총 손익 | 최대 손실 구간 | 3달씩 4구간 | 큰 수익 5번 빼면"]
m = lambda w: f"{w / 10000:+.1f}만"
for name, ov in V:
    try:
        r = fn(mk(ov), progress=lambda d, t, mm: None)
        x = r["exitCompare"][0]
        ok = all(q > 0 for q in x["quarters"]) and x["noTop5"] > 0 and x["trades"] >= 30
        out.append(f"{'✅' if ok else '❌'} {name} | {x['trades']} | {x['winRate']:.0f}% | {m(x['totalWon'])} | -{abs(x['maxDDWon']) / 10000:.1f}만 | "
                   f"{' / '.join(m(q) for q in x['quarters'])} | {m(x['noTop5'])}")
    except Exception as e:
        out.append(f"⚠️ {name}: 오류 {str(e)[:80]}")
    print(out[-1], f"{(time.time() - t0) / 60:.0f}분", flush=True)
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
