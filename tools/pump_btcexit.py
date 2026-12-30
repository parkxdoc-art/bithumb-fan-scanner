"""12/30 엉아: 급등주 '비트코인 빠지면 정리' 기준 — 24시간 -2% / -3% / -4% · 12시간 -1.5% / -2% / -3% · 규칙 없음 (1년·4년)"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import pump  # noqa: E402

base = pump.BT_VARIANTS[0]
name, *mid, opt = base
V = [("⭐ 지금: 24시간 -2%", dict(opt)),
     ("24시간 -3%", dict(opt, btcX=3)),
     ("24시간 -4%", dict(opt, btcX=4)),
     ("12시간 -1.5%", dict(opt, btcH=12, btcX=1.5)),
     ("12시간 -2%", dict(opt, btcH=12, btcX=2)),
     ("12시간 -3%", dict(opt, btcH=12, btcX=3)),
     ("6시간 -2%", dict(opt, btcH=6, btcX=2)),
     ("규칙 없음", dict(opt, exit=None))]
pump.BT_VARIANTS = [(n, *mid, o) for n, o in V]

cap = {}
_orig = pump.dt.cap_open
def _cap(ts, *a, **k):
    r = _orig(ts, *a, **k)
    cap.setdefault("l", []).append(r)
    return r
pump.dt.cap_open = _cap

fn, mk, _ = app.KINDS["pumpbt"]
out = []
for days in (365, 1460):
    cap.clear()
    res = fn(mk({"days": days}), progress=lambda d, t, m: None)
    out.append(f"\n===== 최근 {days // 365}년 =====")
    lists = cap.get("l", [])
    for i, v in enumerate(res["variants"][:len(V)]):
        ts = lists[i] if i < len(lists) else []
        c = [t for t in ts if "손절필요" in t["why"]]
        up = sum(1 for t in c if t.get("aft24") is not None and t["aft24"] >= t["pct"] + 5)
        saved = sum(1 for t in c if t.get("aft24") is not None and t["aft24"] < 3)
        out.append(f"■ {v['name']}: {v['trades']}번 · 승률 {v['winRate']:.0f}% · 총 {v['totalWon'] / 1e4:+.1f}만 · 최대낙폭 {v['maxDDWon'] / 1e4:.1f}만 · "
                   f"구간 {'/'.join(f'{q / 1e4:+.0f}' for q in v['quarters'])} · 큰5빼도 {v['noTop5'] / 1e4:+.1f}만 · 비용↑ {v['stressWon'] / 1e4:+.1f}만")
        if c:
            out.append(f"   비트 때문에 정리 {len(c)}번 · 평균 {sum(t['pct'] for t in c) / len(c):+.2f}% · 판 뒤 24시간 안에 +5%p 넘게 더 오른 것 {up}번 · 판 뒤에도 +3% 못 간 것 {saved}번")
print("===== 결과 =====" + "\n".join(out))
