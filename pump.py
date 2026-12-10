"""급등 전조 분석: 지난 1년 동안 급등하기 직전(신호 시점)의 모습이 평소와 무엇이 달랐는지 찾기.

방법
- 코인마다 1시간봉 1년치를 받아서, 매 시간을 '표본'으로 봄 (3시간마다 하나씩)
- 그 시점부터 다음 N시간 안에 고가가 +급등% 이상 가면 '급등 직전'으로 표시
- 특징(거래량, 볼린저 폭, 고점 거리 등)을 구간으로 나눠
  구간별 급등 확률 ÷ 평균 급등 확률 = '배수'(lift)를 계산
- 1~6월(앞쪽)과 7~12월(뒤쪽)로 나눠서 양쪽 다 배수가 높은 구간만 믿음
"""
from datetime import timedelta
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor, as_completed

import daytrade as dt
from scanner import ema, sma

DEFAULTS = dict(
    days=365, topN=60, minValue=1e9,
    pumpPct=30.0,     # 급등 기준: 다음 몇 시간 안에 고가가 지금 종가보다 이 % 이상 (하니엉아 기준 30%)
    pumpHours=72,     # 몇 시간 안에 (30%는 하루 안에 드물어서 3일로)
    maxDrop=5.0,      # 급등 전에 이 %보다 많이 먼저 빠지면 제외 (손절 안 당하고 탈 수 있는 급등만)
    step=3,           # 몇 시간마다 표본을 뽑을지
)

# 특징별 구간 경계 (사람이 읽기 쉬운 고정 경계)
EDGES = {
    "거래량추세(6h/하루평균)": [0.5, 0.8, 1.0, 1.3, 1.8, 2.5],
    "거래량배수(지금봉/20봉)": [0.5, 1.0, 1.5, 2.0, 3.0, 5.0],
    "24h거래대금/7일평균": [0.5, 0.8, 1.0, 1.3, 2.0, 3.0],
    "볼린저폭%": [2, 3, 4, 6, 8, 12],
    "볼린저폭 순위(최근5일중)": [0.1, 0.2, 0.4, 0.6, 0.8],
    "20봉고점거리%": [-8, -5, -3, -1.5, -0.5, 0],
    "72봉고점거리%": [-15, -10, -6, -3, -1, 0],
    "RSI": [35, 45, 50, 55, 60, 65, 70],
    "EMA20거리%": [-3, -1.5, 0, 1, 2, 4],
    "EMA20-50거리%": [-3, -1, 0, 1, 2, 4],
    "24h등락%": [-6, -3, -1, 0, 1, 3, 6, 10],
    "7일등락%": [-15, -8, -3, 0, 3, 8, 15, 30],
    "24h변동폭%": [3, 4, 6, 8, 12, 18],
    "일봉EMA20거리%": [-15, -8, -3, 0, 3, 8, 15],
    "비트코인1시간EMA거리%": [-1.5, -0.5, 0, 0.5, 1, 2],
    "비트코인24h등락%": [-4, -2, -0.5, 0.5, 2, 4],
    "비트코인대비강도%p": [-5, -2, -0.5, 0.5, 2, 5],
    "저점높이기(최근12봉)": [1, 2, 3, 4, 6],
    "알림시각(시)": [3, 6, 9, 12, 15, 18, 21],
}


# 급등 추종 후보 조합 (거래대금 급증 + 상승 힘)
COMBOS = [
    ("거래대금 2배↑", lambda f: f["24h거래대금/7일평균"] >= 2),
    ("거래대금 2배↑ + RSI 60↑", lambda f: f["24h거래대금/7일평균"] >= 2 and f["RSI"] >= 60),
    ("거래대금 2배↑ + 신고가(20봉)", lambda f: f["24h거래대금/7일평균"] >= 2 and f["20봉고점거리%"] >= 0),
    ("거래대금 2배↑ + EMA20-50 1%↑", lambda f: f["24h거래대금/7일평균"] >= 2 and f["EMA20-50거리%"] >= 1),
    ("거래대금 2배↑ + RSI 60↑ + 저점높이기 2↑", lambda f: f["24h거래대금/7일평균"] >= 2 and f["RSI"] >= 60 and f["저점높이기(최근12봉)"] >= 2),
    ("거래대금 2배↑ + 거래량추세 1.8↑", lambda f: f["24h거래대금/7일평균"] >= 2 and f["거래량추세(6h/하루평균)"] >= 1.8),
    ("거래대금 2배↑ + 신고가 + RSI 60↑", lambda f: f["24h거래대금/7일평균"] >= 2 and f["20봉고점거리%"] >= 0 and f["RSI"] >= 60),
    ("7일 +15%↑ + 거래대금 1.3배↑", lambda f: f["7일등락%"] >= 15 and f["24h거래대금/7일평균"] >= 1.3),
    ("RSI 65↑ + 저점높이기 3↑", lambda f: f["RSI"] >= 65 and f["저점높이기(최근12봉)"] >= 3),
    ("볼린저 수축(하위 20%) + 거래량추세 1.8↑", lambda f: f["볼린저폭 순위(최근5일중)"] < 0.2 and f["거래량추세(6h/하루평균)"] >= 1.8),
]


def params(body=None):
    p = dict(DEFAULTS)
    for k, v in (body or {}).items():
        if k in p:
            try:
                p[k] = type(p[k])(float(v)) if not isinstance(p[k], float) else float(v)
            except (TypeError, ValueError):
                pass
    p["days"] = max(30, min(int(p["days"]), 400))
    p["topN"] = max(5, min(int(p["topN"]), 120))
    p["step"] = max(1, int(p["step"]))
    return p


def _bin(edges, x):
    return bisect_right(edges, x)


def _label(edges, k):
    if k == 0:
        return f"< {edges[0]}"
    if k == len(edges):
        return f"≥ {edges[-1]}"
    return f"{edges[k - 1]} ~ {edges[k]}"


def features(cs, i, cl, vo, e20, e50, e480, va, rs, btc_at):
    c = cl[i]
    if c <= 0:
        return None
    f = {}
    v6 = sum(vo[i - 5:i + 1])
    v24 = sum(vo[i - 23:i + 1])
    f["거래량추세(6h/하루평균)"] = v6 / (v24 / 4) if v24 else None
    f["거래량배수(지금봉/20봉)"] = vo[i] / va[i] if va[i] else None
    v168 = sum(vo[i - 167:i + 1]) if i >= 167 else None
    f["24h거래대금/7일평균"] = v24 / (v168 / 7) if v168 else None
    w = cl[i - 19:i + 1]
    m = sum(w) / 20
    sd = (sum((x - m) ** 2 for x in w) / 20) ** 0.5
    bw = 4 * sd / m * 100 if m else None
    f["볼린저폭%"] = bw
    # 최근 5일(120봉) 동안 볼린저 폭 중 지금이 몇 번째로 좁은지 (0=가장 좁음)
    hist = []
    for k in range(max(20, i - 119), i + 1, 6):
        ww = cl[k - 19:k + 1]
        mm = sum(ww) / 20
        hist.append((sum((x - mm) ** 2 for x in ww) / 20) ** 0.5 / mm if mm else 0)
    cur = sd / m if m else 0
    f["볼린저폭 순위(최근5일중)"] = sum(1 for x in hist if x < cur) / len(hist) if hist else None
    f["20봉고점거리%"] = (c / max(x["h"] for x in cs[i - 20:i]) - 1) * 100
    f["72봉고점거리%"] = (c / max(x["h"] for x in cs[i - 72:i]) - 1) * 100
    f["RSI"] = rs[i]
    f["EMA20거리%"] = (c / e20[i] - 1) * 100 if e20[i] else None
    f["EMA20-50거리%"] = (e20[i] / e50[i] - 1) * 100 if e50[i] else None
    f["24h등락%"] = (c / cl[i - 24] - 1) * 100
    f["7일등락%"] = (c / cl[i - 168] - 1) * 100 if i >= 168 else None
    look = cs[i - 23:i + 1]
    f["24h변동폭%"] = (max(x["h"] for x in look) - min(x["l"] for x in look)) / c * 100
    f["일봉EMA20거리%"] = (c / e480[i] - 1) * 100 if e480[i] else None
    b = btc_at(cs[i]["ts"] + timedelta(hours=1))
    if b:
        f["비트코인1시간EMA거리%"], f["비트코인24h등락%"] = b
        f["비트코인대비강도%p"] = f["24h등락%"] - b[1] if b[1] is not None else None
    # 최근 12봉 동안 4봉 묶음 저점이 연속으로 높아진 횟수 (계단식 상승)
    lows = [min(x["l"] for x in cs[k:k + 4]) for k in range(i - 23, i + 1, 4)]
    hl = 0
    for a_, b_ in zip(lows, lows[1:]):
        hl = hl + 1 if b_ > a_ else 0
    f["저점높이기(최근12봉)"] = hl
    f["알림시각(시)"] = (cs[i]["ts"] + timedelta(hours=1)).hour
    return f


def study(body=None, progress=lambda d, t, m: None):
    p = params(body)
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

    H = p["pumpHours"]
    total_bars = p["days"] * 24
    cut = btc[-1]["ts"] - timedelta(days=p["days"]) if btc else None
    mid = btc[-1]["ts"] - timedelta(days=p["days"] / 2) if btc else None

    # 통계: feature -> bin -> [표본(앞,뒤), 급등(앞,뒤)]
    stats = {k: {} for k in EDGES}
    base = [0, 0, 0, 0, 0, 0]    # 표본 앞/뒤, 급등 앞/뒤, 급락 앞/뒤
    combo = {}
    events = []

    def one(m):
        cs = dt.fetch(m, 60, total_bars + 520)
        out = []
        if len(cs) < 600:
            return out, []
        cl = [x["c"] for x in cs]
        vo = [x["v"] for x in cs]
        e20, e50, e480 = ema(cl, 20), ema(cl, 50), ema(cl, 480)
        va = sma(vo, 20)
        rs = dt.rsi_series(cl, 14)
        blk = dt.gap_block(cs)
        evs, last_ev = [], -10 ** 9
        start = 500
        for i in range(start, len(cs) - H):
            if blk[i] or cs[i].get("filled") or (cut and cs[i]["ts"] < cut):
                continue
            c = cl[i]
            fut = cs[i + 1:i + 1 + H]
            hi_k = max(range(len(fut)), key=lambda k: fut[k]["h"])
            gain = (fut[hi_k]["h"] / c - 1) * 100
            dip = (min(x["l"] for x in fut[:hi_k + 1]) / c - 1) * 100
            pump = gain >= p["pumpPct"] and dip > -p["maxDrop"]
            lo_k = min(range(len(fut)), key=lambda k: fut[k]["l"])
            fall = (fut[lo_k]["l"] / c - 1) * 100
            pre_up = (max(x["h"] for x in fut[:lo_k + 1]) / c - 1) * 100
            dump = fall <= -p["pumpPct"] and pre_up < p["maxDrop"]
            if pump and i - last_ev > H:
                evs.append(dict(market=m, name=names.get(m, m), time=cs[i]["t"], gain=gain, dip=dip,
                                hours=hi_k + 1))
                last_ev = i
            if i % p["step"]:
                continue
            f = features(cs, i, cl, vo, e20, e50, e480, va, rs, btc_at)
            if f:
                out.append((cs[i]["ts"] >= mid, pump, dump, f))
        return out, evs

    done = 0
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(one, m): m for m in pool}
        for fu in as_completed(futs):
            done += 1
            progress(done, len(pool), f"{names.get(futs[fu], futs[fu])} 분석 중")
            try:
                rows, evs = fu.result()
            except Exception:
                continue
            events.extend(evs)
            for late, pump, dump, f in rows:
                h = 1 if late else 0
                base[h] += 1
                base[2 + h] += 1 if pump else 0
                base[4 + h] += 1 if dump else 0
                for k, edges in EDGES.items():
                    x = f.get(k)
                    if x is None:
                        continue
                    b = _bin(edges, x)
                    s = stats[k].setdefault(b, [0, 0, 0, 0, 0, 0])
                    s[h] += 1
                    s[2 + h] += 1 if pump else 0
                    s[4 + h] += 1 if dump else 0
                for name, fn in COMBOS:
                    try:
                        ok = fn(f)
                    except TypeError:
                        ok = False
                    if ok:
                        s = combo.setdefault(name, [0, 0, 0, 0, 0, 0])
                        s[h] += 1
                        s[2 + h] += 1 if pump else 0
                        s[4 + h] += 1 if dump else 0

    rate = lambda n, k: k / n if n else 0
    n_all = base[0] + base[1]
    r_all, d_all = rate(n_all, base[2] + base[3]), rate(n_all, base[4] + base[5])
    r_a, r_b = rate(base[0], base[2]), rate(base[1], base[3])
    d_a, d_b = rate(base[0], base[4]), rate(base[1], base[5])

    def row(s):
        n, e, d = s[0] + s[1], s[2] + s[3], s[4] + s[5]
        pr, dr = rate(n, e), rate(n, d)
        # 방향 점수: (급등확률 - 급락확률) 을 평소와 비교. 0보다 크면 오를 쪽으로 기운 자리
        edge = (pr - dr) - (r_all - d_all)
        ea = (rate(s[0], s[2]) - rate(s[0], s[4])) - (r_a - d_a) if s[0] >= 50 else None
        eb = (rate(s[1], s[3]) - rate(s[1], s[5])) - (r_b - d_b) if s[1] >= 50 else None
        return dict(samples=n, pumps=e, dumps=d, rate=pr * 100, dumpRate=dr * 100,
                    lift=pr / r_all if r_all else None,
                    liftA=rate(s[0], s[2]) / r_a if r_a and s[0] >= 50 else None,
                    liftB=rate(s[1], s[3]) / r_b if r_b and s[1] >= 50 else None,
                    edge=edge * 100, edgeA=ea * 100 if ea is not None else None,
                    edgeB=eb * 100 if eb is not None else None)
    table = []
    for k, edges in EDGES.items():
        for b in sorted(stats[k]):
            s = stats[k][b]
            if s[0] + s[1] < 100:
                continue
            table.append(dict(feature=k, bin=_label(edges, b), **row(s)))
    combos = [dict(feature="조합", bin=name, **row(combo[name])) for name, _ in COMBOS if name in combo]
    events.sort(key=lambda x: -x["gain"])
    return dict(params=p, coins=len(pool), samples=base[0] + base[1], pumpSamples=base[2] + base[3],
                baseRate=r_all * 100, baseA=r_a * 100, baseB=r_b * 100, dumpRate=d_all * 100,
                combos=combos,
                events=events[:300], eventCount=len(events), table=table)


# ───────── 급등주 검색 (실시간, 단타 검색과 따로) ─────────
LIVE_DEFAULTS = dict(topN=60, minValue=1e9, minScore=2, maxShow=5)

# 30% 급등 분석(1년, 59개 코인)에서 앞·뒤 절반 모두 강했던 조건
LIVE_RULES = [
    ("거래대금 2배↑", lambda f: f["24h거래대금/7일평균"] is not None and f["24h거래대금/7일평균"] >= 2),
    ("RSI 60↑", lambda f: f["RSI"] is not None and f["RSI"] >= 60),
    ("정배열(EMA20>EMA50 1%↑)", lambda f: f["EMA20-50거리%"] is not None and f["EMA20-50거리%"] >= 1),
    ("7일 +15~30%", lambda f: f["7일등락%"] is not None and 15 <= f["7일등락%"] < 30),
    ("저점 높이기 2↑", lambda f: f["저점높이기(최근12봉)"] >= 2),
]


def live_params(body=None):
    p = dict(LIVE_DEFAULTS)
    for k, v in (body or {}).items():
        if k in p:
            try:
                p[k] = float(v) if isinstance(p[k], float) else int(float(v))
            except (TypeError, ValueError):
                pass
    p["topN"] = max(5, min(int(p["topN"]), 120))
    return p


def live(body=None, progress=lambda d, t, m: None):
    p = live_params(body)
    pool, names, val = dt._pool(dict(dt.DEFAULTS, topN=p["topN"], minValue=p["minValue"]), progress)
    progress(0, len(pool), "비트코인 1시간봉 불러오는 중")
    btc = dt.fetch("KRW-BTC", 60, 260)
    bcl = [x["c"] for x in btc]
    be = ema(bcl, 20)
    bends = [x["ts"] + timedelta(hours=1) for x in btc]

    def btc_at(t):
        k = bisect_right(bends, t) - 1
        if k < 24 or not be[k]:
            return None
        return ((bcl[k] / be[k] - 1) * 100, (bcl[k] / bcl[k - 24] - 1) * 100)

    def one(m):
        cs = dt.fetch(m, 60, 560)
        if len(cs) < 200:
            return None
        cl = [x["c"] for x in cs]
        vo = [x["v"] for x in cs]
        e20, e50, e480 = ema(cl, 20), ema(cl, 50), ema(cl, 480)
        va = sma(vo, 20)
        rs = dt.rsi_series(cl, 14)
        i = len(cs) - 1                       # 마감된 마지막 1시간봉
        f = features(cs, i, cl, vo, e20, e50, e480, va, rs, btc_at)
        if not f:
            return None
        hits = [name for name, fn in LIVE_RULES if fn(f)]
        core = "거래대금 2배↑" in hits and "RSI 60↑" in hits
        warn = []
        if f["7일등락%"] is not None and f["7일등락%"] >= 30:
            warn.append("7일 +30%↑ 이미 많이 오름")
        if f["일봉EMA20거리%"] is not None and f["일봉EMA20거리%"] >= 15:
            warn.append("일봉 과열")
        if f["24h등락%"] >= 10:
            warn.append("24시간 +10%↑ 추격 주의")
        return dict(market=m, symbol=m[4:], name=names.get(m, m), time=cs[i]["t"], close=cl[i],
                    score=len(hits), core=core, hits=hits, warn=warn,
                    volRatio=f["24h거래대금/7일평균"], rsi=f["RSI"], trend=f["EMA20-50거리%"],
                    chg24=f["24h등락%"], chg7d=f["7일등락%"], dGap=f["일봉EMA20거리%"],
                    toHigh20=f["20봉고점거리%"], value24h=val.get(m, 0))

    rows, done = [], 0
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(one, m): m for m in pool}
        for fu in as_completed(futs):
            done += 1
            progress(done, len(pool), f"{names.get(futs[fu], futs[fu])} 확인 중")
            try:
                r = fu.result()
            except Exception:
                r = None
            if r:
                rows.append(r)
    rows.sort(key=lambda r: (-r["core"], -r["score"], -(r["volRatio"] or 0)))
    b = btc_at(btc[-1]["ts"] + timedelta(hours=1)) if btc else None
    return dict(time=dt.scanner.now_kst() if hasattr(dt, "scanner") else None, params=p, coins=len(pool),
                rows=rows, btcGap=b[0] if b else None, btc24=b[1] if b else None,
                rules=[n for n, _ in LIVE_RULES])
