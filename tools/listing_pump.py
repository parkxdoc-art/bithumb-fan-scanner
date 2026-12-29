"""12/29 엉아: 지난 1년 급등주(·단타) 자동매매가 '업비트 상장 공지로 튄 코인'을 산 적이 몇 번이고 결과는 어땠나
상장 공지 시각은 tools/listing.py 방식(업비트 첫 거래 전 빗썸 1분봉 첫 +3% 튄 시각, 추정) · 공지 6시간 전 ~ 3일 뒤에 산 매매를 '상장 관련'으로"""
import os
import sys
import time
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app  # noqa: E402
import listing  # noqa: E402

t0 = time.time()
ns, rows, skip = listing.events()
EV = {}
for r in rows:
    EV.setdefault(f"KRW-{r['s']}", []).append(r["t"])
print("상장 공지(빗썸에 있던 코인)", len(rows), f"{(time.time() - t0) / 60:.0f}분", flush=True)


def run(kind):
    fn, mk, _ = app.KINDS[kind]
    return fn(mk({}), progress=lambda d, t, m: None)["trades"]


def tag(t):
    e = datetime.fromisoformat(t["entryTime"][:19])
    for nt in EV.get(t["market"], []):
        h = (e - nt).total_seconds() / 3600
        if -6 <= h <= 72:
            return h
    return None


avg = lambda xs: sum(xs) / len(xs) if xs else 0
out = [f"[빗썸] 자동매매가 상장 공지로 튄 코인을 샀을 때 (1년 · 상장 공지 {len(rows)}개 · 공지 시각은 추정)"]
for kind, name in (("pumpbt", "🚀 급등주"), ("bt", "⚡ 단타")):
    T = run(kind)
    L = [(t, tag(t)) for t in T]
    yes = [t for t, h in L if h is not None]
    no = [t for t, h in L if h is None]
    f = lambda ts: (f"{len(ts)}번 · 승률 {sum(t['pct'] > 0 for t in ts) / len(ts) * 100:.0f}% · 한 번 평균 {avg([t['pct'] for t in ts]):+.2f}% · 합 {sum(t.get('won', 0) for t in ts) / 10000:+.1f}만"
                    if ts else "0번")
    out += [f"\n■ {name} ({len(T)}번)", f"상장 관련 코인: {f(yes)}", f"나머지: {f(no)}"]
    for t, h in L:
        if h is not None:
            out.append(f"  · {t['entryTime'][:16]} {t['market'][4:]} (공지 {h:+.0f}시간) → {t['pct']:+.1f}% ({t.get('why', '')})")
    print(name, "끝", f"{(time.time() - t0) / 60:.0f}분", flush=True)
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
