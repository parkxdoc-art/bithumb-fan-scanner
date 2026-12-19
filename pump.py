"""급등 전조 분석: 지난 1년 동안 급등하기 직전(신호 시점)의 모습이 평소와 무엇이 달랐는지 찾기.

방법
- 코인마다 1시간봉 1년치를 받아서, 매 시간을 '표본'으로 봄 (3시간마다 하나씩)
- 그 시점부터 다음 N시간 안에 고가가 +급등% 이상 가면 '급등 직전'으로 표시
- 특징(거래량, 볼린저 폭, 고점 거리 등)을 구간으로 나눠
  구간별 급등 확률 ÷ 평균 급등 확률 = '배수'(lift)를 계산
- 1~6월(앞쪽)과 7~12월(뒤쪽)로 나눠서 양쪽 다 배수가 높은 구간만 믿음
"""
from datetime import datetime, timedelta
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
# 지정가 = 신호봉 종가 × (1 + LIVE_BUF%). 업비트 백테(2차)에서 '종가 -2% + 볼린저폭 12 미만'만 엄격 기준 통과
LIVE_BUF = -2.0 if dt.scanner.UPBIT else 0.5
UPBIT_BBW_MAX = 12
# 업비트 3차: RSI 70↑ 강한 신호는 금액 2배일 때만 엄격 기준 통과 + 효율(번 돈 ÷ 최대 손실)도 가장 좋음
LIVE_BIG_RSI = 70 if dt.scanner.UPBIT else None
# 업비트 4차: 익절 +12%가 +15%와 수익은 같고 승률·구간 고르기·큰 수익 의존도가 조금 나음
LIVE_TGT = 15   # 업비트도 +15%: 'RSI 70↑ 100만 + 익절 +15%'가 백테로 확인된 조합   # 업비트: RSI 70↑ 강한 신호는 100만 원 (모의매수로 지켜보는 중)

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

        def sig(k):
            f = features(cs, k, cl, vo, e20, e50, e480, va, rs, btc_at)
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
            mk = macro.near(cs[k]["ts"] + timedelta(hours=1))   # 빗썸·업비트 둘 다 (업비트 12/16: 최대 손실 구간 -41만→-30만)
            if mk:
                warn.append(f"{macro.label(*mk)} 발표 전후 (24시간 전~6시간 후는 안 삼)")
            # 빗썸 12/16 백테: 최근 6시간 거래량이 하루 평균의 0.8배 미만이면 안 삼 → 승률 38.8→43.6%, 수익↑, 최대 손실 구간↓
            if not dt.scanner.UPBIT and f.get("거래량추세(6h/하루평균)") is not None and f["거래량추세(6h/하루평균)"] < 0.8:
                warn.append(f"최근 6시간 거래량 줄어드는 중 ({f['거래량추세(6h/하루평균)']:.1f}배, 0.8배 필요)")
            if dt.scanner.UPBIT and f.get("볼린저폭%") is not None and f["볼린저폭%"] >= UPBIT_BBW_MAX:
                warn.append(f"볼린저폭 {f['볼린저폭%']:.0f}% (12↑ 너무 출렁임)")
            return f, hits, core, warn

        got = sig(i)
        if not got:
            return None
        k, (f, hits, core, warn) = i, got
        recent = None
        if not (core and not warn):
            # 지정가는 3시간 유지 → 1~2시간 전 봉에서 신호가 났으면 그 신호가 아직 살아 있음 (텔레그램 알림과 화면을 맞춤)
            for back in (1, 2):
                j = i - back
                g = sig(j) if j > 200 else None
                if g and g[2] and not g[3]:
                    lim = cl[j] * (1 + LIVE_BUF / 100)
                    k, (f, hits, core, warn) = j, g
                    recent = dict(hours=back, now=cl[i], left=3 - back,
                                  filled=min(cs[q]["l"] for q in range(j + 1, i + 1)) <= lim)
                    break
        return dict(market=m, symbol=m[4:], name=names.get(m, m), time=cs[k]["t"], close=cl[k], recent=recent,
                    score=len(hits), core=core, hits=hits, warn=warn,
                    volRatio=f["24h거래대금/7일평균"], rsi=f["RSI"], trend=f["EMA20-50거리%"],
                    chg24=f["24h등락%"], chg7d=f["7일등락%"], dGap=f["일봉EMA20거리%"],
                    toHigh20=f["20봉고점거리%"], bbw=f.get("볼린저폭%"), value24h=val.get(m, 0))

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
                rules=[n for n, _ in LIVE_RULES], buf=LIVE_BUF, bigRsi=LIVE_BIG_RSI, tgt=LIVE_TGT)


# ───────── 급등주 기준 백테스트 (급등주 탭 기준 그대로 1년 돌려보기) ─────────
BT_DEFAULTS = dict(
    days=365, topN=60, minValue=1e9,
    invest=500000 if dt.scanner.UPBIT else 1500000, capital=3000000,   # 빗썸 급등주: 150만 × 2칸 (12/16 금액 비교)
    feePct=0.04, slipPct=0.05,
    limitBuffer=0.5,   # 지정가 = 신호봉 종가 × (1 + 이 %)
    limitWait=3,       # 몇 시간 안에 안 채워지면 취소
    hourFrom=6, hourTo=23, weekendOff=True,
    cooldown=24,       # 같은 코인 청산 뒤 몇 시간 쉼
)

# (이름, 규칙, 손절%, 익절%(0=없음), 고점대비 추적%(0=없음), 최대 보유 시간[, 확인 시간, 그때까지 최고 %])
# 확인 시간: 산 뒤 그 시간 동안 고가가 한 번도 +%에 못 가면 그 시각 종가에 정리
BT_VARIANTS = [
    ("손절 -5% · 익절 +15% · 최대 3일", "core", 5, 15, 0, 72),
    ("손절 -5% · 익절 +30% · 최대 3일", "core", 5, 30, 0, 72),
    ("손절 -5% · 익절 +10% · 최대 2일", "core", 5, 10, 0, 48),
    ("손절 -3% · 익절 +10% · 최대 1일", "core", 3, 10, 0, 24),
    ("손절 -5% · 고점에서 -8% 빠지면 매도 · 최대 3일", "core", 5, 0, 8, 72),
    ("손절 -7% · 고점에서 -12% 빠지면 매도 · 최대 5일", "core", 7, 0, 12, 120),
    ("손절 -5% · 하루 들고 있다가 매도", "core", 5, 0, 0, 24),
    ("손절 -5% · 익절 +15% · 하루 안에 +5% 못 가면 정리", "core", 5, 15, 0, 72, 24, 5),
    ("손절 -5% · 익절 +15% · 12시간 안에 +3% 못 가면 정리", "core", 5, 15, 0, 72, 12, 3),
    ("손절 -7% · 고점 -12% 매도 · 하루 안에 +5% 못 가면 정리", "core", 7, 0, 12, 120, 24, 5),
    ("손절 -5% · 익절 +15% · 12시간 안에 +3% 못 가면 정리 (밤이면 아침에 확인)", "core", 5, 15, 0, 72, 12, 3, True),
    ("12시간 +3% 정리 + 비트코인 1시간 EMA20 위일 때만", "core_btc", 5, 15, 0, 72, 12, 3),
    ("12시간 +3% 정리 + 비트코인 24시간 -2%보다 덜 빠졌을 때만", "core_btc24", 5, 15, 0, 72, 12, 3),
    ("최종 후보: 12시간 +3% 정리(밤이면 아침에) + 비트코인 24시간 -2%보다 덜 빠졌을 때만", "core_btc24", 5, 15, 0, 72, 12, 3, True),
    ("확인: 최종 후보를 알림 1시간 늦게 보고 주문했다면", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"delay": 1}),
    ("최종 규칙: 최종 후보 + 그때 24시간 거래대금 10억↑ (실제 검색과 같음)", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9}),
    ("시험: 최종 규칙 + 볼린저 폭이 최근 5일 중 넓은 편(상위 40%)일 때만", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "bbRankMin": 0.6}),
    ("시험: 최종 규칙 + 거래대금 3배 미만일 때만", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "vrMax": 3}),
    ("시험: 최종 규칙 + 지정가를 종가 -1%로 (조금 눌릴 때 사기)", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "buf": -1}),
    ("시험: 최종 규칙 + 지정가를 종가 -2%로 (더 눌릴 때 사기)", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "buf": -2}),
    ("시험: 최종 규칙 + 낮 12~15시 알림은 안 삼", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15)}),
    ("손절필요 A: 최종 규칙(12~15시 뺌) + 1시간 종가가 EMA20 아래 & 매수가 아래면 정리", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "A"}),
    ("손절필요 B: 최종 규칙(12~15시 뺌) + 매수가 -3% 아래 마감 & 거래량 줄면 정리", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "B"}),
    ("손절필요 C: 최종 규칙(12~15시 뺌) + 비트코인 24시간 -2% 이하로 빠지면 정리", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C"}),
    ("손절필요 D: 최종 규칙(12~15시 뺌) + 산 뒤 6시간 동안 매수가 위로 못 가면 정리", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "D"}),
    ("다시 사기 비교: 손절필요 C + 판 뒤 바로 다시 살 수 있음 (쉬는 시간 0)", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "cd": 0}),
    ("다시 사기 비교: 손절필요 C + 판 뒤 12시간 쉬기", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "cd": 12}),
    ("다시 사기 비교: 손절필요 C + 판 뒤 48시간 쉬기", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "cd": 48}),
    # ── 승률 올리기 시험 (12/16 손절 원인 표에서 손해가 몰린 구간 빼기) — 기준은 손절필요 C ──
    ("승률↑ 1: 손절필요 C + 비트코인 1시간 EMA20 위(거리 0%↑)일 때만", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "fmin": {"비트코인1시간EMA거리%": 0}}),
    ("승률↑ 2: 손절필요 C + 24시간 거래대금 20억↑", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 2e9, "skipH": (12, 15), "exit": "C"}),
    ("승률↑ 3: 손절필요 C + 3시간 +6% 이상 이미 오른 건 안 삼", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "fmax": {"3시간 등락%": 6}}),
    ("승률↑ 4: 손절필요 C + 최근 6시간 거래량이 하루 평균의 0.8배↑", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "fmin": {"거래량추세(6h/하루평균)": 0.8}}),
    ("승률↑ 1+2: 비트코인 EMA20 위 + 거래대금 20억↑", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 2e9, "skipH": (12, 15), "exit": "C", "fmin": {"비트코인1시간EMA거리%": 0}}),
    ("승률↑ 1+2+3: 위 + 3시간 +6% 이상은 안 삼", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 2e9, "skipH": (12, 15), "exit": "C", "fmin": {"비트코인1시간EMA거리%": 0}, "fmax": {"3시간 등락%": 6}}),
    ("승률↑ 4+2: 거래량 0.8배↑ + 거래대금 20억↑", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 2e9, "skipH": (12, 15), "exit": "C", "fmin": {"거래량추세(6h/하루평균)": 0.8}}),
    ("승률↑ 4+3: 거래량 0.8배↑ + 3시간 +6% 이상은 안 삼", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "fmin": {"거래량추세(6h/하루평균)": 0.8}, "fmax": {"3시간 등락%": 6}}),
    ("승률↑ 4(1.0배): 최근 6시간 거래량이 하루 평균의 1.0배↑", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "fmin": {"거래량추세(6h/하루평균)": 1.0}}),
    ("승률↑ 4(0.6배): 최근 6시간 거래량이 하루 평균의 0.6배↑", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "fmin": {"거래량추세(6h/하루평균)": 0.6}}),
    ("밤 정리 비교 기준: 승률↑ 4 (지금 빗썸 규칙)", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "fmin": {"거래량추세(6h/하루평균)": 0.8}}),
    ("지표 A: 지금 규칙 + CPI·고용·FOMC 발표 6시간 전~2시간 후 새로 안 삼", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "fmin": {"거래량추세(6h/하루평균)": 0.8}, "macro": {"kinds": ("CPI", "고용", "FOMC"), "pre": 6, "post": 2}}),
    ("지표 B: A + 발표 1시간 전에 들고 있는 것도 정리 (무포지션)", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "fmin": {"거래량추세(6h/하루평균)": 0.8}, "macro": {"kinds": ("CPI", "고용", "FOMC"), "pre": 6, "post": 2, "close": True}}),
    ("지표 C: B를 넓게 — 발표 24시간 전~6시간 후 안 삼 + 1시간 전 정리", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "fmin": {"거래량추세(6h/하루평균)": 0.8}, "macro": {"kinds": ("CPI", "고용", "FOMC"), "pre": 24, "post": 6, "close": True}}),
    ("지표 D: B를 CPI·FOMC만 (고용 발표는 그냥 둠)", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "fmin": {"거래량추세(6h/하루평균)": 0.8}, "macro": {"kinds": ("CPI", "FOMC"), "pre": 6, "post": 2, "close": True}}),
    ("밤 정리 A: 지금 규칙 + 밤 12시에 들고 있으면 무조건 정리", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "fmin": {"거래량추세(6h/하루평균)": 0.8}, "night": "all"}),
    ("밤 정리 B: 지금 규칙 + 밤 12시에 손실 중이면 정리 (수익 중이면 들고 감)", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "fmin": {"거래량추세(6h/하루평균)": 0.8}, "night": "loss"}),
    ("밤 정리 C: 지금 규칙 + 밤 12시에 +3% 미만이면 정리", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "fmin": {"거래량추세(6h/하루평균)": 0.8}, "night": "lt3"}),
    ("승률↑ 본절: 손절필요 C + +5% 오르면 손절가를 매수가로", "core_btc24", 5, 15, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "be": 5}),
    ("승률↑ 익절 +10%: 손절필요 C에서 익절만 +10%로", "core_btc24", 5, 10, 0, 72, 12, 3, True, {"minVal": 1e9, "skipH": (12, 15), "exit": "C"}),
] + [
    # ── 12/19 주말 시험: 지금 빗썸 규칙(지표 C)에 주말도 사기 — 비트코인 24시간이 이만큼 오를 때만 ──
    (f"주말 시험: {_t} · " + ("주말 전부" if _b is None else f"주말엔 비트코인 24시간 +{_b}%↑일 때만"), "core_btc24", 5, 15, 0, 72, 12, 3, True,
     {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "fmin": {"거래량추세(6h/하루평균)": 0.8},
      "macro": {"kinds": ("CPI", "고용", "FOMC"), "pre": 24, "post": 6, "close": True}, "wk": (_m, _b)})
    for _m, _t in (("all", "평일+주말"), ("only", "주말만")) for _b in (None, 1, 2, 3, 5)
] + [
    ("참고: 경고 무시(이미 오른 코인도 삼) · 손절 -5% · 익절 +15%", "nowarn", 5, 15, 0, 72),
    ("참고: 거래대금 2배만(RSI 안 봄) · 손절 -5% · 익절 +15%", "vol", 5, 15, 0, 72),
]

# ── 업비트 전용 실험 (EXCHANGE=upbit 일 때만): 빗썸 최종 규칙(손절필요 C) + 업비트 결과에서 보인 실마리 ──
_UC = {"minVal": 1e9, "skipH": (12, 15), "exit": "C"}
_U = ("core_btc24", 5, 15, 0, 72, 12, 3, True)
_MC = {"kinds": ("CPI", "고용", "FOMC"), "pre": 24, "post": 6, "close": True}
_UF = dict(_UC, fmax={"볼린저폭%": 12}, buf=-2)     # 업비트 최종 (지정가 -2% + 볼린저폭 12 미만)
UPBIT_VARIANTS = [
    ("업비트 최종: 지정가 종가 -2% + 볼린저폭 12 미만 (익절 +15%)", *_U, dict(_UF)),
    ("승률 올리기: +3% 오르면 손절가를 매수가로 (본절)", *_U, dict(_UF, be=3)),
    ("승률 올리기: +5% 오르면 본절", *_U, dict(_UF, be=5)),
    ("승률 올리기: +8% 오르면 본절", *_U, dict(_UF, be=8)),
    ("승률 올리기: 익절 +10%", "core_btc24", 5, 10, 0, 72, 12, 3, True, dict(_UF)),
    ("승률 올리기: 익절 +12%", "core_btc24", 5, 12, 0, 72, 12, 3, True, dict(_UF)),
    ("승률 올리기: +5% 본절 + 익절 +12%", "core_btc24", 5, 12, 0, 72, 12, 3, True, dict(_UF, be=5)),
    ("다시 사기 비교: 업비트 최종 + 판 뒤 바로 다시 살 수 있음 (쉬는 시간 0)", *_U, dict(_UF, cd=0)),
    ("다시 사기 비교: 업비트 최종 + 판 뒤 12시간 쉬기", *_U, dict(_UF, cd=12)),
    ("다시 사기 비교: 업비트 최종 + 판 뒤 48시간 쉬기", *_U, dict(_UF, cd=48)),
    ("참고: RSI 70↑ 강한 신호는 100만 원 (금액만 키운 것)", *_U, dict(_UF, bigRsi=70)),
    # ── 12/16 빗썸에서 채택한 것들을 업비트에도 똑같이 시험 ──
    ("빗썸 따라: 업비트 최종 + 최근 6시간 거래량 0.8배↑", *_U, dict(_UF, fmin={"거래량추세(6h/하루평균)": 0.8})),
    ("빗썸 따라: 업비트 최종 + 거래량 0.6배↑", *_U, dict(_UF, fmin={"거래량추세(6h/하루평균)": 0.6})),
    ("빗썸 따라: 업비트 최종 + 거래량 1.0배↑", *_U, dict(_UF, fmin={"거래량추세(6h/하루평균)": 1.0})),
    ("빗썸 따라: 업비트 최종 + 지표 C (CPI·고용·FOMC 24시간 전~6시간 후 안 삼 + 1시간 전 정리)", *_U, dict(_UF, macro=_MC)),
    ("빗썸 따라: 업비트 최종 + 거래량 0.8배↑ + 지표 C", *_U, dict(_UF, fmin={"거래량추세(6h/하루평균)": 0.8}, macro=_MC)),
    ("빗썸 따라: 업비트 최종 + 거래량 1.0배↑ + 지표 C", *_U, dict(_UF, fmin={"거래량추세(6h/하루평균)": 1.0}, macro=_MC)),
    ("빗썸 규칙 그대로: 지정가 종가 +0.5% · 볼린저폭 제한 없음 + 거래량 0.8배↑ + 지표 C", *_U, dict(_UC, fmin={"거래량추세(6h/하루평균)": 0.8}, macro=_MC)),
    ("확인: 업비트 실전(RSI 70↑ 100만) + 지표 C", *_U, dict(_UF, bigRsi=70, macro=_MC)),
    ("밤 정리 B 비교: 업비트 최종 + 거래량 0.8배↑ + 지표 C + 밤 12시에 손실 중이면 정리", *_U, dict(_UF, fmin={"거래량추세(6h/하루평균)": 0.8}, macro=_MC, night="loss")),
] + [
    # ── 12/19 주말 시험: 업비트 실전(지표 C)에 주말도 사기 ──
    (f"주말 시험: {_t} · " + ("주말 전부" if _b is None else f"주말엔 비트코인 24시간 +{_b}%↑일 때만"), *_U, dict(_UF, bigRsi=70, macro=_MC, wk=(_m, _b)))
    for _m, _t in (("all", "평일+주말"), ("only", "주말만")) for _b in (None, 1, 2, 3, 5)
]
if dt.scanner.UPBIT:
    BT_VARIANTS = UPBIT_VARIANTS


WK_TEST = any(isinstance(v[-1], dict) and v[-1].get("wk") for v in BT_VARIANTS)   # 주말 시험이 있으면 주말 신호도 계산해 둠

import macro
MACRO = macro.EVENTS


def _near_macro(t, kinds, pre, post):
    """t(한국 시간)가 발표 pre시간 전 ~ post시간 후 사이인지"""
    return macro.near(t, kinds, pre, post) is not None


# 손절 원인 찾기용 추가 특징 (신호봉 모양)
EXTRA_EDGES = {
    "신호봉 등락%": [-1, 0, 1, 2, 3, 5],
    "신호봉 윗꼬리%(봉 길이 대비)": [10, 20, 35, 50],
    "3시간 등락%": [-1, 0, 2, 4, 6, 8],
    "24h거래대금(억)": [10, 20, 50, 100, 300],
}


def _extra(cs, i, val24):
    b = cs[i]
    rng = b["h"] - b["l"]
    return {"신호봉 등락%": (b["c"] / b["o"] - 1) * 100 if b["o"] else 0,
            "신호봉 윗꼬리%(봉 길이 대비)": (b["h"] - max(b["o"], b["c"])) / rng * 100 if rng else 0,
            "3시간 등락%": (b["c"] / cs[i - 3]["c"] - 1) * 100 if cs[i - 3]["c"] else 0,
            "24h거래대금(억)": val24 / 1e8}


def loss_study(ts, extra=None):
    """매수 순간에 이미 알 수 있던 특징으로, 진 매매가 몰린 구간을 찾음.
    'X 이상(또는 미만)은 안 샀다면' 빠지는 매매가 앞·뒤 절반 모두 손해였던 것만 후보로 봄"""
    ts = [t for t in ts if t.get("feat")]
    if not ts:
        return dict(cuts=[], bins=[])
    allE = dict(EDGES, **EXTRA_EDGES, **(extra or {}))
    A = sum(t["won"] for t in ts if not t["late"])
    B = sum(t["won"] for t in ts if t["late"])
    bins, cuts = [], []
    for k, edges in allE.items():
        if k == "알림시각(시)":
            continue
        xs = [(t["feat"].get(k), t) for t in ts if t["feat"].get(k) is not None]
        if not xs:
            continue
        for b in range(len(edges) + 1):
            g = [t for x, t in xs if _bin(edges, x) == b]
            if len(g) < 5:
                continue
            bins.append(dict(feature=k, bin=_label(edges, b), n=len(g),
                             win=sum(t["won"] > 0 for t in g) / len(g) * 100,
                             won=sum(t["won"] for t in g),
                             a=sum(t["won"] for t in g if not t["late"]),
                             b=sum(t["won"] for t in g if t["late"])))
        for e in edges:
            for side, test in (("이상", lambda x: x >= e), ("미만", lambda x: x < e)):
                g = [t for x, t in xs if test(x)]
                if len(g) < 10 or len(g) > len(ts) * 0.5:
                    continue
                ga = sum(t["won"] for t in g if not t["late"])
                gb = sum(t["won"] for t in g if t["late"])
                if ga < 0 and gb < 0:
                    cuts.append(dict(rule=f"{k} {e} {side}은 안 삼", removed=len(g),
                                     removedWin=sum(t["won"] > 0 for t in g) / len(g) * 100,
                                     removedWon=ga + gb, left=len(ts) - len(g),
                                     total=A + B - ga - gb, a=A - ga, b=B - gb,
                                     gainMin=min(-ga, -gb)))
    cuts.sort(key=lambda c: -c["gainMin"])
    return dict(trades=len(ts), total=A + B, a=A, b=B, cuts=cuts[:15], bins=bins)


def bt_params(body=None):
    p = dict(BT_DEFAULTS)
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
    p["days"] = max(30, min(int(p["days"]), 400))
    p["topN"] = max(5, min(int(p["topN"]), 120))
    p["limitWait"] = max(1, int(p["limitWait"]))
    return p


def _bt_coin(cs, p, mid, m, name, btc_at=lambda t: None):
    """코인 하나: 매 시간 급등주 기준을 검사하고, 변형마다 매매를 만듦"""
    cl = [x["c"] for x in cs]
    vo = [x["v"] for x in cs]
    e20, e50, e480 = ema(cl, 20), ema(cl, 50), ema(cl, 480)
    va = sma(vo, 20)
    rs = dt.rsi_series(cl, 14)
    blk = dt.gap_block(cs)
    pv = [0.0]
    for v in vo:
        pv.append(pv[-1] + v)
    cut = cs[-1]["ts"] - timedelta(days=p["days"])
    fee, slip = p["feePct"] / 100, p["slipPct"] / 100

    # 1) 시간마다 규칙 판정
    flags = [None] * len(cs)
    for i in range(500, len(cs) - 1):
        if blk[i] or cs[i].get("filled") or cs[i]["ts"] < cut:
            continue
        alert = cs[i]["ts"] + timedelta(hours=1)
        wkend = alert.weekday() >= 5
        if p["weekendOff"] and wkend and not WK_TEST:
            continue
        if not (p["hourFrom"] <= alert.hour < p["hourTo"]):
            continue
        v24 = pv[i + 1] - pv[i - 23]
        v168 = pv[i + 1] - pv[i - 167]
        vr = v24 / (v168 / 7) if v168 else 0
        if vr < 2:
            continue
        c = cl[i]
        rsi_ok = rs[i] is not None and rs[i] >= 60
        warn = ((c / cl[i - 168] - 1) * 100 >= 30 or
                (e480[i] and (c / e480[i] - 1) * 100 >= 15) or
                (c / cl[i - 24] - 1) * 100 >= 10)
        core = rsi_ok and not warn
        b = btc_at(alert)
        val24 = sum(cs[k]["c"] * vo[k] for k in range(i - 23, i + 1))
        flags[i] = dict(vol=True, nowarn=rsi_ok, core=core, vr=vr, val24=val24, wkend=wkend, b24=b[1] if b else None,
                        core_btc=core and b is not None and b[0] > 0,
                        core_btc24=core and b is not None and b[1] > -2)
        if core:   # 매수 순간에 보이는 특징 (손절 원인 찾기용)
            try:
                ft = features(cs, i, cl, vo, e20, e50, e480, va, rs, btc_at) or {}
            except Exception:
                ft = {}
            ft.update(_extra(cs, i, val24))
            flags[i]["feat"] = ft

    # 2) 변형마다 매매
    out = {}
    for vi, (vname, rule, stop_p, tgt_p, trail_p, max_h, *chk) in enumerate(BT_VARIANTS):
        chk = list(chk)
        opt = chk.pop() if chk and isinstance(chk[-1], dict) else {}
        chk_h, chk_p, morning = (chk + [False])[:3] if chk else (0, 0, False)
        delay = opt.get("delay", 0)
        trades, free_at, misses = [], -1, 0
        for i in range(500, len(cs) - 1):
            f = flags[i]
            if i <= free_at or not f or not f[rule] or f["val24"] < opt.get("minVal", 0):
                continue
            wk = opt.get("wk")            # 12/19 주말 시험: None=평일만(지금) · ("all", 기준) 평일+주말 · ("only", 기준) 주말만
            if f.get("wkend"):
                if p["weekendOff"] and not wk:
                    continue
                if wk and wk[1] is not None and (f.get("b24") is None or f["b24"] < wk[1]):
                    continue
            elif wk and wk[0] == "only":
                continue
            ft = f.get("feat") or {}
            if opt.get("skipH") and opt["skipH"][0] <= (cs[i]["ts"] + timedelta(hours=1)).hour < opt["skipH"][1]:
                continue
            if opt.get("vrMax") and f["vr"] >= opt["vrMax"]:
                continue
            mo = opt.get("macro")
            if mo and _near_macro(cs[i]["ts"] + timedelta(hours=1), mo["kinds"], mo["pre"], mo["post"]):
                continue
            if any(ft.get(k) is None or ft[k] < v for k, v in opt.get("fmin", {}).items()):
                continue
            if any(ft.get(k) is not None and ft[k] >= v for k, v in opt.get("fmax", {}).items()):
                continue
            if opt.get("bbRankMin") and (ft.get("볼린저폭 순위(최근5일중)") is None or ft["볼린저폭 순위(최근5일중)"] < opt["bbRankMin"]):
                continue
            limit = cl[i] * (1 + opt.get("buf", p["limitBuffer"]) / 100)
            k = None
            for j in range(i + 1 + delay, min(i + 1 + delay + p["limitWait"], len(cs))):
                if cs[j]["l"] <= limit:
                    k = j
                    break
            if k is None:
                misses += 1
                free_at = i + delay + p["limitWait"]
                continue
            entry = min(cs[k]["o"], limit)
            stop = entry * (1 - stop_p / 100)
            tgt = entry * (1 + tgt_p / 100) if tgt_p else None
            peak, why, ex, j = entry, None, None, k
            last = min(k + max_h, len(cs) - 1)
            for j in range(k, last + 1):
                b = cs[j]
                tr = peak * (1 - trail_p / 100) if trail_p else 0
                bel = entry * 1.001 if opt.get("be") and peak >= entry * (1 + opt["be"] / 100) else 0   # 본절 잠금
                line = max(stop, tr, bel)
                if b["l"] <= line:
                    ex = min(b["o"], line) if j > k else line
                    why = "손절" if line == stop else "본절" if line == bel else "추적매도"
                    ex *= (1 - slip)
                    break
                if tgt and b["h"] >= tgt:
                    ex, why = tgt, "익절"
                    break
                peak = max(peak, b["h"])
                awake = (not morning) or (p["hourFrom"] <= (b["ts"] + timedelta(hours=1)).hour < p["hourTo"])
                if chk_h and j - k + 1 >= chk_h and awake and peak < entry * (1 + chk_p / 100):
                    ex, why = b["c"] * (1 - slip), "힘없어정리"
                    break
                # '지금 손절 필요' 후보 (산 다음 봉부터, 깨어 있는 시간에만 확인)
                ex_k = opt.get("exit")
                if ex_k and j > k and (p["hourFrom"] <= (b["ts"] + timedelta(hours=1)).hour < p["hourTo"]):
                    hit = False
                    if ex_k == "A":
                        hit = e20[j] and b["c"] < e20[j] and b["c"] < entry
                    elif ex_k == "B":
                        hit = b["c"] <= entry * 0.97 and va[j] and vo[j] < va[j]
                    elif ex_k == "C":
                        bb = btc_at(b["ts"] + timedelta(hours=1))
                        hit = bb is not None and bb[1] <= -2
                    elif ex_k == "D":
                        hit = j - k + 1 >= 6 and peak < entry * 1.005
                    if hit:
                        ex, why = b["c"] * (1 - slip), "손절필요(" + ex_k + ")"
                        break
                # 지표 발표 1시간 전에 들고 있으면 정리
                if mo and mo.get("close"):
                    te = b["ts"] + timedelta(hours=1)
                    if any(k in mo["kinds"] and e - timedelta(hours=1, minutes=30) < te <= e - timedelta(minutes=30) for k, e in MACRO):
                        ex, why = b["c"] * (1 - slip), "지표전정리"
                        break
                # 밤 12시 정리: 23시봉이 마감되는 0시에 들고 있으면 정리 (all=무조건, loss=손실 중일 때만, lt3=+3% 미만일 때만)
                nm = opt.get("night")
                if nm and (b["ts"] + timedelta(hours=1)).hour == 0 and \
                   (nm == "all" or (nm == "loss" and b["c"] < entry) or (nm == "lt3" and b["c"] < entry * 1.03)):
                    ex, why = b["c"] * (1 - slip), "밤12시정리"
                    break
            if why is None:
                j = last
                ex, why = cs[j]["c"] * (1 - slip), "시간청산"
            pct = (ex * (1 - fee) / (entry * (1 + fee)) - 1) * 100
            amt = p["invest"]
            if (opt.get("bigRsi") and rs[i] is not None and rs[i] >= opt["bigRsi"]) or \
               (opt.get("bigVr") and f["vr"] >= opt["bigVr"]):
                amt *= 2      # 강한 신호면 금액 2배
            won = amt * pct / 100
            trades.append(dict(market=m, name=name, signalTime=cs[i]["t"], entryTime=cs[k]["t"],
                               exitTime=cs[j]["t"], entry=entry, exit=ex, stop=stop, target=tgt or "",
                               why=why, bars=j - k + 1, pct=pct, won=won, r=pct / stop_p,
                               amount=amt, slots=round(amt / p["invest"]), volRatio=f["vr"], rsi=rs[i],
                               late=cs[k]["ts"] >= mid, peakPct=(peak / entry - 1) * 100,
                               feat=f.get("feat")))
            free_at = j + opt.get("cd", p["cooldown"])
        out[vi] = (trades, misses)
    return out


def backtest(body=None, progress=lambda d, t, m: None):
    p = bt_params(body)
    pool, names, val = dt._pool(dict(dt.DEFAULTS, topN=p["topN"], minValue=p["minValue"]), progress)
    progress(0, len(pool), "기간 확인 중")
    btc = dt.fetch("KRW-BTC", 60, p["days"] * 24 + 60)
    bcl = [x["c"] for x in btc]
    be = ema(bcl, 20)
    bends = [x["ts"] + timedelta(hours=1) for x in btc]

    def btc_at(t):
        k = bisect_right(bends, t) - 1
        if k < 24 or not be[k]:
            return None
        return ((bcl[k] / be[k] - 1) * 100, (bcl[k] / bcl[k - 24] - 1) * 100)
    now = btc[-1]["ts"] if btc else None
    mid = now - timedelta(days=p["days"] / 2)
    total_bars = p["days"] * 24 + 520
    per = {vi: ([], 0) for vi in range(len(BT_VARIANTS))}
    done = 0

    def one(m):
        cs = dt.fetch(m, 60, total_bars)
        if len(cs) < 700:
            return {}
        return _bt_coin(cs, p, mid, m, names.get(m, m), btc_at)

    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(one, m): m for m in pool}
        for fu in as_completed(futs):
            done += 1
            progress(done, len(pool), f"{names.get(futs[fu], futs[fu])} 매매 계산 중")
            try:
                r = fu.result()
            except Exception:
                continue
            for vi, (ts, ms) in r.items():
                per[vi] = (per[vi][0] + ts, per[vi][1] + ms)

    k = int(p["capital"] // p["invest"]) if p["capital"] else 0
    rank = {m: val.get(m, 0) for m in pool}
    start = now - timedelta(days=p["days"])
    qs = [(start + timedelta(days=p["days"] * k / 4)).strftime("%Y-%m-%dT%H") for k in range(5)]
    qs[-1] = "9999"
    quarter_edges = list(zip(qs, qs[1:]))
    variants, all_trades = [], {}
    for vi, (vname, *_r) in enumerate(BT_VARIANTS):
        ts = dt.cap_open(per[vi][0], k, rank)
        ts.sort(key=lambda t: t["entryTime"])
        sm = dt.summarize(ts) if ts else {}
        variants.append(dict(name=vname, trades=len(ts), misses=per[vi][1],
                             winRate=sm.get("winRate", 0), totalWon=sm.get("totalWon", 0),
                             maxDDWon=sm.get("maxDDWon", 0), pfWon=sm.get("pfWon"),
                             avgWon=sm.get("avgWon", 0),
                             firstWon=sum(t["won"] for t in ts if not t["late"]),
                             secondWon=sum(t["won"] for t in ts if t["late"]),
                             exits=sm.get("exitsAll", {}),
                             perMonth=round(len(ts) / (p["days"] / 30.4), 1),
                             # 3달씩 4구간 손익 (어느 한 시기에만 번 건지 확인)
                             quarters=[round(sum(t["won"] for t in ts if q0 <= t["entryTime"] < q1))
                                       for q0, q1 in quarter_edges],
                             # 가장 크게 번 5번을 빼도 남는 손익 (큰 급등 몇 번 덕분인지 확인)
                             noTop5=sum(sorted(t["won"] for t in ts)[:-5]) if len(ts) > 5 else 0,
                             # 실제 체결이 0.25%씩 더 나쁘게 됐다면 (사고팔 때 각각)
                             stressWon=sum(t["won"] for t in ts) - sum(t.get("amount", p["invest"]) for t in ts) * 0.005))
        all_trades[vi] = ts
    # 앞·뒤 절반 모두 플러스인 것 중 '약한 쪽 절반'이 가장 큰 변형 (한쪽만 좋은 건 우연일 수 있어서)
    main = [i for i, v in enumerate(BT_VARIANTS) if not v[0].startswith("참고")]
    ok = [i for i in main if variants[i]["firstWon"] > 0 and variants[i]["secondWon"] > 0]
    best = max(ok or main, key=lambda i: min(variants[i]["firstWon"], variants[i]["secondWon"]))
    # 실제 하니엉아 규칙(최종 후보 + 그때 10억↑)으로 손절 원인 찾기
    real = next((i for i, v in enumerate(BT_VARIANTS) if isinstance(v[-1], dict) and v[-1].get("minVal")), best)
    if (body or {}).get("only"):
        real = next((i for i, v in enumerate(BT_VARIANTS) if v[0].startswith(body["only"])), real)
    return dict(params=p, coins=len(pool), mid=mid.strftime("%Y-%m-%d") if mid else None,
                lossStudy=dict(loss_study(all_trades[real]), name=variants[real]["name"]),
                tradesName=variants[real]["name"],
                quarterNames=[f"{a[:10]}~" for a, _ in quarter_edges],
                variants=variants, best=best, bestName=variants[best]["name"],
                trades=all_trades[real])


# ───────── 급등한 코인 비교 (하니엉아가 고른 코인들의 공통점 찾기) ─────────
CMP_DEFAULTS = dict(symbols="아하토큰,UMA,레이", lookback=36)


def cmp_params(body=None):
    p = dict(CMP_DEFAULTS)
    b = body or {}
    if isinstance(b.get("symbols"), str) and b["symbols"].strip():
        p["symbols"] = b["symbols"]
    try:
        p["lookback"] = max(6, min(int(float(b.get("lookback", p["lookback"]))), 120))
    except (TypeError, ValueError):
        pass
    return p


def compare(body=None, progress=lambda d, t, m: None):
    """코인마다 최근 급등의 시작점(급등 전 저점)과 그 직전 모습, 급등주 기준이 언제 떴는지 정리"""
    p = cmp_params(body)
    names = dict(dt.scanner.krw_markets())
    by_name = {v.replace(" ", ""): k for k, v in names.items()}
    markets = []
    for s in p["symbols"].replace("，", ",").split(","):
        s = s.strip().replace(" ", "")
        if not s:
            continue
        m = by_name.get(s) or (s.upper() if s.upper().startswith("KRW-") else "KRW-" + s.upper())
        markets.append(m)
    markets = markets[:8]
    btc = dt.fetch("KRW-BTC", 60, 300)
    bcl = [x["c"] for x in btc]
    be = ema(bcl, 20)
    bends = [x["ts"] + timedelta(hours=1) for x in btc]

    def btc_at(t):
        k = bisect_right(bends, t) - 1
        if k < 24 or not be[k]:
            return None
        return ((bcl[k] / be[k] - 1) * 100, (bcl[k] / bcl[k - 24] - 1) * 100)

    rows = []
    for n, m in enumerate(markets):
        progress(n, len(markets), f"{names.get(m, m)} 확인 중")
        if m not in names:
            rows.append(dict(market=m, name=m[4:], error="빗썸 원화마켓에 없는 이름이에요. 한글 이름(예: 아하토큰)이나 심볼(예: UMA)로 넣어주세요."))
            continue
        try:
            cs = dt.fetch(m, 60, 700)
        except Exception as e:
            rows.append(dict(market=m, name=names.get(m, m), error=str(e)))
            continue
        if len(cs) < 520:
            rows.append(dict(market=m, name=names.get(m, m), error="1시간봉이 부족해요(상장 얼마 안 됨)"))
            continue
        cl = [x["c"] for x in cs]
        vo = [x["v"] for x in cs]
        e20, e50, e480 = ema(cl, 20), ema(cl, 50), ema(cl, 480)
        va = sma(vo, 20)
        rs = dt.rsi_series(cl, 14)
        L = len(cs)
        peak = max(range(L - p["lookback"], L), key=lambda k: cs[k]["h"])
        start = min(range(max(500, peak - p["lookback"]), peak + 1), key=lambda k: cs[k]["l"])
        pre = max(500, start - 1)
        gain = (cs[peak]["h"] / cs[start]["l"] - 1) * 100

        def feat(i):
            f = features(cs, i, cl, vo, e20, e50, e480, va, rs, btc_at) or {}
            val24 = sum(cs[k]["c"] * vo[k] for k in range(i - 23, i + 1))
            f.update(_extra(cs, i, val24))
            return f

        # 급등 전후로 급등주 기준이 언제 떴는지
        fires = []
        for i in range(max(500, start - 12), L):
            v24 = sum(vo[i - 23:i + 1])
            v168 = sum(vo[i - 167:i + 1])
            vr = v24 / (v168 / 7) if v168 else 0
            c = cl[i]
            warn = []
            if (c / cl[i - 168] - 1) * 100 >= 30:
                warn.append("7일 +30%↑")
            if e480[i] and (c / e480[i] - 1) * 100 >= 15:
                warn.append("일봉 과열")
            if (c / cl[i - 24] - 1) * 100 >= 10:
                warn.append("24시간 +10%↑")
            b = btc_at(cs[i]["ts"] + timedelta(hours=1))
            val24 = sum(cs[k]["c"] * vo[k] for k in range(i - 23, i + 1))
            miss = []
            if vr < 2:
                miss.append(f"거래대금 {vr:.1f}배(2배 미만)")
            if rs[i] is None or rs[i] < 60:
                miss.append(f"RSI {rs[i] or 0:.0f}(60 미만)")
            miss += warn
            if b and b[1] <= -2:
                miss.append("비트코인 24h -2% 이하")
            if val24 < 1e9:
                miss.append("24h 거래대금 10억 미만")
            fut = cs[i + 1:]
            fires.append(dict(time=(cs[i]["ts"] + timedelta(hours=1)).strftime("%m-%d %H시"),
                              close=c, ok=not miss, miss=miss, vr=vr, rsi=rs[i],
                              upAfter=(max(x["h"] for x in fut) / c - 1) * 100 if fut else None))
        rows.append(dict(market=m, symbol=m[4:], name=names.get(m, m), gain=gain,
                         startTime=(cs[start]["ts"]).strftime("%m-%d %H시"),
                         peakTime=(cs[peak]["ts"]).strftime("%m-%d %H시"),
                         startPrice=cs[start]["l"], peakPrice=cs[peak]["h"],
                         pre=feat(pre), atStart=feat(start), fires=fires,
                         firstOk=next((f for f in fires if f["ok"]), None)))
    # 공통점: 특징마다 세 코인 값이 모두 같은 구간에 있는지
    ok = [r for r in rows if not r.get("error")]
    allE = dict(EDGES, **EXTRA_EDGES)
    common = []
    for k, edges in allE.items():
        xs = [r["pre"].get(k) for r in ok]
        if len(ok) < 2 or any(x is None for x in xs):
            continue
        bs = {_bin(edges, x) for x in xs}
        common.append(dict(feature=k, values=xs, same=len(bs) == 1,
                           bin=_label(edges, bs.pop()) if len(bs) == 1 else None))
    common.sort(key=lambda c: not c["same"])
    return dict(time=dt.scanner.now_kst(), params=p, rows=rows, common=common)
