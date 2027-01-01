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
    tr = getattr(btc_at, "trend", None)          # 12/21: 비트코인 큰 흐름 (20일·50일 EMA 대비 %)
    if tr:
        t2 = tr(cs[i]["ts"] + timedelta(hours=1))
        if t2:
            f["비트코인20일선거리%"], f["비트코인50일선거리%"] = t2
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
# 12/21 빗썸도 -2%: 편향 뺀 백테(그때 상위 60위 · 코인 260개)에서 '지정가 -2% + 30억↑'(FG)만 숫자를 흔들어도 튼튼
LIVE_BUF = -2.0
# 12/25 빗썸: 지정가 유지 3시간 → 6시간 (1년: 93번 +212만 → 105번 +258만 · 승률 47% 같음 · 4구간 모두 + · 큰5빼도 +146만). 업비트는 시험 안 해서 3시간 그대로
LIVE_WAIT = 3 if dt.scanner.UPBIT else 6
# 12/25 저녁 빗썸 (4년 확인): 1년만 보고 맞춘 규칙이 4년에선 -95만(3년 손해) → '과열 10%' + '최근 3시간 +1%↑' + ♻️ 재매수
#   4년 320번 · 승률 45% · +368만 (해마다 +21/+71/+136/+139) · 최대 낙폭 -84만 · 최근 1년 +189만 (업비트는 그대로)
LIVE_HOT = 15 if dt.scanner.UPBIT else 10        # 일봉 과열: 코인이 자기 20일선보다 이만큼(%) 넘게 위면 안 삼
LIVE_H3MIN = None if dt.scanner.UPBIT else 1.0   # 최근 3시간 이만큼(%) 이상 오르는 중일 때만 삼
# 12/25 밤 빗썸: 시장 분위기가 나쁠 때는 신호 자체를 안 냄 (4년: +368만 · 최대 낙폭 -84만 → +445만 · -41만 · 최근 1년 +192만 그대로)
#   alt7: 지금 거래대금 상위 60개의 7일 평균 등락이 이 값(%) 아래면 안 삼 (시장 전체가 무너지는 주)
#   hot7: 최근 7일(6시간마다) 그 60개 중 24h +10%↑ 코인 수 평균이 이 값 이상이면 안 삼 (과열 장 · 끝물)
#   btc50: 비트코인이 50일선(1시간봉 EMA 1200)보다 이 값(%) 넘게 위면 안 삼 (돈이 비트로 몰리는 장)
#   12/26: 8년으로 보니 btc50 조건은 비트 상승장(2020·2021·2023)에 좋은 신호까지 막아서 뺌 (8년 +370만 → +479만 · 낙폭 -137만 → -127만)
LIVE_MKT = None if dt.scanner.UPBIT else dict(alt7=-6, hot7=6, btc50=None)
LIVE_MINVAL24 = 5e9 if dt.scanner.UPBIT else 3e9   # 신호 때 24h 거래대금: 빗썸 30억↑ · 업비트 50억↑ (12/21)
# 12/21 업비트 X6: 비트코인 1시간 EMA 위 + 비트코인 20일선 위 + 3시간 6%↑ 이미 오른 건 안 삼 (편향 뺀 백테 118번 · +122만 · 2.23)
UPBIT_X6 = bool(dt.scanner.UPBIT)
UPBIT_BBW_MAX = 12
# 업비트 3차: RSI 70↑ 강한 신호는 금액 2배일 때만 엄격 기준 통과 + 효율(번 돈 ÷ 최대 손실)도 가장 좋음
LIVE_BIG_RSI = 70 if dt.scanner.UPBIT else None
# 업비트 4차: 익절 +12%가 +15%와 수익은 같고 승률·구간 고르기·큰 수익 의존도가 조금 나음
# 12/19 업비트만: +10%에서 절반 팔고, 나머지는 산 가격(본전) 아래로 오면 정리 · +15%에 나머지 익절 (빗썸은 +15% 한 번에)
LIVE_HALF = 10 if dt.scanner.UPBIT else None
# 12/19 빗썸만: +7%까지 오르면 그 뒤엔 +3% 아래로 오면 정리 (수익 지키기) — 1년 백테 +247만·최대 손실 -28만 (최종 +241만·-43만)
LIVE_LOCK = None if dt.scanner.UPBIT else (7, 3)
LIVE_BEAR = None   # ⏸️ 12/31 새벽: 통장 전체 1년 확인에서 덜 벌어서 잠시 끔 (켤 때: dict(btc50=0, split=3, lock=(5, 2)))   # 12/31 🐻 비트 50일선 아래면: 반만 사고 -3%에 나머지 · +5%→+2% 지키기 · 재매수 안 함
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
    btc = dt.fetch("KRW-BTC", 60, 4000 if LIVE_MKT else 1400)    # 12/25: 50일선(EMA 1200)을 백테스트처럼 정확히 내려고 길게
    bcl = [x["c"] for x in btc]
    be = ema(bcl, 20)
    b480 = ema(bcl, 480)
    MKC = {}                    # 12/25: 시장 분위기 계산용 (코인 → 최근 1시간봉 종가)
    bends = [x["ts"] + timedelta(hours=1) for x in btc]

    def btc_at(t):
        k = bisect_right(bends, t) - 1
        if k < 24 or not be[k]:
            return None
        return ((bcl[k] / be[k] - 1) * 100, (bcl[k] / bcl[k - 24] - 1) * 100)

    def btc20(t):          # 비트코인 20일선(1시간봉 EMA 480) 대비 %
        k = bisect_right(bends, t) - 1
        return (bcl[k] / b480[k] - 1) * 100 if k >= 480 and b480[k] else None

    def one(m):
        cs = dt.fetch(m, 60, 560)
        if len(cs) >= 200:
            MKC[m] = [x["c"] for x in cs[-200:]]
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
            if f["일봉EMA20거리%"] is not None and f["일봉EMA20거리%"] >= LIVE_HOT:
                warn.append(f"일봉 과열 (20일선보다 +{f['일봉EMA20거리%']:.0f}% 위 · {LIVE_HOT}%↑는 안 삼)")
            if LIVE_H3MIN is not None and k >= 3 and cl[k - 3]:
                h3b = (cl[k] / cl[k - 3] - 1) * 100
                if h3b < LIVE_H3MIN:
                    warn.append(f"최근 3시간 {h3b:+.1f}% (+{LIVE_H3MIN:g}% 이상 오르는 중일 때만 삼)")
            if f["24h등락%"] >= 10:
                warn.append("24시간 +10%↑ 추격 주의")
            mk = macro.near(cs[k]["ts"] + timedelta(hours=1))   # 빗썸·업비트 둘 다 (업비트 12/16: 최대 손실 구간 -41만→-30만)
            if mk:
                warn.append(f"{macro.label(*mk)} 발표 전후 (24시간 전~6시간 후는 안 삼)")
            # 빗썸 12/16 백테: 최근 6시간 거래량이 하루 평균의 0.8배 미만이면 안 삼 → 승률 38.8→43.6%, 수익↑, 최대 손실 구간↓
            if not dt.scanner.UPBIT and f.get("거래량추세(6h/하루평균)") is not None and f["거래량추세(6h/하루평균)"] < 0.8:
                warn.append(f"최근 6시간 거래량 줄어드는 중 ({f['거래량추세(6h/하루평균)']:.1f}배, 0.8배 필요)")
            if UPBIT_X6:
                tk = cs[k]["ts"] + timedelta(hours=1)
                bg = f.get("비트코인1시간EMA거리%")
                if bg is None or bg <= 0:
                    warn.append("비트코인이 1시간 EMA 아래 (업비트는 비트 단기 흐름 좋을 때만)")
                b2 = btc20(tk)
                if b2 is None or b2 < 0:
                    warn.append("비트코인이 20일선 아래 (하락장 · 업비트는 쉼)")
                h3 = (cl[k] / cl[k - 3] - 1) * 100 if cl[k - 3] else 0
                if h3 >= 6:
                    warn.append(f"3시간 안에 {h3:.1f}% 이미 오름 (6%↑는 안 삼)")
            if LIVE_MINVAL24:
                v24k = sum(cs[q]["c"] * vo[q] for q in range(k - 23, k + 1))
                if v24k < LIVE_MINVAL24:
                    warn.append(f"24h 거래대금 {v24k / 1e8:.0f}억 ({LIVE_MINVAL24 / 1e8:.0f}억↑ 필요 · 작은 코인)")
            if dt.scanner.UPBIT and f.get("볼린저폭%") is not None and f["볼린저폭%"] >= UPBIT_BBW_MAX:
                warn.append(f"볼린저폭 {f['볼린저폭%']:.0f}% (12↑ 너무 출렁임)")
            return f, hits, core, warn

        got = sig(i)
        if not got:
            return None
        k, (f, hits, core, warn) = i, got
        recent = None
        if not (core and not warn):
            # 지정가는 LIVE_WAIT시간 유지 → 그 안의 전 봉에서 신호가 났으면 그 신호가 아직 살아 있음 (텔레그램 알림과 화면을 맞춤)
            for back in range(1, LIVE_WAIT):
                j = i - back
                g = sig(j) if j > 200 else None
                if g and g[2] and not g[3]:
                    lim = cl[j] * (1 + LIVE_BUF / 100)
                    k, (f, hits, core, warn) = j, g
                    recent = dict(hours=back, now=cl[i], left=LIVE_WAIT - back,
                                  filled=min(cs[q]["l"] for q in range(j + 1, i + 1)) <= lim)
                    break
        return dict(market=m, symbol=m[4:], name=names.get(m, m), time=cs[k]["t"], close=cl[k], recent=recent,
                    score=len(hits), core=core, hits=hits, warn=warn,
                    volRatio=f["24h거래대금/7일평균"], rsi=f["RSI"], trend=f["EMA20-50거리%"],
                    chg24=f["24h등락%"], chg7d=f["7일등락%"], dGap=f["일봉EMA20거리%"],
                    toHigh20=f["20봉고점거리%"], bbw=f.get("볼린저폭%"), value24h=val.get(m, 0),
                    # 1/1 엉아: 24시간 안에 최고 얼마까지 올랐었나 (24시간 전 가격 대비) · 지금은 그 고점 대비 몇 %
                    hi24=(max(x["h"] for x in cs[i - 23:i + 1]) / cl[i - 24] - 1) * 100 if i >= 24 else None,
                    hi24px=max(x["h"] for x in cs[i - 23:i + 1]),
                    fromHi24=(cl[i] / max(x["h"] for x in cs[i - 23:i + 1]) - 1) * 100)

    rows, done, fail, short = [], 0, [], 0
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(one, m): m for m in pool}
        for fu in as_completed(futs):
            done += 1
            progress(done, len(pool), f"{names.get(futs[fu], futs[fu])} 확인 중")
            try:
                r = fu.result()
                if r is None:
                    short += 1          # 상장된 지 얼마 안 돼서 1시간봉이 모자람
            except Exception:
                r = None
                fail.append(futs[fu][4:])
            if r:
                rows.append(r)
    # 12/25 밤: 시장 분위기 (빗썸) — 걸리면 모든 후보에 경고를 붙여서 안 삼 (백테스트와 같은 계산)
    mkt = None
    if LIVE_MKT and MKC:
        cs_ = [MKC[m] for m in pool if m in MKC]
        a7 = [(c[-1] / c[-169] - 1) * 100 for c in cs_ if c[-169]]
        hot = [sum(1 for c in cs_ if c[-1 - j - 24] and (c[-1 - j] / c[-1 - j - 24] - 1) * 100 >= 10) for j in range(0, 168, 6)]
        b12 = ema(bcl, 1200)
        mkt = dict(alt7=round(sum(a7) / len(a7), 2) if a7 else None, hot7=round(sum(hot) / len(hot), 2) if hot else None,
                   btc50=round((bcl[-1] / b12[-1] - 1) * 100, 2) if len(bcl) > 1300 and b12[-1] else None, n=len(cs_), rule=LIVE_MKT)
        why = []
        if mkt["alt7"] is not None and mkt["alt7"] < LIVE_MKT["alt7"]:
            why.append(f"시장 분위기: 상위 코인 7일 평균 {mkt['alt7']:+.1f}% ({LIVE_MKT['alt7']}% 아래면 안 삼)")
        if mkt["hot7"] is not None and mkt["hot7"] >= LIVE_MKT["hot7"]:
            why.append(f"시장 분위기: 과열 장 (최근 7일 하루 +10% 코인 평균 {mkt['hot7']:.1f}개 · {LIVE_MKT['hot7']}개↑면 안 삼)")
        if LIVE_MKT.get("btc50") is not None and mkt["btc50"] is not None and mkt["btc50"] >= LIVE_MKT["btc50"]:
            why.append(f"시장 분위기: 비트코인이 50일선보다 +{mkt['btc50']:.1f}% 위 (+{LIVE_MKT['btc50']}% 넘으면 안 삼)")
        mkt["block"] = why
        if why:
            for r in rows:
                r["warn"] = list(r["warn"]) + why
    rows.sort(key=lambda r: (-r["core"], -r["score"], -(r["volRatio"] or 0)))
    b = btc_at(btc[-1]["ts"] + timedelta(hours=1)) if btc else None
    # 12/23: 검색 상태 (몇 개를 왜 검사했는지 · 오류 · 실제로 살 수 있는 30억↑ 코인 수) — 신호가 없을 때 '조건 탓인지 오류인지' 보이게
    allv = sorted(val.values(), reverse=True)
    pinfo = dict(markets=len(val), minValue=p["minValue"], topN=p["topN"], checked=len(pool), ok=len(rows), short=short, fail=fail[:10],
                 nFail=len(fail), buyable=sum(1 for m in pool if val.get(m, 0) >= (LIVE_MINVAL24 or 0)), buyMin=LIVE_MINVAL24,
                 top1=allv[0] if allv else 0)
    return dict(time=dt.scanner.now_kst() if hasattr(dt, "scanner") else None, params=p, coins=len(pool), pool=pinfo,
                rows=rows, btcGap=b[0] if b else None, btc24=b[1] if b else None,
                rules=[n for n, _ in LIVE_RULES], buf=LIVE_BUF, wait=LIVE_WAIT, bigRsi=LIVE_BIG_RSI, tgt=LIVE_TGT, half=LIVE_HALF, lock=LIVE_LOCK,
                btc20=btc20(btc[-1]["ts"] + timedelta(hours=1)) if btc else None, mkt=mkt,
                bear=(dict(LIVE_BEAR, on=mkt["btc50"] < LIVE_BEAR["btc50"]) if LIVE_BEAR and mkt and mkt.get("btc50") is not None else None))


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
# 12/19 정리: 최종 규칙만 남김 (주말 시험은 빗썸·업비트 결과가 반대라 보류) (예전 시험들은 git 기록에 있음)
_BF = {"minVal": 1e9, "skipH": (12, 15), "exit": "C", "fmin": {"거래량추세(6h/하루평균)": 0.8},
       "macro": {"kinds": ("CPI", "고용", "FOMC"), "pre": 24, "post": 6, "close": True}}
_LAD = [(10, 0.5), (15, 0.5)]   # 12/19 나눠 팔기 2차: +10% 50% · +15% 나머지 50% (1차 +15/20/25/30은 최종보다 나빴음)
_BFIN = dict(_BF, lock=(7, 3))
_F20 = "20봉고점거리%"
_RB = dict(stop=5, at=10, wait=6, stop2=5, btc=True)
_BEAR = dict(split=3, rebuy=None, lock=(5, 2))   # 12/31 🐻 하락장(비트 50일선 아래): 반씩(-3%에 나머지) · +5%→+2% 지키기 · 재매수 없음
BT_VARIANTS = [("⭐ 빗썸 최종 12/26 (8년 확인 · 과열 10% · 최근 3시간 +1%↑ · 시장 분위기 · ♻️ 손절 뒤 -10% 재매수 · 지정가 -2% 6시간)", "core_btc24", 5, 15, 0, 72, 12, 3, True,
                dict(_BFIN, buf=-2, minVal=3e9, skipH=None, wait=6, fmax={"일봉EMA20거리%": 10}, fmin=dict(_BFIN["fmin"], **{"3시간 등락%": 1}), rebuy=_RB,
                     mkt=dict(alt7=-6, hot7=6))),
               ("🐻 12/31 시험 (하락장 모드: 12/26 + 비트 50일선 아래면 반씩 사기 · +5%→+2% 지키기 · 8년 해마다 플러스)", "core_btc24", 5, 15, 0, 72, 12, 3, True,
                dict(_BFIN, buf=-2, minVal=3e9, skipH=None, wait=6, fmax={"일봉EMA20거리%": 10}, fmin=dict(_BFIN["fmin"], **{"3시간 등락%": 1}), rebuy=_RB,
                     mkt=dict(alt7=-6, hot7=6), regime=("비트코인50일선거리%", 0, _BEAR, None))),
               ("12/25 밤 (+ 비트 50일선 +8%↑ 안 삼)", "core_btc24", 5, 15, 0, 72, 12, 3, True,
                dict(_BFIN, buf=-2, minVal=3e9, skipH=None, wait=6, fmax={"일봉EMA20거리%": 10, "비트코인50일선거리%": 8}, fmin=dict(_BFIN["fmin"], **{"3시간 등락%": 1}), rebuy=_RB,
                     mkt=dict(alt7=-6, hot7=6))),
               ("12/25 저녁 (시장 분위기 조건 없음)", "core_btc24", 5, 15, 0, 72, 12, 3, True,
                dict(_BFIN, buf=-2, minVal=3e9, skipH=None, wait=6, fmax={"일봉EMA20거리%": 10}, fmin=dict(_BFIN["fmin"], **{"3시간 등락%": 1}), rebuy=_RB)),
               ("12/25 오후 (과열 15% · 3시간 조건 없음 · 재매수 없음 · 지정가 -2% · 6시간 유지 · 신호 때 24h 30억↑ · 평일 6~23시(12~15시도) · 거래량 0.8배↑ · 지표 C · +7% 넘으면 +3% 지키기 · +15% 익절)", "core_btc24", 5, 15, 0, 72, 12, 3, True, dict(_BFIN, buf=-2, minVal=3e9, skipH=None, wait=6)),
               ("12/21 최종 (지정가 3시간 유지)", "core_btc24", 5, 15, 0, 72, 12, 3, True, dict(_BFIN, buf=-2, minVal=3e9, skipH=None)),
               ("FG (12~15시 쉼 · 오늘 낮 최종)", "core_btc24", 5, 15, 0, 72, 12, 3, True, dict(_BFIN, buf=-2, minVal=3e9)),
               ("이전 최종 12/19 (지정가 +0.5% · 10억↑)", "core_btc24", 5, 15, 0, 72, 12, 3, True, _BFIN),
               ("IG FG + 3시간 6%↑ 안 삼", "core_btc24", 5, 15, 0, 72, 12, 3, True, dict(_BFIN, buf=-2, minVal=3e9, fmax={"3시간 등락%": 6})),
               ("IG20 FG + 3시간 6%↑ 안 삼 · 20억↑", "core_btc24", 5, 15, 0, 72, 12, 3, True, dict(_BFIN, buf=-2, minVal=2e9, fmax={"3시간 등락%": 6})),
               # 12/21: 업비트에서 효과 컸던 '비트코인 20일선 위' · '비트 1시간 EMA 위'를 빗썸 FG에도
               ("FG+B20 FG + 비트코인 20일선 위", "core_btc24", 5, 15, 0, 72, 12, 3, True, dict(_BFIN, buf=-2, minVal=3e9, fmin=dict(_BF["fmin"], **{"비트코인20일선거리%": 0}))),
               ("FG+E FG + 비트 1시간 EMA 위", "core_btc", 5, 15, 0, 72, 12, 3, True, dict(_BFIN, buf=-2, minVal=3e9)),
               ("FG+E+B20 FG + 비트 1시간 EMA 위 + 20일선 위", "core_btc", 5, 15, 0, 72, 12, 3, True, dict(_BFIN, buf=-2, minVal=3e9, fmin=dict(_BF["fmin"], **{"비트코인20일선거리%": 0}))),
               ("FG50 FG + 50억↑", "core_btc24", 5, 15, 0, 72, 12, 3, True, dict(_BFIN, buf=-2, minVal=5e9)),
               ("W1 FG+낮 + 주말도 삼 (12/21: 주말은 손해 → 안 씀)", "core_btc24", 5, 15, 0, 72, 12, 3, True, dict(_BFIN, buf=-2, minVal=3e9, skipH=None, wk=("all", None)))]

# ── 업비트 전용 실험 (EXCHANGE=upbit 일 때만): 빗썸 최종 규칙(손절필요 C) + 업비트 결과에서 보인 실마리 ──
_UC = {"minVal": 1e9, "skipH": (12, 15), "exit": "C"}
_U = ("core_btc24", 5, 15, 0, 72, 12, 3, True)
_MC = {"kinds": ("CPI", "고용", "FOMC"), "pre": 24, "post": 6, "close": True}
_UF = dict(_UC, fmax={"볼린저폭%": 12}, buf=-2)     # 업비트 최종 (지정가 -2% + 볼린저폭 12 미만)
_UFIN = dict(_UF, bigRsi=70, macro=_MC, ladder=_LAD, ladFloor=0)
_UFX = lambda **k: dict(_UFIN, fmax=dict(_UFIN["fmax"], **k))      # 볼린저폭 12 미만은 그대로 두고 조건 추가
_UX6 = dict(_UFIN, fmax=dict(_UFIN["fmax"], **{"3시간 등락%": 6}), minVal=5e9, fmin={"비트코인20일선거리%": 0})
UPBIT_VARIANTS = [("⭐ 업비트 최종 12/21 X6 (비트 1시간 EMA 위 · 비트 20일선 위 · 3시간 6%↑ 안 삼 · 50억↑ · 지정가 -2% · 볼린저폭 12 미만 · RSI 70↑ 100만 · +10% 절반 → 나머지 본전 지키며 +15%)", "core_btc", 5, 15, 0, 72, 12, 3, True, _UX6),
                  ("이전 최종 12/19 (지정가 -2% · 볼린저폭 12 미만 · 10억↑)", *_U, _UFIN),
                  ("X6-70 같은데 70억↑", "core_btc", 5, 15, 0, 72, 12, 3, True, dict(_UX6, minVal=7e9)),
                  ("X6-p1 같은데 비트 20일선 +1%↑", "core_btc", 5, 15, 0, 72, 12, 3, True, dict(_UX6, fmin={"비트코인20일선거리%": 1})),
                  ("X6-nb 같은데 볼린저폭 조건 없이", "core_btc", 5, 15, 0, 72, 12, 3, True, dict(_UX6, fmax={"3시간 등락%": 6})),
                  ("W1 X6 + 주말도 삼", "core_btc", 5, 15, 0, 72, 12, 3, True, dict(_UX6, wk=("all", None))),
                  ("W3 X6 주말만", "core_btc", 5, 15, 0, 72, 12, 3, True, dict(_UX6, wk=("only", None))),
                  ("H1 X6 + 낮 12~15시도 삼", "core_btc", 5, 15, 0, 72, 12, 3, True, dict(_UX6, skipH=None)),
                  ("WH X6 + 주말도 · 12~15시도", "core_btc", 5, 15, 0, 72, 12, 3, True, dict(_UX6, wk=("all", None), skipH=None))]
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


# 12/21: 규칙으로 정해진 값은 화면에서 못 바꾸게 고정 (헷갈림 방지) — 기간 · 금액만 바꿀 수 있음
BT_FIXED = ("topN", "minValue", "limitBuffer", "limitWait", "cooldown", "hourFrom", "hourTo", "weekendOff", "feePct", "slipPct")


def bt_params(body=None):
    p = dict(BT_DEFAULTS)
    for k, v in (body or {}).items():
        if k in p and k not in BT_FIXED:
            try:
                if isinstance(p[k], bool):
                    p[k] = v in (True, 1, "1", "true", "on")
                elif isinstance(p[k], float):
                    p[k] = float(v)
                else:
                    p[k] = int(float(v))
            except (TypeError, ValueError):
                pass
    p["days"] = max(30, min(int(p["days"]), 3000))     # 12/26: 8년 확인용으로 3000일까지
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
        if wkend and not WK_TEST:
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
                if not wk:     # 12/21: 최종본 규칙은 평일만 → 화면의 '토·일요일 매수 안 함' 체크와 상관없이 주말은 뺌 (주말은 wk 시험에서만)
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
            if opt.get("rsiGap") and ft.get("RSI") is not None and opt["rsiGap"][0] <= ft["RSI"] < opt["rsiGap"][1]:
                continue
            if opt.get("bbRankMin") and (ft.get("볼린저폭 순위(최근5일중)") is None or ft["볼린저폭 순위(최근5일중)"] < opt["bbRankMin"]):
                continue
            limit = cl[i] * (1 + opt.get("buf", p["limitBuffer"]) / 100)
            k = None
            lw = opt.get("wait", p["limitWait"])      # 12/25 시험: 지정가 유지 시간 (기본 = 실전 3시간)
            for j in range(i + 1 + delay, min(i + 1 + delay + lw, len(cs))):
                if cs[j]["l"] <= limit:
                    k = j
                    break
            # 12/30 엉아: 상황 따라 바로 사기 / 반은 바로 + 반은 -2%
            mixp2 = None
            now_ok = opt.get("nowIf") and all(ft.get(fk) is not None and ft[fk] >= fv for fk, fv in opt["nowIf"].items())
            mix_ok = opt.get("mix") and all(ft.get(fk) is not None and ft[fk] >= fv for fk, fv in (opt.get("mixIf") or {}).items())
            if (mix_ok or now_ok) and i + 1 < len(cs) - 1:
                k = i + 1
                if mix_ok and not now_ok and limit < cs[k]["o"]:
                    mixp2 = limit
                limit = cs[k]["o"]
            if opt.get("buyAt"):        # 12/30 엉아: 신호 뒤 buyAt시간 지난 봉 시가에 그냥 삼 (다음날 사기)
                k = i + opt["buyAt"] if i + opt["buyAt"] < len(cs) - 1 else None
                if k is not None:
                    limit = cs[k]["o"]
            if k is None:
                misses += 1
                free_at = i + delay + lw
                continue
            # 12/30 엉아: 장 분위기 따라 바꿔 끼우기 — regime=(특징, 기준, 하락장 설정 dict 또는 "skip", 상승장 설정 dict)
            to = opt
            if opt.get("regime"):
                rk, rv, bear_o, bull_o = opt["regime"]
                isbear = ft.get(rk) is not None and ft[rk] < rv
                if isbear and bear_o == "skip":
                    continue
                to = dict(opt, **((bear_o if isbear else bull_o) or {}))
            rb = to.get("rebuy")      # 12/21 시험: 손절을 짧게(-3%) 하고, 더 떨어지면(-5%) 다시 사기
            leg = 0
            while True:
                entry = min(cs[k]["o"], limit)
                sp = rb["stop"] if rb and leg == 0 else (rb.get("stop2", stop_p) if rb else stop_p)
                stop = entry * (1 - sp / 100)
                tgt = entry * (1 + tgt_p / 100) if tgt_p else None
                # 12/19 나눠 팔기: ladder=[(+%, 비율), ...] — 단계에 닿으면 그만큼 팔고, 다음 단계 전에 떨어지면 바로 전 단계 가격에서 나머지 매도
                lad = opt.get("ladder")
                if lad:
                    tgt = None
                sold, li = [], 0           # sold: [(비율, 가격)]
                peak, why, ex, j = entry, None, None, k
                # 12/30 엉아: 반씩 사기 — 처음 반 (지정가) · 산 값 -split% 오면 나머지 반 · 손절은 '평균 -sp%'
                half, p2, hw = False, None, 10 ** 9
                if to.get("split"):
                    half, p2 = True, entry * (1 - to["split"] / 100)
                    stop = (entry + p2) / 2 * (1 - sp / 100)
                if mixp2 and leg == 0:
                    half, p2, hw = True, mixp2, k + lw - 1       # 나머지 반은 -2% 지정가 · 원래처럼 lw시간만 걸어 둠
                    stop = (entry + p2) / 2 * (1 - sp / 100)
                last = min(k + max_h, len(cs) - 1)
                for j in range(k, last + 1):
                    b = cs[j]
                    if half and p2 and j > hw:               # 나머지 반 주문 시간 끝 → 반만 들고 원래 손절(-sp%)
                        p2, stop = None, entry * (1 - sp / 100)
                    if half and p2 and j <= hw and b["l"] <= p2:
                        entry, half = (entry + p2) / 2, False
                        tgt = entry * (1 + tgt_p / 100) if tgt_p else None
                    tr = peak * (1 - trail_p / 100) if trail_p else 0
                    bel = entry * 1.001 if opt.get("be") and peak >= entry * (1 + opt["be"] / 100) else 0   # 본절 잠금
                    flo = 0
                    if lad and li >= 2:
                        flo = entry * (1 + lad[li - 2][0] / 100)          # +20% 찍은 뒤엔 +15%, +25% 찍은 뒤엔 +20% ...
                    elif lad and li == 1 and opt.get("ladFloor") is not None:
                        flo = entry * (1 + opt["ladFloor"] / 100)         # +15%만 찍은 뒤의 바닥 (None이면 원래 손절 그대로)
                    lk = entry * (1 + to["lock"][1] / 100) if to.get("lock") and peak >= entry * (1 + to["lock"][0] / 100) else 0   # 12/19 수익 지키기
                    if to.get("locks"):       # 12/30 엉아: 여러 단계 지키기 [(찍으면 %, 지킬 %), ...]
                        lk = max([entry * (1 + f / 100) for g, f in to["locks"] if peak >= entry * (1 + g / 100)] or [0])
                    line = max(stop, tr, bel, flo, lk)
                    nh = opt.get("night")          # 12/22 시험: 자는 시간 전(nh시 봉 마감)에 들고 있으면 정리
                    if nh is not None and j > k and b["ts"].hour == nh and b["c"] > line and not (tgt and b["h"] >= entry * (1 + tgt / 100)):
                        ex, why = b["c"] * (1 - slip), "자기 전 정리"
                        break
                    if b["l"] <= line and j > k:
                        ex = b["c"] if opt.get("late") else min(b["o"], line)   # late: 매시간 확인이라 그 봉 끝(다음 정각 3분)에 파는 경우
                        why = "손절" if line == stop else "본절" if line == bel else "단계바닥" if line == flo else "+3% 지키기" if line == lk else "추적매도"
                        ex *= (1 - slip)
                        break
                    if b["l"] <= line and j == k and not li:
                        ex, why = (b["c"] if opt.get("late") else line) * (1 - slip), "손절"
                        break
                    if tgt and b["h"] >= tgt:
                        ex, why = tgt, "익절"
                        break
                    if lad:
                        while li < len(lad) and b["h"] >= entry * (1 + lad[li][0] / 100):
                            sold.append((lad[li][1], entry * (1 + lad[li][0] / 100)))
                            li += 1
                        if li >= len(lad):
                            ex, why = entry * (1 + lad[-1][0] / 100), "단계익절 끝까지"
                            break
                    peak = max(peak, b["h"])
                    awake = (not morning) or (p["hourFrom"] <= (b["ts"] + timedelta(hours=1)).hour < p["hourTo"])
                    if chk_h and j - k + 1 >= chk_h and awake and peak < entry * (1 + chk_p / 100):
                        ex, why = b["c"] * (1 - slip), "힘없어정리"
                        break
                    # 12/30 엉아: 산 뒤 H시간 지나도 한 번도 +up% 못 가고 지금 산 값 -x% 아래면 -5%까지 안 기다리고 정리
                    ud = opt.get("under")
                    if ud and j > k and j - k + 1 >= ud[0] and peak < entry * (1 + ud[2] / 100) and b["c"] < entry * (1 - ud[1] / 100):
                        ex, why = b["c"] * (1 - slip), "일찍정리"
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
                            bh, bx = opt.get("btcH", 24), opt.get("btcX", 2)   # 12/30: 몇 시간 동안 · 몇 % 빠지면 (기본 24시간 -2%)
                            if bh == 24:
                                bb = btc_at(b["ts"] + timedelta(hours=1))
                                hit = bb is not None and bb[1] <= -bx
                            else:
                                bc = getattr(btc_at, "chg", None)
                                v = bc(b["ts"] + timedelta(hours=1), bh) if bc else None
                                hit = v is not None and v <= -bx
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
                if lad and sold:
                    rest = 1 - sum(fr for fr, _ in sold)
                    parts = sold + ([(rest, ex)] if rest > 1e-9 and why != "단계익절 끝까지" else [])
                    pct = sum(fr * (px * (1 - fee) / (entry * (1 + fee)) - 1) for fr, px in parts) * 100
                    ex = sum(fr * px for fr, px in parts) / sum(fr for fr, _ in parts)
                    why = f"단계익절 {len(sold)}단계" + ("" if why == "단계익절 끝까지" else f"→{why}")
                else:
                    pct = (ex * (1 - fee) / (entry * (1 + fee)) - 1) * 100
                amt = p["invest"] * (0.5 if half else 1)
                if (opt.get("bigRsi") and rs[i] is not None and rs[i] >= opt["bigRsi"]) or \
                   (opt.get("bigVr") and f["vr"] >= opt["bigVr"]):
                    amt *= 2      # 강한 신호면 금액 2배
                won = amt * pct / 100
                # 12/19: 판 뒤에 더 올라갔는지 (24시간·3일 안의 최고가, 산 값 기준 %)
                # 12/20: 익절뿐 아니라 손절·+3% 지키기·힘없어 정리 등 모든 매도에 기록 (익절은 판 봉부터, 나머지는 다음 봉부터)
                j0 = j if why == "익절" else j + 1
                aft24 = (max(c2["h"] for c2 in cs[j0:j0 + 24]) / entry - 1) * 100 if j0 < len(cs) else None
                aft72 = (max(c2["h"] for c2 in cs[j0:j0 + 72]) / entry - 1) * 100 if j0 < len(cs) else None
                trades.append(dict(market=m, name=name, signalTime=cs[i]["t"], entryTime=cs[k]["t"], aft24=aft24, aft72=aft72,
                                   exitTime=cs[j]["t"], entry=entry, exit=ex, stop=stop, target=tgt or "",
                                   why=("재매수→" if leg else "") + why, bars=j - k + 1, pct=pct, won=won, r=pct / stop_p,
                                   amount=amt, slots=max(1, round(amt / p["invest"])), volRatio=f["vr"], rsi=rs[i],
                                   late=cs[k]["ts"] >= mid, peakPct=(peak / entry - 1) * 100,
                                   feat=f.get("feat")))
                if rb and leg == 0 and why == "손절" and rb.get("at"):
                    px = entry * (1 - rb["at"] / 100)
                    k2 = next((jj for jj in range(j, min(j + 1 + rb.get("wait", 24), len(cs))) if cs[jj]["l"] <= px), None)
                    if k2 is not None and rb.get("btc"):     # 다시 살 때도 비트코인 24시간 -2% 이하면 안 삼
                        bb = btc_at(cs[k2]["ts"])
                        if bb is None or bb[1] <= -2:
                            k2 = None
                    if k2 is not None:
                        k, limit, leg = k2, px, 1
                        continue
                break
            free_at = j + opt.get("cd", p["cooldown"])
        out[vi] = (trades, misses)
    return out


def hist_pool(p, progress, cap=260):
    """12/21: 백테스트에 불러올 코인 = '그날그날 거래대금 상위권에 한 번이라도 들었던 코인'.
    원화마켓 전체 일봉을 보고, 하루하루 거래대금(거래량×종가) 순위 topN+20위 안에 든 날이 있으면 후보.
    → 그 시각 상위 60위 안에 들 수 있었던 코인을 빠짐없이 불러오기 위한 것.
    (불러온 뒤 신호는 '그 시각까지의' 1시간봉으로만 판단: 그때 24h 거래대금 10억↑ · 그때 상위 topN위 안.
     나중에 급등해서 거래대금이 커진 건 신호 판단에 안 쓰임)
    이미 상장 폐지된 코인은 거래소에서 봉을 못 받아 빠짐."""
    progress(0, 0, "코인 목록 불러오는 중")
    mk = dt.scanner.krw_markets()
    names = dict(mk)
    tk = dt.scanner.tickers([m for m, _ in mk])
    val = {m: float(tk.get(m, {}).get("acc_trade_price_24h") or 0) for m, _ in mk}
    cand = [m for m, _ in mk if m[4:] not in dt.STABLE]
    daily = {}                      # 날짜 → [(거래대금, 코인)]
    for n, m in enumerate(cand):
        progress(n, len(cand), f"{names.get(m, m)} 그날그날 거래대금 확인 중")
        try:
            ds = dt.fetch_days(m, p["days"] + 5)[-(p["days"] + 1):]
        except Exception:
            continue
        for d in ds:
            daily.setdefault(d["t"][:10], []).append((d["v"] * d["c"], m))
    lim = p["topN"] + 20
    hits = {}
    for day, xs in daily.items():
        for v, m in sorted(xs, reverse=True)[:lim]:
            if v >= p["minValue"] * 0.8:
                hits[m] = hits.get(m, 0) + 1
    pool = sorted(hits, key=lambda m: -hits[m])[:cap]
    note = f"원화마켓 {len(cand)}개 중 그날 거래대금 {lim}위 안에 든 날이 있던 {len(hits)}개" + \
        (f" (많아서 자주 든 순 {cap}개만)" if len(hits) > cap else "")
    drank = {}                      # (날짜, 코인) → 그날 거래대금 순위 (0부터) — 단타·스윙 백테스트가 씀
    for day, xs in daily.items():
        for r, (v, m) in enumerate(sorted(xs, reverse=True)):
            drank[(day, m)] = r
    hist_pool.drank = drank
    return pool, names, val, note


def day_rank_ok(t_iso, m, n, same_day=False):
    """그 신호 때 거래대금 상위 n위 안이었는지 (일봉 기준). 하루 안 봉은 전날 순위로 (미래 정보 안 씀)"""
    dr = getattr(hist_pool, "drank", None)
    if not dr:
        return True
    d = datetime.fromisoformat(t_iso[:10])
    if not same_day:
        d -= timedelta(days=1)
    return dr.get((d.strftime("%Y-%m-%d"), m), 999) < n


def backtest(body=None, progress=lambda d, t, m: None):
    p = bt_params(body)
    pool, names, val, note = hist_pool(p, progress)
    progress(0, len(pool), "기간 확인 중")
    btc = dt.fetch("KRW-BTC", 60, p["days"] * 24 + 1400)
    bcl = [x["c"] for x in btc]
    be = ema(bcl, 20)
    b480, b1200 = ema(bcl, 480), ema(bcl, 1200)
    bends = [x["ts"] + timedelta(hours=1) for x in btc]

    def btc_at(t):
        k = bisect_right(bends, t) - 1
        if k < 24 or not be[k]:
            return None
        return ((bcl[k] / be[k] - 1) * 100, (bcl[k] / bcl[k - 24] - 1) * 100)

    def btc_trend(t):
        k = bisect_right(bends, t) - 1
        if k < 1300 or not b480[k] or not b1200[k]:
            return None
        return ((bcl[k] / b480[k] - 1) * 100, (bcl[k] / b1200[k] - 1) * 100)
    btc_at.trend = btc_trend

    def btc_chg(t, h):         # 12/30: 비트코인 h시간 등락%
        k = bisect_right(bends, t) - 1
        return (bcl[k] / bcl[k - h] - 1) * 100 if k >= h else None
    btc_at.chg = btc_chg
    now = btc[-1]["ts"] if btc else None
    mid = now - timedelta(days=p["days"] / 2)
    total_bars = p["days"] * 24 + 520
    per = {vi: ([], 0) for vi in range(len(BT_VARIANTS))}
    done = 0

    # 12/21: 그 시각 24h 거래대금 순위를 재려고, 코인마다 매시간 24h 거래대금을 저장 (float32 배열)
    from array import array
    hv, hc = {}, {}

    def one(m):
        cs = dt.fetch(m, 60, total_bars)
        if len(cs) < 700:
            return {}
        a, run = array("f"), 0.0
        for n, x in enumerate(cs):
            run += x["c"] * x["v"]
            if n >= 24:
                run -= cs[n - 24]["c"] * cs[n - 24]["v"]
            a.append(run)
        hv[m] = (cs[0]["ts"], a)
        hc[m] = array("f", [x["c"] for x in cs])          # 12/25: 시장 분위기(알트 7일 평균·급등 코인 수) 계산용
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

    # 12/21: 라이브 스캐너처럼 '그 시각 24h 거래대금 상위 topN(60)위 안' 코인 신호만 인정
    def v_at(m, ts):
        s = hv.get(m)
        if not s:
            return 0.0
        n = int((ts - s[0]).total_seconds() // 3600)
        return float(s[1][n]) if 0 <= n < len(s[1]) else 0.0
    _rk = {}

    def in_top(t):
        ts = datetime.fromisoformat(t["signalTime"][:19])
        key = (t["market"], ts)
        if key not in _rk:
            me = v_at(t["market"], ts)
            _rk[key] = sum(1 for m2 in hv if m2 != t["market"] and v_at(m2, ts) > me) < p["topN"]
        return _rk[key]
    outside = {}
    for vi in per:
        keep = [t for t in per[vi][0] if in_top(t)]
        outside[vi] = len(per[vi][0]) - len(keep)
        per[vi] = (keep, per[vi][1])
    note += f" · 신호는 그 시각 거래대금 상위 {p['topN']}위 안만 (라이브와 같게)"

    # 12/25 저녁: 시장 분위기 — 그 시각 거래대금 상위 topN 코인들의 7일 평균 등락 · 최근 7일(6시간마다) 24h +10%↑ 코인 수 평균
    _mk = {}

    def mkt_at(ts, nn=None):
        key = (ts, nn)
        if key not in _mk:
            vals = sorted(((v_at(m2, ts), m2) for m2 in hv), reverse=True)[:nn or p["topN"]]
            S = [m2 for v, m2 in vals if v > 0]

            def cv(m2, back):
                st0, arr = hv[m2][0], hc[m2]
                n = int((ts - st0).total_seconds() // 3600) - back
                return float(arr[n]) if 0 <= n < len(arr) else None
            a7 = [(c1 / c0 - 1) * 100 for m2 in S for c1, c0 in [(cv(m2, 0), cv(m2, 168))] if c1 and c0]
            hot = []
            for j in range(0, 168, 6):
                hot.append(sum(1 for m2 in S for c1, c0 in [(cv(m2, j), cv(m2, j + 24))] if c1 and c0 and (c1 / c0 - 1) * 100 >= 10))
            _mk[key] = (sum(a7) / len(a7) if a7 else 0.0, sum(hot) / len(hot) if hot else 0.0)
        return _mk[key]
    for vi in per:
        mo_ = BT_VARIANTS[vi][-1] if isinstance(BT_VARIANTS[vi][-1], dict) else {}
        mk_ = mo_.get("mkt")
        if not mk_:
            continue
        keep = []
        for t in per[vi][0]:
            a7, h7 = mkt_at(datetime.fromisoformat(t["signalTime"][:19]), mk_.get("n"))
            t["alt7"], t["hot7"] = round(a7, 2), round(h7, 2)
            if a7 >= mk_.get("alt7", -999) and h7 < mk_.get("hot7", 999):
                keep.append(t)
        per[vi] = (keep, per[vi][1])

    # 12/26 밤: 🔥 가격차 과열 필터 — 신호 시각에 빗썸만 해외보다 유난히 비쌌으면 안 삼 (해외에 없는 코인은 그대로 둠)
    gap_note = ""
    if any(isinstance(v[-1], dict) and v[-1].get("gapmax") for v in BT_VARIANTS):
        try:
            import gap as _gap
            progress(len(pool), len(pool), "가격차(해외 시세) 확인 중")
            dl = _gap.DevLookup(p["days"])
            cut_n = {}
            for vi in per:
                g = BT_VARIANTS[vi][-1].get("gapmax") if isinstance(BT_VARIANTS[vi][-1], dict) else None
                if not g:
                    continue
                keep = []
                for t in per[vi][0]:
                    d = dl.at(t["market"], t["signalTime"], 60)
                    t["gapDev"] = None if d is None else round(d, 2)
                    if d is not None and d >= g:
                        cut_n[vi] = cut_n.get(vi, 0) + 1
                        continue
                    keep.append(t)
                per[vi] = (keep, per[vi][1])
            nf = sum(1 for v in dl.cache.values() if not v)
            gap_note = f" · 가격차 필터: 해외 시세 {len(dl.cache) - nf}개 코인 확인 (해외에 없거나 못 받은 {nf}개는 필터 없이 그대로)"
        except Exception as e:
            gap_note = f" · ⚠️ 가격차 필터 오류(필터 없이 계산됨): {str(e)[:60]}"
    note += gap_note

    k = int(p["capital"] // p["invest"]) if p["capital"] else 0
    rank = {m: val.get(m, 0) for m in pool}
    start = now - timedelta(days=p["days"])
    qs = [(start + timedelta(days=p["days"] * k / 4)).strftime("%Y-%m-%dT%H") for k in range(5)]
    qs[-1] = "9999"
    quarter_edges = list(zip(qs, qs[1:]))
    variants, all_trades = [], {}

    def vrow(vname, ts, misses):
        sm = dt.summarize(ts) if ts else {}
        return dict(name=vname, trades=len(ts), misses=misses,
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
                             stressWon=sum(t["won"] for t in ts) - sum(t.get("amount", p["invest"]) for t in ts) * 0.005)
    for vi, (vname, *_r) in enumerate(BT_VARIANTS):
        ts = dt.cap_open(per[vi][0], k, rank)
        ts.sort(key=lambda t: t["entryTime"])
        variants.append(vrow(vname, ts, per[vi][1]))
        all_trades[vi] = ts
    # 앞·뒤 절반 모두 플러스인 것 중 '약한 쪽 절반'이 가장 큰 변형 (한쪽만 좋은 건 우연일 수 있어서)
    main = [i for i, v in enumerate(BT_VARIANTS) if not v[0].startswith("참고")]
    ok = [i for i in main if variants[i]["firstWon"] > 0 and variants[i]["secondWon"] > 0]
    best = max(ok or main, key=lambda i: min(variants[i]["firstWon"], variants[i]["secondWon"]))
    # 실제 하니엉아 규칙(최종 후보 + 그때 10억↑)으로 손절 원인 찾기
    real = next((i for i, v in enumerate(BT_VARIANTS) if isinstance(v[-1], dict) and v[-1].get("minVal")), best)
    if (body or {}).get("only"):
        real = next((i for i, v in enumerate(BT_VARIANTS) if v[0].startswith(body["only"])), real)
    # 12/26 밤: 🔥 산 뒤 가격차 과열이 오면 바로 팔기 — 지금 최종(⭐) 매매에서 파는 때만 바꿔 계산
    if not dt.scanner.UPBIT:
        try:
            import gap as _gap
            dl2 = _gap.DevLookup(p["days"])
            for th in (3, 5):
                ts2, n2 = _gap.overheat_exit(all_trades[0], dl2, th, p["feePct"], p["slipPct"])
                variants.append(vrow(f"참고: ⭐ + 🔥 산 뒤 가격차 +{th}%↑ 튀면 바로 팔기 ({n2}번 바뀜)", ts2, 0))
        except Exception as e:
            variants.append(dict(vrow("", [], 0), name=f"참고: ⚠️ 과열 팔기 계산 오류 (계산 못 함): {str(e)[:60]}"))
    return dict(params=p, coins=len(pool), poolNote=note, mid=mid.strftime("%Y-%m-%d") if mid else None,
                lossStudy=dict(loss_study(all_trades[real]), name=variants[real]["name"]),
                tradesName=variants[real]["name"],
                quarterNames=[f"{a[:10]}~" for a, _ in quarter_edges],
                variants=variants, best=best, bestName=variants[best]["name"],
                trades=all_trades[real], **({"allTrades": all_trades} if (body or {}).get("allTrades") else {}))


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
