"""초급등 백테스트: 바닥에서 소외돼 있던 코인이 깨어나는 순간(거래량 폭발 + 양봉)에 사면 어땠는지.

- 작은 코인까지 넓게 봄 (거래대금 순위 상위 N개, 최소 거래대금 아주 낮게)
- 신호는 1시간봉이 마감된 순간만 사용 (미래 정보 없음)
- 작은 코인은 호가가 얇아서 슬리피지를 크게(기본 0.3%) 잡고, 손절은 봉 시가가 손절가 아래면 시가로 체결
"""
from datetime import timedelta
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor, as_completed

import daytrade as dt
import pump
from scanner import ema, sma

DEFAULTS = dict(
    days=180, topN=100, minValue=0.0,
    lowest=True,       # 거래대금 낮은 순으로 고르기 (작은 코인만)
    invest=500000, capital=3000000,
    feePct=0.04, slipPct=0.3,
    limitBuffer=0.5, limitWait=2,
    hourFrom=6, hourTo=23, weekendOff=True,
    cooldown=24,
    minVal24=5e7,      # 신호 때 24시간 거래대금이 최소 이만큼은 있어야 (5천만 원)
)

# 진입 규칙: bottom(바닥 상태) · vm(이번 봉 거래량 / 직전 20봉 평균) · bar(이번 봉 상승%) · up24(그 전 24h 상승 한도) · btc24
ENTRIES = {
    "F": dict(label="[작은 코인] 바닥 + 거래량 10배 + 양봉 5~15% + 그 전 24h 거래대금 3억↓", bottom=True, vm=10, bar=5, barMax=15, up24=15, preMax=3e8),
    "G": dict(label="[작은 코인] 바닥 + 거래량 5배 + 양봉 3~15% + 그 전 24h 거래대금 3억↓", bottom=True, vm=5, bar=3, barMax=15, up24=15, preMax=3e8),
    "H": dict(label="[작은 코인] 거래량 10배 + 양봉 5~15% + 그 전 24h 거래대금 3억↓ (바닥 조건 없음)", bottom=False, vm=10, bar=5, barMax=15, up24=15, preMax=3e8),
    "I": dict(label="[아주 조용한 코인] 바닥 + 거래량 5배 + 양봉 3~15% + 그 전 24h 거래대금 1억↓", bottom=True, vm=5, bar=3, barMax=15, up24=15, preMax=1e8),
    "J": dict(label="[큰 봉만 뺌] 바닥 + 거래량 10배 + 양봉 5~15% (거래대금 제한 없음)", bottom=True, vm=10, bar=5, barMax=15, up24=15),
    "A": dict(label="바닥 + 거래량 5배 + 양봉 3%↑", bottom=True, vm=5, bar=3, up24=15),
    "B": dict(label="바닥 + 거래량 10배 + 양봉 5%↑", bottom=True, vm=10, bar=5, up24=15),
    "C": dict(label="바닥 + 거래량 3배 + 양봉 2%↑", bottom=True, vm=3, bar=2, up24=15),
    "D": dict(label="바닥 조건 없이 거래량 10배 + 양봉 5%↑", bottom=False, vm=10, bar=5, up24=15),
    "E": dict(label="바닥 + 거래량 5배 + 양봉 3%↑ + 비트코인 24h -2%보다 덜 빠짐", bottom=True, vm=5, bar=3, up24=15, btc24=True),
}
# (진입, 손절%, 익절%(0=없음), 고점대비 추적%(0=없음), 최대 보유 시간, 확인 시간, 확인 %)
VARIANTS = [
    ("F", 7, 30, 0, 72, 0, 0),
    ("F", 7, 0, 15, 120, 0, 0),
    ("F", 7, 20, 0, 72, 12, 5),
    ("I", 7, 30, 0, 72, 0, 0),
    ("I", 7, 0, 15, 120, 0, 0),
    ("I", 7, 20, 0, 72, 12, 5),
]


SP_EDGES = {"터지기 전 24h 거래대금(억)": [0.3, 0.5, 1, 2],
            "거래량 폭발(이번봉/20봉)": [15, 25, 50, 100, 200]}


def vname(v):
    e, st, tg, tr, mh, ch, cp = v
    out = f"{ENTRIES[e]['label']} · 손절 -{st}%"
    out += f" · 익절 +{tg}%" if tg else f" · 고점에서 -{tr}% 빠지면 매도"
    if ch:
        out += f" · {ch}시간 안에 +{cp}% 못 가면 정리"
    return out + f" · 최대 {mh // 24}일"


def params(body=None):
    p = dict(DEFAULTS)
    for k, v in (body or {}).items():
        if k in p:
            try:
                if isinstance(p[k], bool):
                    p[k] = v in (True, 1, "1", "true", "on")
                elif isinstance(p[k], float):
                    p[k] = float(v)
                else:
                    p[k] = int(float(v))
            except (TypeError, ValueError):
                pass
    p["days"] = max(30, min(int(p["days"]), 365))
    p["topN"] = max(10, min(int(p["topN"]), 400))
    p["limitWait"] = max(1, int(p["limitWait"]))
    return p


def _five(m, hour_ts, cache):
    """그 1시간 동안의 5분봉 12개 (산 봉 안에서 손절이 먼저인지 익절이 먼저인지 가리기)"""
    if hour_ts in cache:
        return cache[hour_ts]
    try:
        to = (hour_ts + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
        raw = dt._get("/candles/minutes/5", {"market": m, "count": 12, "to": to}) or []
        bars = sorted((dt._conv(x) for x in raw), key=lambda b: b["ts"])
        bars = [b for b in bars if hour_ts <= b["ts"] < hour_ts + timedelta(hours=1)]
    except Exception:
        bars = []
    cache[hour_ts] = bars if len(bars) >= 6 else None
    return cache[hour_ts]


def _coin(cs, p, mid, m, name, btc_at):
    cl = [x["c"] for x in cs]
    vo = [x["v"] for x in cs]
    e20, e50, e480 = ema(cl, 20), ema(cl, 50), ema(cl, 480)
    va = sma(vo, 20)
    rs = dt.rsi_series(cl, 14)
    blk = dt.gap_block(cs)
    pv = [0.0]
    for v in vo:
        pv.append(pv[-1] + v)
    pval = [0.0]
    for x in cs:
        pval.append(pval[-1] + x["c"] * x["v"])
    cut = cs[-1]["ts"] - timedelta(days=p["days"])
    fee, slip = p["feePct"] / 100, p["slipPct"] / 100

    sig = {}       # i -> 통과한 진입 규칙들
    for i in range(500, len(cs) - 1):
        x = cs[i]
        if blk[i] or x.get("filled") or x["ts"] < cut:
            continue
        alert = x["ts"] + timedelta(hours=1)
        if p["weekendOff"] and alert.weekday() >= 5:
            continue
        if not (p["hourFrom"] <= alert.hour < p["hourTo"]):
            continue
        if x["c"] <= x["o"] or x["o"] <= 0:
            continue
        bar = (x["c"] / x["o"] - 1) * 100
        avg = (pv[i] - pv[i - 20]) / 20
        vm = vo[i] / avg if avg > 0 else 0
        if vm < 3 or bar < 2:
            continue
        val24 = pval[i + 1] - pval[i - 23]
        if val24 < p["minVal24"]:
            continue
        pre24 = pval[i] - pval[i - 24]          # 터지기 전 24시간 거래대금 (이번 봉 제외)
        before = cl[i - 1]
        up24 = (before / cl[i - 25] - 1) * 100 if cl[i - 25] else 0     # 이번 봉 전까지 24시간
        d7 = (before / cl[i - 169] - 1) * 100 if cl[i - 169] else 0
        bottom = d7 <= -5 and e480[i - 1] and before < e480[i - 1]
        b = btc_at(alert)
        ok = []
        for key, e in ENTRIES.items():
            if vm < e["vm"] or bar < e["bar"] or up24 >= e["up24"]:
                continue
            if e.get("barMax") and bar > e["barMax"]:
                continue
            if e.get("preMax") and pre24 > e["preMax"]:
                continue
            if e["bottom"] and not bottom:
                continue
            if e.get("btc24") and not (b and b[1] > -2):
                continue
            ok.append(key)
        if ok:
            try:
                ft = pump.features(cs, i, cl, vo, e20, e50, e480, va, rs, btc_at) or {}
            except Exception:
                ft = {}
            ft.update(pump._extra(cs, i, val24))
            ft["터지기 전 24h 거래대금(억)"] = pre24 / 1e8
            ft["거래량 폭발(이번봉/20봉)"] = vm
            sig[i] = (ok, dict(feat=ft, vm=vm, bar=bar, up24=up24, d7=d7, val24=val24, pre24=pre24,
                               dGap=(before / e480[i - 1] - 1) * 100 if e480[i - 1] else None))

    out = {}
    five_cache, five_used = {}, [0]
    for vi, (ek, stop_p, tgt_p, trail_p, max_h, chk_h, chk_p) in enumerate(VARIANTS):
        trades, free_at, misses = [], -1, 0
        for i in sorted(sig):
            ok, info = sig[i]
            if i <= free_at or ek not in ok:
                continue
            limit = cl[i] * (1 + p["limitBuffer"] / 100)
            k = next((j for j in range(i + 1, min(i + 1 + p["limitWait"], len(cs))) if cs[j]["l"] <= limit), None)
            if k is None:
                misses += 1
                free_at = i + p["limitWait"]
                continue
            entry = min(cs[k]["o"], limit) * (1 + slip)
            stop = entry * (1 - stop_p / 100)
            tgt = entry * (1 + tgt_p / 100) if tgt_p else None
            peak, why, ex = entry, None, None
            last = min(k + max_h, len(cs) - 1)
            start_j = k
            # 산 봉 안: 손절선이나 익절선에 닿았으면 5분봉으로 순서를 확인
            fb = cs[k]
            if fb["l"] <= stop or (tgt and fb["h"] >= tgt):
                five = _five(m, fb["ts"], five_cache) if p.get("useFive", True) else None
                if five:
                    filled = False
                    for b in five:
                        if not filled:
                            if b["l"] > limit:
                                continue
                            filled = True
                            entry = min(b["o"], limit) * (1 + slip)
                            stop = entry * (1 - stop_p / 100)
                            tgt = entry * (1 + tgt_p / 100) if tgt_p else None
                            peak = entry
                            if b["c"] <= stop:          # 산 5분봉 안에서 바로 손절선 아래로 마감
                                ex, why = stop * (1 - slip), "손절"
                                break
                            peak = max(peak, b["c"])
                            continue
                        line = max(stop, peak * (1 - trail_p / 100)) if trail_p else stop
                        if b["l"] <= line:
                            ex, why = min(b["o"], line) * (1 - slip), ("손절" if line == stop else "추적매도")
                            break
                        if tgt and b["h"] >= tgt:
                            ex, why = tgt, "익절"
                            break
                        peak = max(peak, b["h"])
                    if why:
                        j = k
                    start_j = k + 1
                    five_used[0] += 1
            j = k
            if why is None:
                for j in range(start_j, last + 1):
                    b = cs[j]
                    line = max(stop, peak * (1 - trail_p / 100)) if trail_p else stop
                    if b["l"] <= line:
                        ex = (min(b["o"], line) if j > k else line) * (1 - slip)
                        why = "손절" if line == stop else "추적매도"
                        break
                    if tgt and b["h"] >= tgt:
                        ex, why = tgt, "익절"
                        break
                    peak = max(peak, b["h"])
                    if chk_h and j - k + 1 >= chk_h and peak < entry * (1 + chk_p / 100):
                        ex, why = b["c"] * (1 - slip), "힘없어정리"
                        break
            if why is None:
                j = last
                ex, why = cs[j]["c"] * (1 - slip), "시간청산"
            pct = (ex * (1 - fee) / (entry * (1 + fee)) - 1) * 100
            trades.append(dict(market=m, name=name, signalTime=cs[i]["t"], entryTime=cs[k]["t"], exitTime=cs[j]["t"],
                               entry=entry, exit=ex, stop=stop, target=tgt or "", why=why, bars=j - k + 1,
                               pct=pct, won=p["invest"] * pct / 100, r=pct / stop_p, amount=p["invest"],
                               volRatio=info["vm"], rsi=None, late=cs[k]["ts"] >= mid,
                               peakPct=(peak / entry - 1) * 100, info=info, feat=info.get("feat")))
            free_at = j + p["cooldown"]
        out[vi] = (trades, misses)
    return out


def backtest(body=None, progress=lambda d, t, m: None):
    p = params(body)
    if p["lowest"]:
        progress(0, 0, "코인 목록 불러오는 중")
        mk = dt.scanner.krw_markets()
        names = dict(mk)
        tk = dt.scanner.tickers([m for m, _ in mk])
        val = {m: float(tk.get(m, {}).get("acc_trade_price_24h") or 0) for m, _ in mk}
        pool = sorted((m for m in val if val[m] > 0 and m[4:] not in dt.STABLE), key=lambda m: val[m])[:p["topN"]]
    else:
        pool, names, val = dt._pool(dict(dt.DEFAULTS, topN=p["topN"], minValue=p["minValue"]), progress)
    progress(0, len(pool), "비트코인 1시간봉 불러오는 중")
    btc = dt.fetch("KRW-BTC", 60, p["days"] * 24 + 60)
    bcl = [x["c"] for x in btc]
    be = ema(bcl, 20)
    bends = [x["ts"] + timedelta(hours=1) for x in btc]

    def btc_at(t):
        k = bisect_right(bends, t) - 1
        if k < 24 or not be[k]:
            return None
        return ((bcl[k] / be[k] - 1) * 100, (bcl[k] / bcl[k - 24] - 1) * 100)

    now = btc[-1]["ts"]
    mid = now - timedelta(days=p["days"] / 2)
    per = {vi: ([], 0) for vi in range(len(VARIANTS))}
    used, done, skipped = 0, 0, [0]

    def quiet(m):
        """일봉으로 먼저 거름: 기간 동안 하루 거래대금이 한 번도 10억 아래로 안 내려간 코인은
        '터지기 전 24시간 3억↓' 조건을 만족할 수 없어서 1시간봉을 안 불러옴 (시간 절약)"""
        try:
            ds = dt.fetch_days(m, p["days"] + 3)
        except Exception:
            return True
        vals = [x["c"] * x["v"] for x in ds[-(p["days"] + 1):]]
        return not vals or min(vals) < 1e9

    def one(m):
        if not quiet(m):
            return "skip"
        cs = dt.fetch(m, 60, p["days"] * 24 + 520)
        if len(cs) < 700:
            return None
        return _coin(cs, p, mid, m, names.get(m, m), btc_at)

    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(one, m): m for m in pool}
        for fu in as_completed(futs):
            done += 1
            progress(done, len(pool), f"{names.get(futs[fu], futs[fu])} 계산 중")
            try:
                r = fu.result()
            except Exception:
                r = None
            if r is None:
                continue
            if r == "skip":
                skipped[0] += 1
                continue
            used += 1
            for vi, (ts, ms) in r.items():
                per[vi] = (per[vi][0] + ts, per[vi][1] + ms)

    k = int(p["capital"] // p["invest"]) if p["capital"] else 0
    rank = {m: val.get(m, 0) for m in pool}
    start = now - timedelta(days=p["days"])
    qs = [(start + timedelta(days=p["days"] * q / 4)).strftime("%Y-%m-%dT%H") for q in range(5)]
    qs[-1] = "9999"
    qe = list(zip(qs, qs[1:]))
    variants, all_trades = [], {}
    for vi, v in enumerate(VARIANTS):
        ts = dt.cap_open(per[vi][0], k, rank)
        ts.sort(key=lambda t: t["entryTime"])
        sm = dt.summarize(ts) if ts else {}
        variants.append(dict(name=vname(v), trades=len(ts), misses=per[vi][1],
                             winRate=sm.get("winRate", 0), totalWon=sm.get("totalWon", 0),
                             maxDDWon=sm.get("maxDDWon", 0), pfWon=sm.get("pfWon"), avgWon=sm.get("avgWon", 0),
                             firstWon=sum(t["won"] for t in ts if not t["late"]),
                             secondWon=sum(t["won"] for t in ts if t["late"]),
                             exits=sm.get("exitsAll", {}),
                             perMonth=round(len(ts) / (p["days"] / 30.4), 1),
                             quarters=[round(sum(t["won"] for t in ts if a <= t["entryTime"] < b)) for a, b in qe],
                             noTop5=sum(sorted(t["won"] for t in ts)[:-5]) if len(ts) > 5 else 0,
                             stressWon=sum(t["won"] for t in ts) - len(ts) * p["invest"] * 0.01,
                             bigWins=sum(1 for t in ts if t["pct"] >= 20)))
        all_trades[vi] = ts
    ok = [i for i, v in enumerate(variants) if v["firstWon"] > 0 and v["secondWon"] > 0 and v["trades"] >= 10]
    best = max(ok or range(len(variants)), key=lambda i: min(variants[i]["firstWon"], variants[i]["secondWon"]))
    return dict(params=p, coins=used, skipped=skipped[0], mid=mid.strftime("%Y-%m-%d"),
                quarterNames=[f"{a[:10]}~" for a, _ in qe],
                variants=variants, best=best, bestName=variants[best]["name"], tradesName=variants[best]["name"],
                trades=all_trades[best],
                lossStudy=dict(pump.loss_study(all_trades[best], SP_EDGES), name=variants[best]["name"]),
                poolNote=("거래대금 낮은 순 " if p["lowest"] else "거래대금 높은 순 ") + str(p["topN"]) + "개")
