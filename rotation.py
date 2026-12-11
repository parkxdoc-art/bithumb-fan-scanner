"""강한 코인 갈아타기 (주 1회 모멘텀 로테이션) 백테스트 + 비교 기준(비트코인 보유 / 비트코인 50일선 추세)

- 매주 일요일 일봉 마감에 판단 → 월요일 시가에 사고팔기 (미래 데이터 안 씀)
- 비트코인 일봉이 50일선 위일 때만 코인을 들고, 아니면 전부 현금
- 최근 N일 동안 가장 많이 오른 코인 K개를 같은 금액으로 들고, 순위 밖으로 밀리면 갈아탐
- 들고 있는 코인끼리 금액을 다시 맞추지 않음 (오르는 코인은 계속 키움)
- 통장 전체로 복리 계산, 수수료 0.04% + 슬리피지 0.1% (사고팔 때 각각)
"""
from datetime import timedelta, date
from concurrent.futures import ThreadPoolExecutor, as_completed

import daytrade as dt
from scanner import ema, now_kst
import swing

DEFAULTS = dict(days=730, topN=150, minValue=1e8, capital=5000000, feePct=0.04, slipPct=0.1,
                minAvgVal=3e9)   # 판단 날 기준 최근 20일 평균 하루 거래대금 30억↑ 코인만

# (이름, 옵션) — look: 강도 기간(일), k: 들고 갈 개수, buf: 순위가 k+buf 안이면 계속 들고 감,
#               daily: 주중에도 비트코인 50일선 깨지면 다음 날 바로 현금, own20: 코인도 자기 20일선 위일 때만
VARIANTS = [
    ("C 기본: 30일 강도 상위 5개 · 매주 갈아타기", dict(look=30, k=5)),
    ("C + 순위 10등 안이면 계속 들고 감 (덜 갈아타기)", dict(look=30, k=5, buf=5)),
    ("C + 주중에도 비트 50일선 깨지면 바로 현금", dict(look=30, k=5, daily=True)),
    ("C + 덜 갈아타기 + 주중 비트 이탈 시 현금", dict(look=30, k=5, buf=5, daily=True)),
    ("C · 14일 강도", dict(look=14, k=5)),
    ("C · 60일 강도", dict(look=60, k=5)),
    ("C · 상위 3개", dict(look=30, k=3)),
    ("C · 상위 10개", dict(look=30, k=10)),
    ("C + 코인도 자기 20일선 위일 때만", dict(look=30, k=5, own20=True)),
]
BENCH = ["A 비교: 비트코인 그냥 보유", "B 비교: 비트코인 50일선 위일 때만 보유 (아래면 현금)"]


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


def _sim(dates, data, btc_ok, p, o, start_i, mid, qs, names):
    """dates: 날짜 문자열 목록(비트코인 기준). data[m] = {날짜: 봉}. o=None이면 B(비트 추세), "A"면 A(비트 보유)"""
    fee, slip = p["feePct"] / 100, p["slipPct"] / 100
    buy_c, sell_c = (1 + fee) * (1 + slip), (1 - fee) * (1 - slip)
    cash, pos = float(p["capital"]), {}   # pos[m] = dict(qty, cost, entry, date)
    trades, curve, pending = [], [], None
    bc = data["KRW-BTC"]

    def close_of(m, d):
        c = data[m].get(d)
        return c["c"] if c else None

    def sell(m, d, why):
        nonlocal cash
        c = data[m].get(d)
        if not c:
            return False
        px = c["o"]
        x = pos.pop(m)
        got = x["qty"] * px * sell_c
        cash += got
        trades.append(dict(market=m, name=names.get(m, m), entryTime=x["date"], exitTime=d, entry=x["entry"], exit=px,
                           won=got - x["cost"], pct=(got / x["cost"] - 1) * 100, amount=x["cost"], why=why,
                           late=x["date"] >= mid))
        return True

    def buy(m, d, money):
        nonlocal cash
        c = data[m].get(d)
        if not c or money < 10000:
            return
        px = c["o"]
        money = min(money, cash)
        pos[m] = dict(qty=money / (px * buy_c), cost=money, entry=px, date=d)
        cash -= money

    for i in range(start_i, len(dates)):
        d = dates[i]
        # 1) 어제 마감 판단대로 오늘 시가에 실행
        if pending is not None:
            want, why = pending
            for m in list(pos):
                if m not in want:
                    sell(m, d, why.get(m, "순위 밖으로 밀림"))
            new = [m for m in want if m not in pos]
            if new:
                eq = cash + sum(x["qty"] * (close_of(m, dates[i - 1]) or x["entry"]) for m, x in pos.items())
                slot = eq / max(1, (o or {}).get("k", 1) if isinstance(o, dict) else 1)
                for m in new:
                    buy(m, d, min(slot, cash))
            pending = None
        # 2) 오늘 마감 평가
        eq = cash + sum(x["qty"] * (close_of(m, d) or x["entry"]) for m, x in pos.items())
        curve.append((d, eq))
        if i == len(dates) - 1:
            break
        # 3) 오늘 마감에 내일 할 일 판단
        if o == "A":
            if not pos:
                pending = (["KRW-BTC"], {})
            continue
        ok = btc_ok.get(d)
        if o is None:   # B: 비트코인 50일선 추세
            if ok and "KRW-BTC" not in pos:
                pending = (["KRW-BTC"], {})
            elif not ok and pos:
                pending = ([], {"KRW-BTC": "비트 50일선 아래"})
            continue
        weekly = date.fromisoformat(d).weekday() == 6
        if not ok:
            if pos and (weekly or o.get("daily")):
                pending = ([], {m: "비트 50일선 아래 → 현금" for m in pos})
            continue
        if not weekly:
            continue
        look, k, buf = o["look"], o["k"], o.get("buf", 0)
        score = []
        for m, cmap in data.items():
            c = cmap.get(d)
            if not c:
                continue
            past = cmap.get(dates[i - look]) if i - look >= 0 else None
            if not past:
                continue
            vals = [cmap[dates[j]]["c"] * cmap[dates[j]]["v"] for j in range(i - 19, i + 1) if dates[j] in cmap]
            if len(vals) < 15 or sum(vals) / len(vals) < p["minAvgVal"]:
                continue
            if o.get("own20"):
                cl = [cmap[dates[j]]["c"] for j in range(i - 30, i + 1) if dates[j] in cmap]
                e = ema(cl, 20)
                if not e or not e[-1] or cl[-1] < e[-1]:
                    continue
            score.append((c["c"] / past["c"] - 1, m))
        score.sort(reverse=True)
        rank = {m: r for r, (_, m) in enumerate(score)}
        keep = [m for m in pos if rank.get(m, 999) < k + buf]
        want = keep + [m for _, m in score if m not in keep][:max(0, k - len(keep))]
        if set(want) != set(pos):
            pending = (want, {})
    # 기간 끝: 들고 있는 건 마지막 종가로 평가해서 '보유 중'으로 기록
    last = dates[-1]
    for m, x in pos.items():
        px = close_of(m, last) or x["entry"]
        got = x["qty"] * px * sell_c
        trades.append(dict(market=m, name=names.get(m, m), entryTime=x["date"], exitTime=last, entry=x["entry"], exit=px,
                           won=got - x["cost"], pct=(got / x["cost"] - 1) * 100, amount=x["cost"], why="보유 중(기간 끝)",
                           late=x["date"] >= mid))
    return trades, curve


def _stats(name, trades, curve, p, mid, qs):
    cap = p["capital"]
    peak, mdd, mddp = cap, 0.0, 0.0
    for _, e in curve:
        peak = max(peak, e)
        mdd = max(mdd, peak - e)
        mddp = max(mddp, (peak - e) / peak * 100)
    final = curve[-1][1] if curve else cap
    at = lambda d: next((e for dd, e in curve if dd >= d), final)
    halves = (at(mid) - cap, final - at(mid))
    quarters = [round(at(b) - at(a)) if b != "9999" else round(final - at(a)) for a, b in zip(qs, qs[1:])]
    wins = sorted(t["won"] for t in trades)
    n = len(trades)
    total = final - cap
    return dict(name=name, trades=n, winRate=(sum(w > 0 for w in wins) / n * 100) if n else 0,
                totalWon=total, retPct=total / cap * 100, finalBank=final, maxDDWon=mdd, maxDDPct=mddp,
                retDD=(total / mdd) if mdd else None, firstWon=halves[0], secondWon=halves[1], quarters=quarters,
                noTop5=total - sum(wins[-5:]) if n > 5 else None,
                stressWon=total - sum(t["amount"] for t in trades) * 0.01,
                avgDays=round(sum((date.fromisoformat(t["exitTime"]) -
                                   date.fromisoformat(t["entryTime"])).days for t in trades) / n, 1) if n else 0)


def backtest(p, progress=lambda d, t, m: None):
    pool, names, _ = dt._pool(dict(dt.DEFAULTS, topN=p["topN"], minValue=p["minValue"]), progress)
    if "KRW-BTC" not in pool:
        pool = ["KRW-BTC"] + pool
    n = p["days"] + 90
    data, done = {}, 0

    def one(m):
        return m, swing._days(m, n)

    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(one, m) for m in pool]
        for fu in as_completed(futs):
            done += 1
            try:
                m, cs = fu.result()
                if len(cs) >= 40:
                    data[m] = {c["t"][:10]: c for c in cs}
            except Exception:
                pass
            progress(done, len(pool), "일봉 불러오는 중")
    if "KRW-BTC" not in data:
        raise RuntimeError("비트코인 일봉을 못 불러왔어요")
    dates = sorted(data["KRW-BTC"])
    bcl = [data["KRW-BTC"][d]["c"] for d in dates]
    be = ema(bcl, 50)
    btc_ok = {d: bool(be[k]) and bcl[k] > be[k] for k, d in enumerate(dates)}
    start_d = dates[-1 - p["days"]] if len(dates) > p["days"] else dates[0]
    start_i = max(dates.index(start_d), 61)
    s0 = date.fromisoformat(dates[start_i])
    span = (date.fromisoformat(dates[-1]) - s0).days
    mid = (s0 + timedelta(days=span / 2)).isoformat()
    qs = [(s0 + timedelta(days=span * q / 4)).isoformat() for q in range(4)] + ["9999"]
    progress(len(pool), len(pool), "계산 중")
    rows, all_tr = [], {}
    for name, o in [(BENCH[0], "A"), (BENCH[1], None)] + VARIANTS:
        tr, cv = _sim(dates, data, btc_ok, p, o, start_i, mid, qs, names)
        st = _stats(name, tr, cv, p, mid, qs)
        st["bench"] = name in BENCH
        st["curve"] = [(d, round(e)) for d, e in cv[::7]] + ([(cv[-1][0], round(cv[-1][1]))] if cv else [])
        rows.append(st)
        all_tr[name] = tr
    cand = [i for i, v in enumerate(rows) if not v["bench"] and all(q > 0 for q in v["quarters"]) and v["trades"] >= 20]
    pool_i = cand or [i for i, v in enumerate(rows) if not v["bench"]]
    best = max(pool_i, key=lambda i: rows[i]["retDD"] or -1e9)
    qn = [f"{a}~" for a in qs[:4]]
    return dict(time=now_kst(), params=p, coins=len(data) - 1, start=dates[start_i], end=dates[-1], mid=mid,
                quarterNames=qn, variants=rows, best=best, bestName=rows[best]["name"],
                btcNow=btc_ok.get(dates[-1]), trades=sorted(all_tr[rows[best]["name"]], key=lambda t: t["entryTime"]))
