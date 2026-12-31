"""12/31 엉아: 단타 신호 늘리기 — 0~24시 · 상위 100 · 둘 다 (지금 6~23시 · 상위 60) — 1·2·3년"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import json  # noqa: E402

_b = json.loads(os.environ.get("BT_BODY") or "{}")      # 12/31: 나눠서 동시에 돌리기 {"only": 설정 번호, "days": 기간}

t0 = time.time()
fn, mk, _ = app.KINDS["bt"]
OLD = dict(hourTo=19, minRange24=4.0)
out = ["[빗썸] 단타 길게 확인 (한 번 50만 · 통과: 4구간 모두 + · 큰 수익 5번 빼도 + · 30번↑)",
       "기간 · 규칙 | 매매 | 승률 | 총 손익 | 최대 손실 구간 | 4구간 | 큰 수익 5번 빼면 | 체결 나쁘면"]
m = lambda w: f"{w / 10000:+.1f}만"
SETS = (("⭐ 지금 (6~23시 · 상위 60)", {}), ("0~24시", dict(hourFrom=0, hourTo=24)),
        ("상위 100", dict(topN=100)), ("0~24시 + 상위 100", dict(hourFrom=0, hourTo=24, topN=100)))
for days in ([_b["days"]] if _b.get("days") else (365, 730, 1095)):
    for si, (name, ov) in enumerate(SETS):
        if "only" in _b and si != _b["only"]:
            continue
        try:
            r = fn(mk(dict(ov, days=days)), progress=lambda d, t, mm: None)
            x = r["exitCompare"][0]
            ok = all(q > 0 for q in x["quarters"]) and x["noTop5"] > 0 and x["trades"] >= 30
            out.append(f"{'✅' if ok else '❌'} {days // 365}년 · {name} | {x['trades']} | {x['winRate']:.0f}% | {m(x['totalWon'])} | -{abs(x['maxDDWon']) / 10000:.1f}만 | "
                       f"{' / '.join(m(q) for q in x['quarters'])} | {m(x['noTop5'])} | {m(x['stressWon'])} · 코인 {r.get('coins')}")
        except Exception as e:
            out.append(f"⚠️ {days}일 {name}: {str(e)[:80]}")
        print(out[-1], f"{(time.time() - t0) / 60:.0f}분", flush=True)
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
