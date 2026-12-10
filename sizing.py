"""금액 나누기 백테스트: 단타 + 급등주를 300만 원 한 통장으로 같이 돌렸을 때.

- 단타·급등주 규칙은 지금 스캐너와 똑같음 (급등주: 12~15시 제외 + 비트코인 급락 정리)
- 금액만 바꿔서 비교: 기본 금액 / 좋은 신호 금액 / 총 300만 원 한도
- 남은 돈이 한 번 금액보다 적으면 남은 돈만큼만 삼 (5만 원 미만이면 안 삼)
- 복리 아님: 번 돈을 다시 넣지 않고, 들고 있는 돈 합이 300만 원을 넘지 않게만 함
"""
from datetime import datetime, timedelta

import daytrade as dt
import pump

DEFAULTS = dict(days=365, capital=3000000, base=300000, big=500000, minLeft=50000)

# (이름, 단타 좋은 신호 기준, 급등주 좋은 신호 기준, 기본 금액 사용 여부)
PLANS = [
    ("지금처럼 전부 50만 원", "none", "none", False),
    ("기본 30만 · 좋은 신호 50만 (단타: 비트 1시간 +1.5%↑ / 급등주: 거래대금 2~3배)", "btc", "vol23", True),
    ("기본 30만 · 좋은 신호 50만 (단타: 비트 1시간 +1.5%↑ / 급등주: RSI 70↑)", "btc", "rsi70", True),
    ("기본 30만 · 좋은 신호 50만 (단타·급등주 모두 비트 1시간 +1.5%↑)", "btc", "btc", True),
    ("전부 30만 원", "none", "none", True),
]


def params(body=None):
    p = dict(DEFAULTS)
    for k, v in (body or {}).items():
        if k in p:
            try:
                p[k] = int(float(v))
            except (TypeError, ValueError):
                pass
    p["days"] = max(60, min(p["days"], 400))
    return p


def _good(t, rule):
    if rule == "none":
        return False
    if rule == "btc":
        g = t.get("btcGap")
        if g is None:
            g = (t.get("feat") or {}).get("비트코인1시간EMA거리%")
        return g is not None and g >= 1.5
    if rule == "vol23":
        return 2 <= (t.get("volRatio") or 0) < 3
    if rule == "rsi70":
        return (t.get("rsi") or 0) >= 70
    return False


def _run(trades, plan, p, mid):
    name, day_rule, pump_rule, use_base = plan
    out, opened = [], []        # opened: (청산 시각, 금액, 코인)
    skipped = partial = 0
    for t in sorted(trades, key=lambda t: (t["entryTime"], t["kind"])):
        et = t["entryTime"]
        opened = [x for x in opened if x[0] > et]
        if any(x[2] == t["market"] for x in opened):
            skipped += 1
            continue
        good = _good(t, day_rule if t["kind"] == "day" else pump_rule)
        want = p["big"] if (good or not use_base) else p["base"]
        free = p["capital"] - sum(x[1] for x in opened)
        amt = min(want, free)
        if amt < p["minLeft"]:
            skipped += 1
            continue
        if amt < want:
            partial += 1
        won = amt * t["pct"] / 100
        out.append(dict(t, amount=amt, won=won, good=good))
        opened.append((t["exitTime"], amt, t["market"]))
    eq = peak = dd = 0.0
    for t in sorted(out, key=lambda t: t["exitTime"]):
        eq += t["won"]
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    tot = sum(t["won"] for t in out)
    k = lambda kind: [t for t in out if t["kind"] == kind]
    return dict(name=name, trades=len(out), skipped=skipped, partial=partial,
                goodTrades=sum(1 for t in out if t["good"]),
                totalWon=tot, maxDDWon=dd, retPct=tot / p["capital"] * 100,
                winRate=sum(1 for t in out if t["won"] > 0) / len(out) * 100 if out else 0,
                firstWon=sum(t["won"] for t in out if t["entryTime"] < mid),
                secondWon=sum(t["won"] for t in out if t["entryTime"] >= mid),
                dayTrades=len(k("day")), dayWon=sum(t["won"] for t in k("day")),
                pumpTrades=len(k("pump")), pumpWon=sum(t["won"] for t in k("pump")),
                avgAmount=sum(t["amount"] for t in out) / len(out) if out else 0)


def backtest(body=None, progress=lambda d, t, m: None):
    p = params(body)
    # 1) 단타: 지금 규칙 그대로, 금액 한도 없이 매매만 뽑기
    progress(0, 0, "단타 1년 매매 재현 중")
    dres = dt.backtest(dict(days=p["days"], capital=0, maxOpen=0, invest=500000, investBig=500000),
                       progress=lambda d, t, m: progress(d, t, "단타: " + m))
    day = [dict(t, kind="day") for t in dres.get("trades", [])]
    # 2) 급등주: 지금 규칙(12~15시 제외 + 비트코인 급락 정리) 그대로
    progress(0, 0, "급등주 1년 매매 재현 중")
    pres = pump.backtest(dict(days=p["days"], capital=0, invest=500000, only="손절필요 C"),
                         progress=lambda d, t, m: progress(d, t, "급등주: " + m))
    pmp = [dict(t, kind="pump") for t in pres.get("trades", [])]
    trades = day + pmp
    if not trades:
        return dict(params=p, plans=[], note="매매가 없어요")
    first = min(t["entryTime"] for t in trades)
    last = max(t["entryTime"] for t in trades)
    a, b = datetime.fromisoformat(first[:19]), datetime.fromisoformat(last[:19])
    mid = (a + (b - a) / 2).strftime("%Y-%m-%dT%H:%M:%S")
    plans = [_run(trades, pl, p, mid) for pl in PLANS]
    return dict(params=p, plans=plans, mid=mid[:10], dayRaw=len(day), pumpRaw=len(pmp),
                pumpRule=pres.get("tradesName"), time=dt.scanner.now_kst())
