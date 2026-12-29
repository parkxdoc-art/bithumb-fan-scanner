"""12/29 엉아: 🎰 도박 칸 백테스트 — MAGMA처럼 오래 바닥에 붙어 있다가 거래량이 처음 크게 터진 코인을 작게 사서 크게 타기
신호(1시간봉 마감): 지난 30일 고점/저점 ≤ base배(바닥에 붙어 있음) · 이번 봉 거래량 ≥ 20봉 평균 vm배 · 이번 봉 +up% 이상 양봉 · 종가가 30일 고점 위(바닥 탈출)
· 이번 봉 거래대금 ≥ 1억 · 같은 코인 7일에 한 번
진입: 다음 봉 시가 (+밀림 0.5%) · 손절 -10% · 산 뒤 최고가에서 -trail% 내려오면 정리 · 최대 14일 · 수수료+밀림 왕복 0.6%
돈: 한 번 3만 원 · 동시에 2개 · 한 달에 10만 원 잃으면 그 달은 끝
⚠️ 이미 상장폐지된 코인은 봉을 못 받아 빠짐 → 결과가 실제보다 좋게 나올 수 있음"""
import os
import sys
import time
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402

t0 = time.time()
DAYS = 365
BARS = DAYS * 24 + 24 * 35
COST = 0.6
mk = dt.scanner.krw_markets()
names = dict(mk)
cand = [m for m, _ in mk if m[4:] not in dt.STABLE and m != "KRW-BTC"]
VARS = []
for base in (1.6, 2.0):
    for vm in (10, 20):
        for up in (10, 20):
            for tr in (15, 25):
                VARS.append((base, vm, up, tr))
SIG = defaultdict(list)          # var → [(t, m, pct, peak%)]
print("코인", len(cand), flush=True)
for n, m in enumerate(cand):
    try:
        cs = dt.fetch(m, 60, BARS)
    except Exception:
        continue
    N = len(cs)
    if N < 24 * 40:
        continue
    vo = [x["v"] for x in cs]
    last = {}
    for i in range(24 * 30, N - 2):
        c = cs[i]
        if c["o"] <= 0:
            continue
        upp = (c["c"] / c["o"] - 1) * 100
        if upp < 10:
            continue
        av = sum(vo[i - 20:i]) / 20
        if av <= 0 or vo[i] < av * 10 or c["c"] * vo[i] < 1e8:
            continue
        win = cs[i - 720:i]
        hi30, lo30 = max(x["h"] for x in win), min(x["l"] for x in win)
        if lo30 <= 0 or c["c"] <= hi30:
            continue
        rng = hi30 / lo30
        e = cs[i + 1]["o"] * 1.005
        for v in VARS:
            base, vmin, up, tr = v
            if rng > base or vo[i] < av * vmin or upp < up:
                continue
            if v in last and i - last[v] < 24 * 7:
                continue
            last[v] = i
            st, pk, ex = e * 0.9, e, None
            for k in range(i + 1, min(N, i + 1 + 24 * 14)):
                x = cs[k]
                line = max(st, pk * (1 - tr / 100))
                if x["l"] <= line:
                    ex = (min(x["o"], line) if k > i + 1 else line) / e * 100 - 100
                    break
                pk = max(pk, x["h"])
            if ex is None:
                ex = cs[min(N - 1, i + 24 * 14)]["c"] / e * 100 - 100
            SIG[v].append((cs[i + 1]["t"], m, ex - COST, (pk / e - 1) * 100,
                           cs[min(N - 1, k)]["t"] if ex is not None else cs[-1]["t"]))
    if n % 50 == 49:
        print(n + 1, "개", f"{(time.time() - t0) / 60:.0f}분", flush=True)


def sim(tr):
    """3만 원 · 2칸 · 한 달 10만 원 잃으면 끝"""
    tr = sorted(tr)
    open_, mon_loss, mon, won, out, eq, peak, dd = [], defaultdict(float), defaultdict(float), 0.0, [], 0.0, 0.0, 0.0
    for t, m, pct, pk, tx in tr:
        open_ = [o for o in open_ if o > t]
        mm = t[:7]
        if len(open_) >= 2 or mon_loss[mm] <= -100000:
            continue
        open_.append(tx)
        w = 30000 * pct / 100
        mon[tx[:7]] += w
        if w < 0:
            mon_loss[mm] += w
        won += w
        out.append((t, m, pct, pk))
        eq += w
        peak = max(peak, eq)
        dd = min(dd, eq - peak)
    return out, won, dd, mon


out = [f"[빗썸] 🎰 도박 칸 백테스트 (1년 · 코인 {len(cand)}개 · 한 번 3만 원 · 2칸 · 한 달 -10만 원이면 끝 · 비용 왕복 {COST}%)",
       "⚠️ 상장폐지된 코인은 빠져 있어서 실제보다 좋게 나올 수 있어요",
       "바닥 폭 · 거래량 · 봉 상승 · 정리 | 신호 | 산 횟수 · 승률 · 한 번 평균 | 1년 손익 | 최대 손실 구간 | 손해 달 | 큰 수익 3번 빼면 | 최고 수익"]
best = []
for v in VARS:
    tr = SIG[v]
    if not tr:
        continue
    taken, won, dd, mon = sim(tr)
    if not taken:
        continue
    ps = sorted(p for _, _, p, _ in taken)
    neg = sum(1 for x in mon.values() if x < 0)
    rest = sum(30000 * p / 100 for p in ps[:-3])
    out.append(f"{v[0]}배 · {v[1]}배 · +{v[2]}% · 최고가 -{v[3]}% | {len(tr)} | {len(taken)}번 · {sum(p > 0 for p in ps) / len(ps) * 100:.0f}% · {sum(ps) / len(ps):+.1f}% | "
               f"{won / 10000:+.1f}만 | {dd / 10000:.1f}만 | {neg}/{len(mon)}달 | {rest / 10000:+.1f}만 | {ps[-1]:+.0f}%")
    best.append((won, v, taken))
best.sort(reverse=True)
if best:
    won, v, taken = best[0]
    out.append(f"\n■ 제일 좋은 조합 {v} 매매 목록 (큰 순)")
    for t, m, p, pk in sorted(taken, key=lambda x: -x[2])[:12]:
        out.append(f"  {t[:16]} {names.get(m, m)} → {p:+.1f}% (산 뒤 최고 {pk:+.0f}%)")
    out.append("  … 손실 큰 순")
    for t, m, p, pk in sorted(taken, key=lambda x: x[2])[:6]:
        out.append(f"  {t[:16]} {names.get(m, m)} → {p:+.1f}%")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
