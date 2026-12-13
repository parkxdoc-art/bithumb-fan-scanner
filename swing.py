"""스윙 백테스트: 저점에서 사서 크게 먹기 (일봉 기준)

- 신호는 마감된 일봉만 봄 (오늘 진행 중인 봉 제외)
- 신호 다음 날부터 지정가(종가 + limitBuffer%)를 limitWait일 동안 걸어 둠
- 익절가 없음. 아래 '정리 기준'에 걸릴 때만 팔고, 오르는 동안은 계속 들고 감
- 같은 날 손절선과 다른 기준이 겹치면 손절선(장중)을 먼저 맞았다고 봄 (보수적)
- 앞 절반·뒤 절반, 3달씩 4구간, 큰 수익 5번 빼기, 체결 더 나쁘게 확인
"""
from bisect import bisect_right
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed

import daytrade as dt
import pump
from scanner import ema, sma, now_kst, KST

BT_DEFAULTS = dict(
    days=730, topN=150, minValue=1e8,   # 코인 목록을 넓게 (지금 거래대금 큰 코인만 보면 결과가 좋게 나올 수 있어서)
    invest=500000, capital=5000000,
    feePct=0.04, slipPct=0.1,
    minVal=1e9,        # 신호 날 하루 거래대금 최소(원)
    limitBuffer=1.0,   # 지정가 = 신호 일봉 종가 × (1 + 이 %)
    limitWait=2,       # 며칠 안에 안 채워지면 취소
    lowLook=10,        # 손절 기준 저점: 최근 며칠 최저가
    lowBuf=1.0,        # 그 저점보다 이 % 아래면 손절
    maxStop=20.0,      # 손절선이 매수가에서 이 %보다 멀면 안 삼 (너무 큰 손실 방지)
    maxHold=20,        # 최대 보유 일수 (7·15·20·30일 비교에서 20일이 손익÷최대손실 1등)
    cooldown=5,        # 같은 코인 청산 뒤 며칠 쉼
)

ENTRIES = {
    "A": "A. 큰 하락 후 반등: 90일 고점 대비 -40%↓ 상태에서 종가가 20일선 위로 다시 올라옴 + 거래량 1.5배↑",
    "B": "B. 바닥 박스 돌파: 180일 고점 대비 -30%↓ · 30일 박스(폭 40%↓) 위로 마감 + 거래량 2배↑",
    "C": "C. 과매도 탈출: 최근 10일 안에 RSI 30↓ → 오늘 RSI 40 위로 + 저점이 직전 저점보다 안 낮음",
    "D": "D. 기준용: 종가가 20일선 위로 다시 올라옴 + 거래량 1.5배↑ (하락폭 안 봄)",
    "F": "F. 피보·채널: 최근 저점이 채널 아래쪽 선 3% 안 + 피보 0~0.5 구간 + 양봉 + 5일선 위로 꺾임 + 거래량 2배↑",
    "G": "G. 채널 돌파: 종가가 위쪽 채널 선(피보 1)을 처음 넘어 마감 + 양봉 + 거래량 2배↑",
}

EXITS = {
    "1": "① 저점 이탈만",
    "2": "② 저점 이탈 + 20일선 위로 올라탄 뒤 다시 아래 마감",
    "3": "③ 저점 이탈 + 최고가 대비 -15%",
    "4": "④ 저점 이탈 + 최고가 대비 -25%",
    "5": "⑤ 저점 이탈 + 50일선 위로 올라탄 뒤 다시 아래 마감",
    "6": "⑥ ② + 비트코인이 50일선 아래로 내려가면",
    "F": "Ⓕ 저점 이탈(피보 0 아래) 손절 + 피보 목표(0.618 또는 1) 도달 시 익절",
}

# ── 피보·채널 (사람 감 없이 숫자로 긋기) ──
# 고점·저점 = 앞뒤 FIB_N봉 중 가장 높은/낮은 봉 (뒤 FIB_N봉이 지나야 확정 → 미래 안 봄)
# 위쪽 선 = 최근 확정 고점 2개 연결, 아래쪽 선 = 최근 확정 저점 2개 연결 (FIB_LOOK봉 안)
# 피보 0 = 최근 lowLook일 최저가, 피보 1 = 오늘 위치에서 위쪽 선 가격
FIB_N = 5
FIB_LOOK = 120


def _pivots(cs, n=FIB_N):
    hp, lp = [], []
    for k in range(n, len(cs) - n):
        w = cs[k - n:k + n + 1]
        if cs[k]["h"] >= max(c["h"] for c in w):
            hp.append(k)
        if cs[k]["l"] <= min(c["l"] for c in w):
            lp.append(k)
    return hp, lp


def _line(cs, ks, key, i):
    """확정된 피벗 중 최근 2개(간격 FIB_N봉↑)를 이은 선의 함수. 없으면 None"""
    j = bisect_right(ks, i - FIB_N)
    got = [k for k in ks[:j] if k >= i - FIB_LOOK]
    if len(got) < 2:
        return None
    k2 = got[-1]
    k1 = next((k for k in reversed(got[:-1]) if k2 - k >= FIB_N), None)
    if k1 is None:
        return None
    v1, v2 = cs[k1][key], cs[k2][key]
    return lambda x: v1 + (v2 - v1) * (x - k1) / (k2 - k1)


def _fib(cs, P, i, look):
    up, lo = _line(cs, P[0], "h", i), _line(cs, P[1], "l", i)
    if not up or not lo:
        return None
    w = cs[i - look + 1:i + 1]
    k0 = min(range(len(w)), key=lambda x: w[x]["l"]) + i - look + 1
    f0, f1 = cs[k0]["l"], up(i)
    lw = lo(k0)
    if f1 <= f0 * 1.05 or lw <= 0:
        return None
    return dict(f0=f0, f1=f1, pos=(cs[i]["c"] - f0) / (f1 - f0), touch=f0 <= lw * 1.03, lower=lo(i))


# (이름, 진입, 정리, 옵션)
# 옵션: btc=비트코인 일봉이 50일선 위일 때만 · btcMax=비트 50일선 거리 이 % 미만 · trail=최고가 대비 몇 % 빠지면 정리(정리 'T')
#       hhMin=90일 고점 대비 이 % 이상(너무 무너진 코인 제외) · vrMin/vrMax=거래량 배수 · rsiMin=일봉 RSI · valMin=신호 날 거래대금
B1 = dict(btc=True)
M = dict(btc=True, btcMax=10)              # 비트코인 50일선 위 0~10%
S = dict(M, valMin=3e9)                    # + 신호 날 거래대금 30억↑
G = dict(S, chg7Min=0, chg7Max=10, e20Min=2)   # 5차 ⭐: + 7일 등락 0~10% + 20일선 위 2%↑
FINAL = dict(G, vrMax=8)                   # ✅ 스윙 최종 규칙 (6차 ⭐)
FINAL_BE = dict(FINAL, be=8)               # 승률형: +8% 가면 본절
VARIANTS = [
    ("최종 기본형", "D", "3", FINAL),
    ("최종 승률형 (+8% 가면 본절)", "D", "3", FINAL_BE),
    ("참고: 5차 ⭐ (거래량 상한 없음)", "D", "3", G),
    ("참고: 최종 + 7일 -3~10%로 넓힘", "D", "3", dict(FINAL, chg7Min=-3)),
    # 채널 돌파 실험 (2026-12-13 2차). 1차 '채널 하단 반등'은 107번 +3만 · 손실 구간 -108만으로 탈락
    ("채널 돌파 → 최고가 -15% 정리", "G", "3", {}),
    ("채널 돌파 + 비트 50일선 위 0~10%", "G", "3", M),
    ("채널 돌파 + 비트 0~10% + 본절 8%", "G", "3", dict(M, be=8)),
    ("채널 돌파 + 비트 0~10% + 거래대금 30억↑", "G", "3", S),
    ("채널 돌파 + 비트 0~10% · 최고가 -25% 정리", "G", "4", M),
]

# ── 업비트 전용 실험 (EXCHANGE=upbit 일 때만): 업비트 결과에서 보인 실마리 ──
UPBIT_VARIANTS = [
    ("빗썸 최종 승률형 그대로 (비교용)", "D", "3", FINAL_BE),
    ("업비트: 비트 50일선 위 5~10%일 때만", "D", "3", dict(G, btcMin=5)),
    ("업비트: 신호 날 거래대금 100억↑", "D", "3", dict(G, valMin=1e10)),
    ("업비트: 거래량 1.5~3배만", "D", "3", dict(G, vrMax=3)),
    ("업비트: 비트 5~10% + 거래대금 100억↑", "D", "3", dict(G, btcMin=5, valMin=1e10)),
    ("업비트: 비트 5~10% + 거래량 1.5~3배", "D", "3", dict(G, btcMin=5, vrMax=3)),
    ("업비트: 비트 5~10% + 거래대금 100억↑ + 본절 8%", "D", "3", dict(G, btcMin=5, valMin=1e10, be=8)),
    ("업비트: 비트 3~10%일 때만", "D", "3", dict(G, btcMin=3)),
    ("업비트: 비트 5~10% · 최고가 -12% 정리", "D", "T", dict(G, btcMin=5, trail=12)),
]
if dt.scanner.UPBIT:
    VARIANTS = UPBIT_VARIANTS

SW_EDGES = {
    "90일 고점 대비%": [-80, -70, -60, -50, -40, -30],
    "거래량 배수(20일)": [1.5, 2, 3, 5, 8],
    "일봉 RSI": [35, 40, 45, 50, 55, 60, 65],
    "20일선 거리%": [0, 2, 5, 10, 15],
    "7일 등락%": [-10, 0, 10, 20, 30, 50],
    "손절선 거리%": [5, 8, 12, 16],
    "비트 50일선 거리%": [-10, -5, 0, 5, 10],
    "신호날 등락%": [0, 3, 6, 10, 15, 25],
    "하루 거래대금(억)": [10, 30, 100, 300],
    "피보 위치": [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1],
}


def bt_params(body=None):
    p = dict(BT_DEFAULTS)
    for k, v in (body or {}).items():
        if k in p:
            try:
                p[k] = float(v) if isinstance(p[k], float) else int(float(v))
            except (TypeError, ValueError):
                pass
    p["days"] = max(120, min(int(p["days"]), 1100))
    p["topN"] = max(5, min(int(p["topN"]), 150))
    p["limitWait"] = max(1, int(p["limitWait"]))
    p["lowLook"] = max(3, int(p["lowLook"]))
    return p


def _now():
    return datetime.now(KST).replace(tzinfo=None)


def _days(m, n, keep_open=False):
    """일봉. 기본은 마감된 봉만 (봉 시작 + 1일이 지난 것). keep_open=True면 진행 중인 봉도 포함"""
    cs = dt.fetch_days(m, n)
    if keep_open:
        return cs
    now = _now()
    return [c for c in cs if c["ts"] + timedelta(days=1) <= now]


def _ind(cs):
    cl = [c["c"] for c in cs]
    vo = [c["v"] for c in cs]
    return dict(cl=cl, vo=vo, e20=ema(cl, 20), e50=ema(cl, 50), va=sma(vo, 20),
                rs=dt.rsi_series(cl, 14), s5=sma(cl, 5))


def _signal(cs, I, i, kind):
    cl, vo, e20, va, rs = I["cl"], I["vo"], I["e20"], I["va"], I["rs"]
    if i < 200 or not e20[i] or not e20[i - 1] or not va[i - 1]:
        return False
    vr = vo[i] / va[i - 1] if va[i - 1] else 0
    if kind in ("A", "D"):
        cross = cl[i] > e20[i] and cl[i - 1] <= e20[i - 1] and vr >= 1.5
        if kind == "D":
            return cross
        hh = max(c["h"] for c in cs[i - 90:i + 1])
        return cross and cl[i] <= hh * 0.6
    if kind == "B":
        box = cs[i - 30:i]
        top, bot = max(c["h"] for c in box), min(c["l"] for c in box)
        hh = max(c["h"] for c in cs[i - 180:i + 1])
        return (top / bot - 1 <= 0.4 and cl[i] > top and vr >= 2 and cl[i] <= hh * 0.7)
    if kind == "C":
        if rs[i] is None or rs[i - 1] is None:
            return False
        low_rsi = min((r for r in rs[i - 10:i] if r is not None), default=100)
        recent = min(c["l"] for c in cs[i - 10:i + 1])
        before = min(c["l"] for c in cs[i - 40:i - 10])
        return low_rsi < 30 and rs[i] > 40 and rs[i - 1] <= 40 and recent >= before * 0.97
    return False


def _feat(cs, I, i, btc_gap, val):
    cl = I["cl"]
    hh = max(c["h"] for c in cs[i - 90:i + 1])
    va = I["va"][i - 1]
    return {"90일 고점 대비%": (cl[i] / hh - 1) * 100,
            "거래량 배수(20일)": I["vo"][i] / va if va else None,
            "일봉 RSI": I["rs"][i],
            "20일선 거리%": (cl[i] / I["e20"][i] - 1) * 100 if I["e20"][i] else None,
            "7일 등락%": (cl[i] / cl[i - 7] - 1) * 100,
            "비트 50일선 거리%": btc_gap,
            "신호날 등락%": (cl[i] / cl[i - 1] - 1) * 100,
            "하루 거래대금(억)": val / 1e8}


def _bt_coin(cs, p, mid, start, m, name, btc):
    I = _ind(cs)
    cl, e20, e50 = I["cl"], I["e20"], I["e50"]
    fee, slip = p["feePct"] / 100, p["slipPct"] / 100
    sig = {}
    for kind in "ABCD":
        sig[kind] = [i for i in range(200, len(cs) - 1)
                     if cs[i]["ts"] >= start and cs[i]["c"] * cs[i]["v"] >= p["minVal"] and _signal(cs, I, i, kind)]
    sig["ABCD"] = sorted(set(sig["A"] + sig["B"] + sig["C"] + sig["D"]))
    P = _pivots(cs)
    fibs = {}

    def fb(i):
        if i not in fibs:
            fibs[i] = _fib(cs, P, i, p["lowLook"])
        return fibs[i]

    s5 = I["s5"]
    sig["F"] = []
    for i in range(200, len(cs) - 1):
        if cs[i]["ts"] < start or cs[i]["c"] * cs[i]["v"] < p["minVal"] or not s5[i] or not s5[i - 1] or not I["va"][i - 1]:
            continue
        b = cs[i]
        if not (b["c"] > b["o"] and b["c"] > s5[i] > s5[i - 1] and I["vo"][i] >= I["va"][i - 1] * 2):
            continue
        f = fb(i)
        if f and f["touch"] and 0 < f["pos"] <= 0.5 and b["c"] > f["lower"]:
            sig["F"].append(i)
    sig["G"] = []
    for i in range(200, len(cs) - 1):
        if cs[i]["ts"] < start or cs[i]["c"] * cs[i]["v"] < p["minVal"] or not I["va"][i - 1]:
            continue
        b = cs[i]
        if not (b["c"] > b["o"] and I["vo"][i] >= I["va"][i - 1] * 2):
            continue
        up = _line(cs, P[0], "h", i)
        if up and b["c"] > up(i) and cs[i - 1]["c"] <= up(i - 1):
            sig["G"].append(i)
    out = {}
    for vi, (vname, kind, ex_k, o) in enumerate(VARIANTS):
        trades, free_at, misses = [], -1, 0
        for i in sig[kind]:
            if i <= free_at:
                continue
            bg = btc.get(cs[i]["t"][:10])
            if o.get("btc") and not (bg and bg[0] is not None and bg[0] > o.get("btcMin", 0)):
                continue
            if o.get("btcMax") and bg and bg[0] is not None and bg[0] >= o["btcMax"]:
                continue
            hh = max(c["h"] for c in cs[i - 90:i + 1])
            if "hhMin" in o and (cl[i] / hh - 1) * 100 < o["hhMin"]:
                continue
            vr = I["vo"][i] / I["va"][i - 1] if I["va"][i - 1] else 0
            if (o.get("vrMin") and vr < o["vrMin"]) or (o.get("vrMax") and vr >= o["vrMax"]):
                continue
            if o.get("rsiMin") and (I["rs"][i] is None or I["rs"][i] < o["rsiMin"]):
                continue
            if o.get("valMin") and cs[i]["c"] * cs[i]["v"] < o["valMin"]:
                continue
            if o.get("chg7Max") and (cl[i] / cl[i - 7] - 1) * 100 >= o["chg7Max"]:
                continue
            if o.get("e20Max") and (cl[i] / I["e20"][i] - 1) * 100 >= o["e20Max"]:
                continue
            if "chg7Min" in o and (cl[i] / cl[i - 7] - 1) * 100 < o["chg7Min"]:
                continue
            if o.get("e20Min") and (cl[i] / I["e20"][i] - 1) * 100 < o["e20Min"]:
                continue
            if o.get("dayChgMin") and (cl[i] / cl[i - 1] - 1) * 100 < o["dayChgMin"]:
                continue
            if o.get("dayChgMax") and (cl[i] / cl[i - 1] - 1) * 100 >= o["dayChgMax"]:
                continue
            if o.get("btc20") and not (bg and bg[1] is not None and bg[1] > 0):
                continue
            if o.get("fibMax") is not None:
                f = fb(i)
                if not f or not (0 <= f["pos"] <= o["fibMax"]):
                    continue
            s0 = i
            if o.get("confirm"):   # 다음 날 종가가 신호날 종가보다 높게 마감해야 그다음 날 주문
                if i + 2 >= len(cs) or cl[i + 1] <= cl[i]:
                    continue
                s0 = i + 1
            stop = min(c["l"] for c in cs[s0 - p["lowLook"] + 1:s0 + 1]) * (1 - p["lowBuf"] / 100)
            limit = cl[s0] * (1 + o.get("buf", p["limitBuffer"]) / 100)
            if (1 - stop / limit) * 100 > o.get("stopMax", p["maxStop"]):
                continue
            wait = o.get("wait", p["limitWait"])
            k = None
            for j in range(s0 + 1, min(s0 + 1 + wait, len(cs))):
                if cs[j]["l"] <= limit:
                    k = j
                    break
            if k is None:
                misses += 1
                free_at = s0 + wait
                continue
            entry = min(cs[k]["o"], limit)
            if entry <= stop:
                continue
            tgt = None
            if ex_k == "F":
                f = fb(i)
                tgt = f["f0"] + (f["f1"] - f["f0"]) * o.get("tgt", 1.0)
                if tgt <= entry * 1.02:   # 목표까지 2%도 안 남으면 안 삼
                    continue
            peak, why, ex = entry, None, None
            arm20 = arm50 = armb = armb20 = False   # 선 위로 한 번 올라탄 뒤에 다시 깨야 정리 (바닥에서 사자마자 팔지 않게)
            last = min(k + p["maxHold"], len(cs) - 1)
            for j in range(k, last + 1):
                b = cs[j]
                line = stop
                if ex_k == "3":
                    line = max(line, peak * 0.85)
                elif ex_k == "4":
                    line = max(line, peak * 0.75)
                elif ex_k == "T":
                    line = max(line, peak * (1 - o["trail"] / 100))
                if o.get("be") and peak >= entry * (1 + o["be"] / 100):
                    line = max(line, entry * 1.003)   # 본절 (수수료만큼 위)
                if b["l"] <= line:
                    ex = min(b["o"], line) if j > k else line
                    why = "손절(저점 이탈)" if line == stop else ("본절" if o.get("be") and line == entry * 1.003 else "최고가 대비 하락")
                    ex *= (1 - slip)
                    break
                if tgt and b["h"] >= tgt:
                    ex = (max(b["o"], tgt) if j > k else tgt) * (1 - slip)
                    why = "피보 목표 익절"
                    peak = max(peak, b["h"])
                    break
                peak = max(peak, b["h"])
                if j == k:
                    continue
                hit = None
                g = btc.get(b["t"][:10])
                if ex_k in ("2", "6") and e20[j]:
                    if arm20 and b["c"] < e20[j]:
                        hit = "20일선 아래 마감"
                    arm20 = arm20 or b["c"] > e20[j]
                elif ex_k == "5" and e50[j]:
                    if arm50 and b["c"] < e50[j]:
                        hit = "50일선 아래 마감"
                    arm50 = arm50 or b["c"] > e50[j]
                if not hit and ex_k == "6" and g and g[0] is not None:
                    if armb and g[0] < 0:
                        hit = "비트코인 50일선 아래"
                    armb = armb or g[0] > 0
                if not hit and o.get("btcExit20") and g and g[1] is not None:
                    if armb20 and g[1] < 0:
                        hit = "비트코인 20일선 아래"
                    armb20 = armb20 or g[1] > 0
                if hit:
                    ex, why = b["c"] * (1 - slip), hit
                    break
            if why is None:
                j = last
                ex = cs[j]["c"] * (1 - slip)
                why = "보유 중(기간 끝)" if j == len(cs) - 1 else "최대 보유 청산"
            pct = (ex * (1 - fee) / (entry * (1 + fee)) - 1) * 100
            won = p["invest"] * pct / 100
            stop_pct = (1 - stop / entry) * 100
            ft = _feat(cs, I, i, bg[0] if bg else None, cs[i]["c"] * cs[i]["v"])
            ft["손절선 거리%"] = stop_pct
            f = fb(i)
            ft["피보 위치"] = f["pos"] if f else None
            trades.append(dict(market=m, name=name, signalTime=cs[i]["t"][:10], entryTime=cs[k]["t"][:10],
                               exitTime=cs[j]["t"][:10], entry=entry, exit=ex, stop=stop, target="",
                               why=why, bars=j - k + 1, pct=pct, won=won, r=pct / max(stop_pct, 0.1),
                               amount=p["invest"], late=cs[k]["ts"] >= mid,
                               peakPct=(peak / entry - 1) * 100, feat=ft))
            free_at = j + p["cooldown"]
        out[vi] = (trades, misses)
    return out


def backtest(body=None, progress=lambda d, t, m: None):
    p = bt_params(body)
    pool, names, val = dt._pool(dict(dt.DEFAULTS, topN=p["topN"], minValue=p["minValue"]), progress)
    n = p["days"] + 260
    progress(0, len(pool), "비트코인 일봉 불러오는 중")
    b = _days("KRW-BTC", n)
    bcl = [x["c"] for x in b]
    be = ema(bcl, 50)
    be20 = ema(bcl, 20)
    btc = {x["t"][:10]: ((bcl[k] / be[k] - 1) * 100, (bcl[k] / be20[k] - 1) * 100 if be20[k] else None)
           for k, x in enumerate(b) if be[k]}
    if not b:
        raise RuntimeError("비트코인 일봉을 못 불러왔어요")
    now = b[-1]["ts"]
    start = now - timedelta(days=p["days"])
    mid = now - timedelta(days=p["days"] / 2)
    per = {vi: ([], 0) for vi in range(len(VARIANTS))}
    done = 0

    def one(m):
        cs = _days(m, n)
        if len(cs) < 260:
            return {}
        return _bt_coin(cs, p, mid, start, m, names.get(m, m), btc)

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
    qs = [(start + timedelta(days=p["days"] * q / 4)).strftime("%Y-%m-%d") for q in range(5)]
    qs[-1] = "9999"
    qe = list(zip(qs, qs[1:]))
    variants, all_trades = [], {}
    for vi, (vname, _kind, _ex, o) in enumerate(VARIANTS):
        ts = per[vi][0]
        if o.get("perDay"):   # 같은 날 신호가 여러 개면 신호 날 거래대금 큰 순서로 몇 개만
            by = {}
            for t in sorted(ts, key=lambda t: -(t["feat"].get("하루 거래대금(억)") or 0)):
                by.setdefault(t["entryTime"], []).append(t)
            ts = [t for g in by.values() for t in g[:o["perDay"]]]
        ts = dt.cap_open(ts, min(k, o["maxOpen"]) if o.get("maxOpen") else k, rank)
        ts.sort(key=lambda t: t["entryTime"])
        sm = dt.summarize(ts) if ts else {}
        wins = sorted(t["won"] for t in ts)
        variants.append(dict(name=vname, trades=len(ts), misses=per[vi][1],
                             winRate=sm.get("winRate", 0), totalWon=sm.get("totalWon", 0),
                             maxDDWon=sm.get("maxDDWon", 0), pfWon=sm.get("pfWon"),
                             firstWon=sum(t["won"] for t in ts if not t["late"]),
                             secondWon=sum(t["won"] for t in ts if t["late"]),
                             exits=sm.get("exitsAll", {}),
                             avgDays=round(sum(t["bars"] for t in ts) / len(ts), 1) if ts else 0,
                             bestPct=max((t["pct"] for t in ts), default=0),
                             avgWinPct=(sum(t["pct"] for t in ts if t["won"] > 0) / max(1, sum(t["won"] > 0 for t in ts))),
                             avgLossPct=(sum(t["pct"] for t in ts if t["won"] <= 0) / max(1, sum(t["won"] <= 0 for t in ts))),
                             perMonth=round(len(ts) / (p["days"] / 30.4), 1),
                             retDD=(sm.get("totalWon", 0) / sm["maxDDWon"]) if sm.get("maxDDWon") else None,
                             quarters=[round(sum(t["won"] for t in ts if q0 <= t["entryTime"] < q1)) for q0, q1 in qe],
                             noTop5=sum(wins[:-5]) if len(wins) > 5 else 0,
                             stressWon=sum(wins) - len(ts) * p["invest"] * 0.01))
        all_trades[vi] = ts
    # 3달씩 4구간이 모두 플러스 + 큰 수익 5번 빼도 플러스 + 매매 30번↑
    cand = range(len(variants))
    ok = [i for i in cand if all(q > 0 for q in variants[i]["quarters"]) and variants[i]["noTop5"] > 0
          and variants[i]["trades"] >= 30]
    # 그중 '총 손익 ÷ 최대 손실 구간'이 가장 큰 것 (같은 손실로 가장 많이 번 것)
    best = max(ok or cand, key=lambda i: variants[i]["retDD"] or 0)
    if (body or {}).get("only"):
        best = next((i for i, v in enumerate(VARIANTS) if v[0].startswith(body["only"])), best)
    return dict(params=p, coins=len(pool), mid=mid.strftime("%Y-%m-%d"),
                entries=ENTRIES, exitNames=EXITS,
                lossStudy=dict(pump.loss_study(all_trades[best], SW_EDGES), name=variants[best]["name"]),
                quarterNames=[f"{a}~" for a, _ in qe],
                variants=variants, best=best, bestName=variants[best]["name"],
                tradesName=variants[best]["name"], trades=all_trades[best])


# ───────────────────────── 실시간 스윙 검색 (최종 규칙) ─────────────────────────
LIVE_DEFAULTS = dict(topN=150, minValue=1e8)
RULE = dict(e20Min=2, vrMin=1.5, vrMax=8, chg7Min=0, chg7Max=10, valMin=3e9, btcMin=0, btcMax=10,
            buf=1.0, wait=2, lowLook=10, lowBuf=1.0, maxStop=20.0, trail=15, be=8, maxHold=20)
if dt.scanner.UPBIT:
    # 업비트 2년 백테: '비트 50일선 위 5~10%'(거래량 상한·본절 없음)가 가장 좋음
    # 32번 · 56% · +119만 · 최대 손실 -13만 (엄격 기준은 아슬아슬하게 못 넘음 → 모의매수로 확인)
    RULE.update(btcMin=5, vrMax=1e9, be=0)


def live_params(body=None):
    p = dict(LIVE_DEFAULTS)
    for k, v in (body or {}).items():
        if k in p:
            try:
                p[k] = float(v) if isinstance(p[k], float) else int(float(v))
            except (TypeError, ValueError):
                pass
    p["topN"] = max(5, min(int(p["topN"]), 200))
    return p


def _eval(cs, I, i, btc_gap):
    """마감 일봉 i가 최종 규칙에 맞는지: (20일선 회복 여부, 조건 목록[(통과, 설명)], 숫자들)"""
    cl, e20, va = I["cl"], I["e20"], I["va"]
    if i < 60 or not e20[i] or not e20[i - 1] or not va[i - 1]:
        return False, [], {}
    cross = cl[i] > e20[i] and cl[i - 1] <= e20[i - 1]
    vr = I["vo"][i] / va[i - 1]
    g20 = (cl[i] / e20[i] - 1) * 100
    c7 = (cl[i] / cl[i - 7] - 1) * 100
    val = cl[i] * I["vo"][i]
    stop = min(c["l"] for c in cs[i - RULE["lowLook"] + 1:i + 1]) * (1 - RULE["lowBuf"] / 100)
    limit = cl[i] * (1 + RULE["buf"] / 100)
    sp = (1 - stop / limit) * 100
    R = RULE
    checks = [
        (cross, "일봉 종가가 20일선 위로 다시 올라옴"),
        (g20 >= R["e20Min"], f"20일선보다 {g20:+.1f}% 위 (2% 이상 필요)"),
        (R["vrMin"] <= vr < R["vrMax"], f"거래량 20일 평균의 {vr:.1f}배 ({'1.5배 이상' if R['vrMax'] > 100 else '1.5~8배'})"),
        (R["chg7Min"] <= c7 < R["chg7Max"], f"7일 등락 {c7:+.1f}% (0~10%)"),
        (val >= R["valMin"], f"신호 날 거래대금 {val / 1e8:,.0f}억 (30억 이상)"),
        (btc_gap is not None and R["btcMin"] < btc_gap < R["btcMax"],
         f"비트코인이 50일선보다 {btc_gap:+.1f}% ({R['btcMin']:g}~{R['btcMax']:g}%)" if btc_gap is not None else "비트코인 정보 없음"),
        (sp <= R["maxStop"], f"손절선까지 {sp:.1f}% (20% 이하)"),
    ]
    info = dict(close=cl[i], limit=limit, stop=stop, stopPct=sp, volRatio=vr, gap20=g20, chg7=c7,
                value=val, rsi=I["rs"][i], signalTime=cs[i]["t"][:10])
    return cross, checks, info


def live(p, progress=lambda d, t, m: None):
    pool, names, _ = dt._pool(dict(dt.DEFAULTS, topN=p["topN"], minValue=p["minValue"]), progress)
    progress(0, len(pool), "비트코인 일봉 불러오는 중")
    b = _days("KRW-BTC", 120)
    if len(b) < 60:
        raise RuntimeError("비트코인 일봉을 못 불러왔어요")
    bcl = [x["c"] for x in b]
    be = ema(bcl, 50)
    bmap = {x["t"][:10]: (bcl[k] / be[k] - 1) * 100 for k, x in enumerate(b) if be[k]}
    btc_now = bmap.get(b[-1]["t"][:10])
    try:
        tk = dt.scanner.tickers(pool)
    except Exception:
        tk = {}
    rows, done = [], 0

    def one(m):
        cs = _days(m, 120)
        if len(cs) < 70:
            return []
        I = _ind(cs)
        out = []
        for back, left in ((0, 2), (1, 1)):    # 어제 마감 신호(오늘·내일 주문) / 그제 신호(오늘까지 주문)
            i = len(cs) - 1 - back
            cross, checks, info = _eval(cs, I, i, bmap.get(cs[i]["t"][:10]))
            if not cross:
                continue
            ok = all(c for c, _ in checks)
            filled = back == 1 and cs[-1]["l"] <= info["limit"]
            out.append(dict(info, market=m, name=names.get(m, m), symbol=m[4:], ok=ok, daysLeft=left,
                            filledYesterday=filled, now=float((tk.get(m) or {}).get("trade_price") or 0) or None,
                            checks=[dict(ok=c, text=t) for c, t in checks], failed=sum(not c for c, _ in checks)))
        return out

    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(one, m): m for m in pool}
        for fu in as_completed(futs):
            done += 1
            progress(done, len(pool), f"{names.get(futs[fu], futs[fu])} 확인 중")
            try:
                rows += fu.result()
            except Exception:
                pass
    rows.sort(key=lambda r: (not r["ok"], r["failed"], -r["value"]))
    last = b[-1]["ts"]
    return dict(time=now_kst(), params=p, rule=RULE, coins=len(pool), btcGap=btc_now,
                btcOk=btc_now is not None and RULE["btcMin"] < btc_now < RULE["btcMax"],
                lastClosed=b[-1]["t"][:10], nextClose=(last + timedelta(days=2)).strftime("%m-%d %H:%M"),
                rows=rows)


def paper_one(tr, cache):
    """모의·실제 보유 스윙 한 건을 일봉으로 따라가며 지금 상태 계산 (진행 중인 오늘 봉도 봄 → 장중 손절선 이탈도 잡음)"""
    FEE, SLIP = 0.0004, 0.001
    m = tr["market"]
    if m not in cache:
        cache[m] = _days(m, 60, keep_open=True)
    cs = cache[m]
    sig = str(tr["signalTime"])[:10]
    i = next((k for k, c in enumerate(cs) if c["t"][:10] == sig), None)
    base = dict(id=tr.get("id"), last=cs[-1]["c"] if cs else None, lastTime=cs[-1]["t"] if cs else None)
    if i is None and not tr.get("fixedFill"):
        return dict(base, status="신호 날짜를 못 찾음")
    amount = float(tr.get("amount") or 500000)
    stop = float(tr["stop"])
    be = float(tr.get("be") or 0)
    trail = float(tr.get("trail") or RULE["trail"])
    max_hold = int(tr.get("maxHold") or RULE["maxHold"])
    now = _now()
    closed = lambda j: cs[j]["ts"] + timedelta(days=1) <= now
    if tr.get("fixedFill"):            # 실제로 산 코인: 산 날·산 가격을 직접 넣은 경우
        fd = str(tr.get("fillDate") or sig)[:10]
        k = next((j for j, c in enumerate(cs) if c["t"][:10] >= fd), len(cs) - 1)
        entry = float(tr["fixedFill"])
    else:
        lim = float(tr["limit"])
        wait = int(tr.get("wait") or RULE["wait"])
        k = next((j for j in range(i + 1, min(i + 1 + wait, len(cs))) if cs[j]["l"] <= lim), None)
        if k is None:
            if len(cs) - 1 >= i + wait and closed(i + wait):
                return dict(base, status="미체결 취소")
            return dict(base, status="주문 대기", note=f"지정가 {lim:,.8g}원 이하로 내려오면 체결 (신호 다음 날부터 {wait}일)")
        entry = min(cs[k]["o"], lim)
    peak = entry

    def res(ex, why, j):
        net = (ex * (1 - FEE) - entry * (1 + FEE)) / (entry * (1 + FEE))
        return dict(base, status=why, fill=entry, fillTime=cs[k]["t"][:10], exit=ex, exitTime=cs[j]["t"][:10],
                    pct=net * 100, won=amount * net, peakPct=(peak / entry - 1) * 100)

    for j in range(k, len(cs)):
        b = cs[j]
        line, kind = stop, "손절(저점 이탈)"
        if peak * (1 - trail / 100) > line:
            line, kind = peak * (1 - trail / 100), f"최고가 대비 -{trail:g}% 정리"
        if be and peak >= entry * (1 + be / 100) and entry * 1.003 > line:
            line, kind = entry * 1.003, "본절 정리"
        if b["l"] <= line:
            ex = (min(b["o"], line) if j > k else line) * (1 - SLIP)
            return res(ex, kind, j)
        peak = max(peak, b["h"])
        if j - k >= max_hold and closed(j):
            return res(b["c"] * (1 - SLIP), f"{max_hold}일 정리", j)
    # 아직 보유 중: 지금 정리선 알려주기
    line, kind = stop, "손절선(최근 10일 저점 -1%)"
    if peak * (1 - trail / 100) > line:
        line, kind = peak * (1 - trail / 100), f"최고가 대비 -{trail:g}% 선"
    if be and peak >= entry * (1 + be / 100) and entry * 1.003 > line:
        line, kind = entry * 1.003, "본절선(산 가격)"
    held = len(cs) - 1 - k
    end = (cs[k]["ts"] + timedelta(days=max_hold + 1)).strftime("%m-%d")
    net = (cs[-1]["c"] * (1 - FEE) - entry * (1 + FEE)) / (entry * (1 + FEE))
    near = cs[-1]["c"] <= line * 1.03
    return dict(base, status="보유중", fill=entry, fillTime=cs[k]["t"][:10], exit=None, exitTime=None,
                pct=net * 100, won=amount * net, peakPct=(peak / entry - 1) * 100, line=line, lineKind=kind,
                heldDays=held, endDate=end, near=near,
                note=f"정리선 {line:,.8g}원 ({kind}) · 이 값 아래로 내려가면 바로 정리 · {max_hold}일째({end}) 마감에 정리"
                     + (" · ⚠️ 정리선까지 3% 안 남았어요" if near else ""))
