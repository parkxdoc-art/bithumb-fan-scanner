"""12/30 엉아: 급등주 손절 줄이기 후보를 8년으로 검증 (5차: 파는 쪽 — 익절 높이기 · 나눠 팔기 · 지키기 선)
- 필터 후보는 최근 4년(2023~)에서 찾은 것 → 2019~2022는 처음 보는 기간 (거기서도 좋아야 진짜)
- 손절 -4% · -3% 도 같이"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pump  # noqa: E402

name, rule, stop, *mid, opt = pump.BT_VARIANTS[0]
fx = lambda **k: dict(opt, fmax=dict(opt.get("fmax", {}), **k))
fn_ = lambda **k: dict(opt, fmin=dict(opt.get("fmin", {}), **k))
V24 = "24h거래대금/7일평균"
both = dict(opt, fmax=dict(opt.get("fmax", {}), **{V24: 4.84}),
            fmin=dict(opt.get("fmin", {}), **{"신호봉 등락%": -3.89, "볼린저폭 순위(최근5일중)": 0.55}))
V = [("⭐ 지금 (익절 +15% · +7% 찍으면 +3% 지키기)", stop, opt, 15),
     ("Ⓐ 익절 +20%", stop, opt, 20),
     ("Ⓑ 익절 +25%", stop, opt, 25),
     ("Ⓒ +15%에 반 · 나머지 +30% (그 사이 +10% 아래로 오면 정리)", stop, dict(opt, ladder=[(15, 0.5), (30, 0.5)], ladFloor=10), 15),
     ("Ⓓ +15%에 반 · 나머지 +40% (바닥 +7%)", stop, dict(opt, ladder=[(15, 0.5), (40, 0.5)], ladFloor=7), 15),
     ("Ⓔ 지키기 +5% 찍으면 +2%", stop, dict(opt, lock=(5, 2)), 15),
     ("Ⓕ 지키기 +10% 찍으면 +5%", stop, dict(opt, lock=(10, 5)), 15),
     ("Ⓖ 지키기 +7%→+3% 그대로 · 익절 +20%", stop, dict(opt, lock=(7, 3)), 20)]
pump.BT_VARIANTS = [(n, rule, s, tg, *mid[1:], o) for n, s, o, tg in V]
t0 = time.time()
res = pump.backtest({"days": 2920, "allTrades": True}, progress=lambda d, t, m: None)
out = [f"코인 {res['coins']}개 · {(time.time() - t0) / 60:.0f}분"]
for vi, v in enumerate(res["variants"][:len(V)]):
    ts = sorted(res["allTrades"][vi], key=lambda t: t["exitTime"])
    eq = pk = dd = 0
    for t in ts:
        eq += t["won"]
        pk = max(pk, eq)
        dd = min(dd, eq - pk)
    yrs = {}
    for t in ts:
        a = yrs.setdefault(t["entryTime"][:4], [0, 0])
        a[0] += 1
        a[1] += t["won"]
    early = sum(t["won"] for t in ts if t["entryTime"][:4] <= "2022")
    late = sum(t["won"] for t in ts if t["entryTime"][:4] >= "2023")
    st = [t for t in ts if t["why"].endswith("손절")]
    tp = [t for t in ts if t["why"].endswith("익절")]
    ea = [t for t in ts if t["pct"] >= 15]
    top5 = sum(sorted(t["won"] for t in ts)[:-5])
    out.append(f"■ {V[vi][0]}: {len(ts)}번 · 승률 {sum(t['won'] > 0 for t in ts) / max(len(ts), 1) * 100:.0f}% · 총 {eq / 1e4:+.0f}만 · 최대낙폭 {dd / 1e4:.0f}만 · 큰5빼도 {top5 / 1e4:+.0f}만\n"
               f"   앞 4년(2019~22, 처음 보는 기간) {early / 1e4:+.0f}만 · 뒤 4년(2023~) {late / 1e4:+.0f}만 · 손절 {len(st)}번 {sum(t['won'] for t in st) / 1e4:+.0f}만 · 익절 {len(tp)}번 {sum(t['won'] for t in tp) / 1e4:+.0f}만 · +15% 넘게 먹은 것 {len(ea)}번 {sum(t['won'] for t in ea) / 1e4:+.0f}만\n"
               f"   해마다: " + " · ".join(f"{y} {a[0]}번 {a[1] / 1e4:+.0f}만" for y, a in sorted(yrs.items())))
print("===== 결과 =====\n" + "\n".join(out))
