"""1/1 엉아: 짤먹 단타 (15분봉 · 거래대금 상위 60 · 최근 2년) — 자주 · 짧게 · 조금씩
BT_BODY {"s": 1|2|3}  1 급락 뒤 반등 · 2 VWAP 되찾기 · 3 거래량 터진 돌파
- 신호봉 마감 → 다음 봉 시가에 삼 · 같은 봉에서 손절·익절 둘 다 닿으면 손절로 침(보수적)
- 수수료 편도 0.04% + 밀림 편도 0.05% · 비용↑ = 편도 0.1% 더
- 코인마다 한 번에 하나만 · 한 번 10만 원"""
import json
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import scanner  # noqa: E402

b = json.loads(os.environ.get("BT_BODY") or "{}")
S = int(b.get("s", 1))
BARS = 2 * 365 * 96
FEE, SLIP = 0.0004, 0.0005
mk = scanner.krw_markets()
tk = scanner.tickers([m for m, _ in mk])
pool = sorted([m for m, _ in mk], key=lambda m: -float(tk.get(m, {}).get("acc_trade_price_24h") or 0))[:60]
DATA = {}
for m in pool:
    try:
        cs = dt.fetch(m, 15, BARS)
        if len(cs) > 3000:
            DATA[m] = cs
    except Exception:
        pass
print("코인", len(DATA), flush=True)


def signals(cs):
    n = len(cs)
    v = [x["v"] for x in cs]
    va = [None] * n
    s = 0
    for i in range(n):
        s += v[i]
        if i >= 20:
            s -= v[i - 20]
            va[i] = s / 20
    out = []
    if S == 3:
        for i in range(20, n - 1):
            if va[i - 1] and v[i] >= 3 * va[i - 1] and cs[i]["c"] > max(x["h"] for x in cs[i - 16:i]) and cs[i]["c"] > cs[i]["o"]:
                out.append(i)
    elif S == 1:
        for i in range(8, n - 1):
            hi = max(x["h"] for x in cs[i - 6:i - 1])
            lo = min(cs[i - 1]["l"], cs[i - 2]["l"])
            if va[i - 2] and (lo / hi - 1) <= -0.025 and max(v[i - 1], v[i - 2]) >= 2 * va[i - 2] and cs[i]["c"] > cs[i]["o"] and cs[i]["c"] > cs[i - 1]["c"]:
                out.append(i)
    else:
        pv = vv = 0.0
        day = None
        vw = [None] * n
        for i in range(n):
            d = cs[i]["ts"] + timedelta(hours=9)
            if d.date() != day:
                day, pv, vv = d.date(), 0.0, 0.0
            tp = (cs[i]["h"] + cs[i]["l"] + cs[i]["c"]) / 3
            pv += tp * v[i]
            vv += v[i]
            vw[i] = pv / vv if vv else None
        for i in range(6, n - 1):
            if vw[i] and all(vw[j] and cs[j]["c"] < vw[j] for j in range(i - 4, i)) and cs[i]["c"] > vw[i] and cs[i]["c"] > cs[i]["o"]:
                out.append(i)
    return out


def sim(cs, sig, tp, sl, hold):
    tr, free = [], 0
    for i in sig:
        if i < free or i + 1 >= len(cs):
            continue
        k = i + 1
        e = cs[k]["o"]
        up, dn = e * (1 + tp), e * (1 - sl)
        ex, j = None, k
        for j in range(k, min(k + hold, len(cs))):
            c = cs[j]
            if c["l"] <= dn:
                ex = dn
                break
            if c["h"] >= up:
                ex = up
                break
        if ex is None:
            ex = cs[j]["c"]
        tr.append((cs[k]["t"], (ex / e - 1)))
        free = j + 1
    return tr


SIG = {m: signals(cs) for m, cs in DATA.items()}
NAME = {1: "급락 뒤 반등", 2: "VWAP 되찾기", 3: "거래량 터진 돌파"}[S]
out = [f"{NAME} · 15분봉 · 코인 {len(DATA)}개 · 2년"]
for tp, sl, hold in ((0.01, 0.01, 8), (0.015, 0.01, 8), (0.008, 0.008, 4), (0.01, 0.007, 8), (0.02, 0.01, 16)):
    allt = []
    for m, cs in DATA.items():
        allt += sim(cs, SIG[m], tp, sl, hold)
    allt.sort()
    if not allt:
        out.append("■ 매매 없음")
        continue
    net = [g - 2 * (FEE + SLIP) for _, g in allt]
    st = [g - 2 * (FEE + SLIP + 0.001) for _, g in allt]
    n = len(net)
    q = [sum(net[n * k // 4:n * (k + 1) // 4]) * 100000 / 1e4 for k in range(4)]
    eq = pk = dd = 0
    for x in net:
        eq += x * 100000
        pk = max(pk, eq)
        dd = min(dd, eq - pk)
    top5 = sum(sorted(net)[:-5]) * 100000
    out.append(f"■ 익절 +{tp * 100:g}% · 손절 -{sl * 100:g}% · 최대 {hold * 15}분: 1년에 {n // 2}번 · 승률 {sum(x > 0 for x in net) / n * 100:.0f}% · "
               f"한 번 평균 {sum(net) / n * 100:+.3f}% · 2년 합 {sum(net) * 100000 / 1e4:+.1f}만 · 최대낙폭 {dd / 1e4:.1f}만 · "
               f"구간 {' / '.join(f'{x:+.1f}' for x in q)} · 큰5빼도 {top5 / 1e4:+.1f}만 · 비용↑ {sum(st) * 100000 / 1e4:+.1f}만")
print("===== 결과 =====\n" + "\n".join(out))
