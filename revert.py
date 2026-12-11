"""D. 상승장 속 '잠깐 빠진 메이저 코인' 줍기 (단기 과매도 반등) 백테스트 + 비교 기준 A·B

- 비트코인 일봉이 50일선 위일 때만 삼
- 그날 기준 20일 평균 거래대금 상위 N개(메이저)만, 코인도 자기 50일선 위(상승 추세)
- 최근 2~3일 급하게 빠진 단기 과매도(RSI(2) < 10 등)면 다음 날 시가에 삼
- 종가가 5일선 위로 다시 올라오면 다음 날 시가에 팔고 나옴 · 최대 7일
- 동시에 5개까지, 한 자리 = 통장의 1/5 (복리) · 수수료 0.04% + 슬리피지 0.1%
"""
from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed

import daytrade as dt
import rotation
import swing
from scanner import ema, sma, now_kst

DEFAULTS = dict(days=730, topN=150, minValue=1e8, capital=5000000, feePct=0.04, slipPct=0.1)

# 옵션: top 메이저 개수 · sig 'rsi2'/'down3' · rsiMax · stop 손절% · maxHold · daily(주중 비트 이탈 정리) · trend(코인 50일선 위) · buf 지정가(종가 대비 %)
BASE = dict(top=30, sig="rsi2", rsiMax=10, stop=0, maxHold=7, daily=False, trend=True, buf=None, slots=5)
VARIANTS = [
    ("D 기본: 상위 30개 · RSI(2) 10 아래 · 5일선 위 마감에 정리 · 최대 7일", {}),
    ("D + 손절 -10%", dict(stop=10)),
    ("D · 신호를 '3일 연속 하락 + 5일선 아래'로", dict(sig="down3")),
    ("D · 더 깊게 빠졌을 때만 (RSI(2) 5 아래)", dict(rsiMax=5)),
    ("D · 메이저 상위 15개만", dict(top=15)),
    ("D · 상위 50개로 넓힘", dict(top=50)),
    ("D + 주중에도 비트 50일선 깨지면 정리", dict(daily=True)),
    ("D · 지정가 종가 -1%로 더 싸게", dict(buf=-1)),
    ("D · 코인 50일선 조건 없이", dict(trend=False)),
    ("D + 손절 -10% + 주중 비트 이탈 정리", dict(stop=10, daily=True)),
]


def params(body=None):
    p = dict(DEFAULTS)
    for k, v in (body or {}).items():
        if k in p:
            try:
                p[k] = float(v) if isinstance(p[k], float) else int(float(v))
            except (TypeError, ValueError):
                pass
    p["days"] = max(180, min(int(p["days"]), 1100))
    p["topN"] = max(10, min(int(p["topN"]), 200))
    return p


def _prep(cs):
    cl = [c["c"] for c in cs]
    val = [c["c"] * c["v"] for c in cs]
    return dict(idx={c["t"][:10]: k for k, c in enumerate(cs)}, cs=cs, cl=cl,
                e50=ema(cl, 50), s5=sma(cl, 5), r2=dt.rsi_series(cl, 2), v20=sma(val, 20))


def _sim(dates, P, btc_ok, p, o, start_i, mid, names):
    fee, slip = p["feePct"] / 100, p["slipPct"] / 100
    buy_c, sell_c = (1 + fee) * (1 + slip), (1 - fee) * (1 - slip)
    cash, pos, trades, curve = float(p["capital"]), {}, [], []
    sells, buys = {}, []

    def bar(m, d):
        k = P[m]["idx"].get(d)
        return (k, P[m]["cs"][k]) if k is not None else (None, None)

    def close_trade(m, px, d, why):
        nonlocal cash
        x = pos.pop(m)
        got = x["qty"] * px * sell_c
        cash += got
        trades.append(dict(market=m, name=names.get(m, m), entryTime=x["date"], exitTime=d, entry=x["entry"], exit=px,
                           won=got - x["cost"], pct=(got / x["cost"] - 1) * 100, amount=x["cost"], why=why, late=x["date"] >= mid))

    prev_eq = cash
    for i in range(start_i, len(dates)):
        d = dates[i]
        # 1) 시가: 어제 정한 매도 → 매수
        for m, why in list(sells.items()):
            if m in pos:
                k, c = bar(m, d)
                if c:
                    close_trade(m, c["o"], d, why)
        sells = {}
        for m, lim in buys:
            if m in pos or len(pos) >= o["slots"]:
                continue
            k, c = bar(m, d)
            if not c:
                continue
            if lim is not None:
                if c["l"] > lim:
                    continue
                px = min(c["o"], lim)
            else:
                px = c["o"]
            money = min(prev_eq / o["slots"], cash)
            if money < 10000:
                continue
            pos[m] = dict(qty=money / (px * buy_c), cost=money, entry=px, date=d, i=i)
            cash -= money
        buys = []
        # 2) 장중 손절
        if o["stop"]:
            for m in list(pos):
                k, c = bar(m, d)
                line = pos[m]["entry"] * (1 - o["stop"] / 100)
                if c and c["l"] <= line:
                    close_trade(m, (min(c["o"], line) if pos[m]["date"] != d else line), d, f"손절 -{o['stop']}%")
        # 3) 마감 평가
        eq = cash
        for m, x in pos.items():
            k, c = bar(m, d)
            eq += x["qty"] * (c["c"] if c else x["entry"])
        curve.append((d, eq))
        prev_eq = eq
        if i == len(dates) - 1:
            break
        # 4) 마감 판단: 정리
        ok = btc_ok.get(d)
        for m, x in pos.items():
            k, c = bar(m, d)
            if k is None:
                continue
            s5 = P[m]["s5"][k]
            if s5 and c["c"] > s5:
                sells[m] = "5일선 위 마감 → 정리"
            elif i - x["i"] + 1 >= o["maxHold"]:
                sells[m] = f"{o['maxHold']}일 정리"
            elif o["daily"] and not ok:
                sells[m] = "비트 50일선 아래 → 정리"
        # 5) 마감 판단: 새로 사기
        if not ok:
            continue
        free = o["slots"] - (len(pos) - len(sells))
        if free <= 0:
            continue
        ranked = []
        for m, Q in P.items():
            k = Q["idx"].get(d)
            if k is None or k < 55 or not Q["v20"][k]:
                continue
            ranked.append((Q["v20"][k], m))
        ranked.sort(reverse=True)
        cand = []
        for _, m in ranked[:o["top"]]:
            if m in pos:
                continue
            Q = P[m]
            k = Q["idx"][d]
            cl = Q["cl"]
            if o["trend"] and not (Q["e50"][k] and cl[k] > Q["e50"][k]):
                continue
            r2 = Q["r2"][k]
            if o["sig"] == "rsi2":
                if r2 is None or r2 >= o["rsiMax"]:
                    continue
            else:
                if not (cl[k] < cl[k - 1] < cl[k - 2] < cl[k - 3] and Q["s5"][k] and cl[k] < Q["s5"][k]):
                    continue
            cand.append((r2 if r2 is not None else 50, m, cl[k]))
        cand.sort()
        for _, m, c0 in cand[:free]:
            buys.append((m, c0 * (1 + o["buf"] / 100) if o["buf"] is not None else None))
    last = dates[-1]
    for m, x in list(pos.items()):
        k, c = bar(m, last)
        px = c["c"] if c else x["entry"]
        got = x["qty"] * px * sell_c
        trades.append(dict(market=m, name=names.get(m, m), entryTime=x["date"], exitTime=last, entry=x["entry"], exit=px,
                           won=got - x["cost"], pct=(got / x["cost"] - 1) * 100, amount=x["cost"], why="보유 중(기간 끝)",
                           late=x["date"] >= mid))
    return trades, curve


def backtest(p, progress=lambda d, t, m: None):
    pool, names, _ = dt._pool(dict(dt.DEFAULTS, topN=p["topN"], minValue=p["minValue"]), progress)
    if "KRW-BTC" not in pool:
        pool = ["KRW-BTC"] + pool
    n = p["days"] + 90
    raw, done = {}, 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(swing._days, m, n): m for m in pool}
        for fu in as_completed(futs):
            done += 1
            try:
                cs = fu.result()
                if len(cs) >= 60:
                    raw[futs[fu]] = cs
            except Exception:
                pass
            progress(done, len(pool), "일봉 불러오는 중")
    if "KRW-BTC" not in raw:
        raise RuntimeError("비트코인 일봉을 못 불러왔어요")
    progress(len(pool), len(pool), "계산 중")
    data = {m: {c["t"][:10]: c for c in cs} for m, cs in raw.items()}
    P = {m: _prep(cs) for m, cs in raw.items()}
    dates = sorted(data["KRW-BTC"])
    bcl = [data["KRW-BTC"][d]["c"] for d in dates]
    be = ema(bcl, 50)
    btc_ok = {d: bool(be[k]) and bcl[k] > be[k] for k, d in enumerate(dates)}
    start_i = max(len(dates) - 1 - p["days"], 61)
    s0 = date.fromisoformat(dates[start_i])
    span = (date.fromisoformat(dates[-1]) - s0).days
    mid = (s0 + timedelta(days=span / 2)).isoformat()
    qs = [(s0 + timedelta(days=span * q / 4)).isoformat() for q in range(4)] + ["9999"]
    rows, all_tr = [], {}
    for name, o in [(rotation.BENCH[0], "A"), (rotation.BENCH[1], None)]:
        tr, cv = rotation._sim(dates, data, btc_ok, p, o, start_i, mid, qs, names)
        st = rotation._stats(name, tr, cv, p, mid, qs)
        st["bench"] = True
        rows.append(st)
        all_tr[name] = tr
    for name, extra in VARIANTS:
        o = dict(BASE, **extra)
        tr, cv = _sim(dates, P, btc_ok, p, o, start_i, mid, names)
        st = rotation._stats(name, tr, cv, p, mid, qs)
        st["bench"] = False
        rows.append(st)
        all_tr[name] = tr
    cand = [i for i, v in enumerate(rows) if not v["bench"] and all(q > 0 for q in v["quarters"]) and v["trades"] >= 20]
    pool_i = cand or [i for i, v in enumerate(rows) if not v["bench"]]
    best = max(pool_i, key=lambda i: rows[i]["retDD"] or -1e9)
    return dict(time=now_kst(), params=p, coins=len(data) - 1, start=dates[start_i], end=dates[-1], mid=mid,
                quarterNames=[f"{a}~" for a in qs[:4]], variants=rows, best=best, bestName=rows[best]["name"],
                btcNow=btc_ok.get(dates[-1]), trades=sorted(all_tr[rows[best]["name"]], key=lambda t: t["entryTime"]))
