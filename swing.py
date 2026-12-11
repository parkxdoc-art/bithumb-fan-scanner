"""스윙 백테스트: 저점에서 사서 크게 먹기 (일봉 기준)

- 신호는 마감된 일봉만 봄 (오늘 진행 중인 봉 제외)
- 신호 다음 날부터 지정가(종가 + limitBuffer%)를 limitWait일 동안 걸어 둠
- 익절가 없음. 아래 '정리 기준'에 걸릴 때만 팔고, 오르는 동안은 계속 들고 감
- 같은 날 손절선과 다른 기준이 겹치면 손절선(장중)을 먼저 맞았다고 봄 (보수적)
- 앞 절반·뒤 절반, 3달씩 4구간, 큰 수익 5번 빼기, 체결 더 나쁘게 확인
"""
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed

import daytrade as dt
import pump
from scanner import ema, sma, now_kst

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
}

EXITS = {
    "1": "① 저점 이탈만",
    "2": "② 저점 이탈 + 20일선 위로 올라탄 뒤 다시 아래 마감",
    "3": "③ 저점 이탈 + 최고가 대비 -15%",
    "4": "④ 저점 이탈 + 최고가 대비 -25%",
    "5": "⑤ 저점 이탈 + 50일선 위로 올라탄 뒤 다시 아래 마감",
    "6": "⑥ ② + 비트코인이 50일선 아래로 내려가면",
}

# (이름, 진입, 정리, 옵션)
# 옵션: btc=비트코인 일봉이 50일선 위일 때만 · btcMax=비트 50일선 거리 이 % 미만 · trail=최고가 대비 몇 % 빠지면 정리(정리 'T')
#       hhMin=90일 고점 대비 이 % 이상(너무 무너진 코인 제외) · vrMin/vrMax=거래량 배수 · rsiMin=일봉 RSI · valMin=신호 날 거래대금
B1 = dict(btc=True)
M = dict(btc=True, btcMax=10)              # 비트코인 50일선 위 0~10%
S = dict(M, valMin=3e9)                    # + 신호 날 거래대금 30억↑
G = dict(S, chg7Min=0, chg7Max=10, e20Min=2)   # 5차 ⭐: + 7일 등락 0~10% + 20일선 위 2%↑
VARIANTS = [
    ("5차 ⭐ 그대로 (7일 0~10% + 20일선 2%↑)", "D", "3", G),
    # 승률 올리기: 본절
    ("⭐ + +6% 가면 본절", "D", "3", dict(G, be=6)),
    ("⭐ + +8% 가면 본절", "D", "3", dict(G, be=8)),
    ("⭐ + +10% 가면 본절", "D", "3", dict(G, be=10)),
    # 약했던 구간 빼기 (5차 ⭐ 매매 기록에서 승률 낮던 곳)
    ("⭐ + 20일선 위 2~8%만 (너무 뜬 것 빼기)", "D", "3", dict(G, e20Max=8)),
    ("⭐ + 90일 고점 -50% 안쪽만", "D", "3", dict(G, hhMin=-50)),
    ("⭐ + 신호날 +10% 미만 (하루에 너무 튄 것 빼기)", "D", "3", dict(G, dayChgMax=10)),
    ("⭐ + 거래량 8배 미만", "D", "3", dict(G, vrMax=8)),
    ("⭐ + 본절 8% + 20일선 2~8%", "D", "3", dict(G, be=8, e20Max=8)),
    # 정리 방법
    ("⭐ · 최고가 -12% 정리", "D", "T", dict(G, trail=12)),
    ("⭐ + 본절 8% · 최고가 -12% 정리", "D", "T", dict(G, be=8, trail=12)),
    # 신호 수 늘리기 (한 달 2번은 적어서)
    ("신호↑ ⭐ + 7일 -3~10%로 넓힘", "D", "3", dict(G, chg7Min=-3)),
    ("신호↑ ⭐ + 거래대금 20억↑로 낮춤", "D", "3", dict(G, valMin=2e9)),
    ("신호↑ ⭐ 조건 + A·B·C 사는 방법도 같이", "ABCD", "3", G),
    ("신호↑ ⭐ + 7일 -3~10% + 20억↑ + 본절 8%", "D", "3", dict(G, chg7Min=-3, valMin=2e9, be=8)),
]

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


def _days(m, n):
    cs = dt.fetch_days(m, n)
    today = now_kst()[:10]
    return [c for c in cs if c["t"][:10] < today]   # 진행 중인 오늘 봉 제외


def _ind(cs):
    cl = [c["c"] for c in cs]
    vo = [c["v"] for c in cs]
    return dict(cl=cl, vo=vo, e20=ema(cl, 20), e50=ema(cl, 50), va=sma(vo, 20),
                rs=dt.rsi_series(cl, 14))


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
    out = {}
    for vi, (vname, kind, ex_k, o) in enumerate(VARIANTS):
        trades, free_at, misses = [], -1, 0
        for i in sig[kind]:
            if i <= free_at:
                continue
            bg = btc.get(cs[i]["t"][:10])
            if o.get("btc") and not (bg and bg[0] is not None and bg[0] > 0):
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
