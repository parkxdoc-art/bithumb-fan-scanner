"""단타 스캐너 + 백테스트 (기본 15분봉, 30분·1시간·4시간봉도 선택 가능)

필터 (모두 통과해야 신호):
  - 비트코인 1시간봉 종가 > EMA20 (끌 수 있음)
  - 가격 > VWAP, EMA9 > EMA20, RSI <= 과열 기준
신호:
  돌파      - 빗각 위에서 1-2-3 하락추세선을 강한 거래량으로 돌파
  빗각눌림  - 상승 빗각 리테스트 지지 (거래량 줄어든 눌림 후 양봉)
  VWAP지지  - 최근 거래량 폭발 양봉 이후, VWAP까지 눌렸다가 위에서 양봉 마감 (눌림 봉 거래량 적음)
매매 가정 (백테스트):
  - 신호봉 다음 봉 시가에 매수 (미래 데이터 사용 안 함)
  - 손절 = 진입가 - ATR × 배수, 목표 = 진입가 + 손절폭 × 손익비
  - 한 봉에서 손절과 목표가 모두 닿으면 손절로 처리 (보수적)
  - 정해진 봉 수 안에 결판이 안 나면 그 봉 종가에 청산
  - 수수료(매수·매도 각각)와 슬리피지 반영
"""
import json
import os
import threading
import time
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta

import scanner
from scanner import _get, ema, sma

DEFAULTS = dict(
    tf=60,            # 신호 봉 단위(분): 15, 30, 60, 240 (180일 비교에서 60이 가장 나음)
    topN=60,          # 거래대금 상위 몇 개 코인
    minValue=1e9,     # 24시간 최소 거래대금(원)
    days=365,         # 백테스트 기간(일)
    vwapHour=0,       # VWAP 하루 시작 시각(한국 시간)
    vwapWarm=3,       # VWAP 시작 후 몇 시간은 신호 쉬기 (180일: 새벽 2시 신호가 -15,045원이라 3으로)
    minRange24=4.0,   # 최근 24시간 고가-저가 폭(%)이 이보다 작은 조용한 코인은 신호 제외 (0이면 끔)
    rvolLen=20,       # 거래량 평균 기간(봉)
    rvolMin=2.0,      # 거래량 폭발 기준(평균 대비 배수)
    impulseLook=12,   # VWAP지지: 몇 봉 안에 거래량 폭발 양봉이 있어야 하는지
    vwapTol=0.3,      # VWAP 터치 허용 오차(%)
    emaFast=9, emaSlow=20,
    rsiLen=14, rsiMax=75.0,
    atrLen=14, atrMult=1.0,
    rr=1.5,           # 손익비 목표 (백테스트 비교 결과 2.0보다 나음)
    maxBars=16,       # 최대 보유 봉 수 (16 = 4시간)
    minStopPct=0.5,   # 손절폭이 이보다 좁으면(%) 신호 무시: 수수료·슬리피지에 먹히는 매매 제외
    invest=500000,    # 매매 한 번에 넣는 금액(원)
    powerSize=0,      # 1/2: 1이면 힘 점수로 금액 나누기 (약 0.6 · 중 1 · 강 1.4배 · 실전 day_trade.power와 같은 계산)
    investBig=500000,   # 좋은 차트일 때 넣는 금액(원). 180일: 100만으로 올리면 낙폭 12만 → 25만 원, 수익 거의 같아서 50만 유지
    fibLook=0,        # 피보나치 눌림: 최근 몇 봉 안의 상승 파동으로 계산 (0이면 끔)
    fibMin=0.382,     # 고점에서 이 비율 이상 되돌린 자리부터
    fibMax=0.618,     # 이 비율까지만 (예: 0.382~0.618 구간에서만 매수)
    dipLook=0,        # 12/28: 신호 전 최근 몇 봉 상승 파동에서 한 번이라도 이만큼 눌렸어야 삼 (0이면 끔)
    dipMin=0.382,     # 가장 깊게 내려온 곳이 이 피보 이상 (예: 0.382 = 거의 안 눌리고 바로 뜬 신호는 안 삼)
    dipMax=9.0,       # 이 피보보다 더 깊게 빠졌으면 안 삼 (9 = 끔)
    fibTarget=0,      # 목표가를 최근 몇 봉 고점(피보 1.0)으로 (0이면 끔, 손절폭 1.5배 그대로)
    useSma5D=False,   # True: 5일 평균선(1시간봉 120개) 위에 있고 그 선이 오르는 중일 때만
    minVolRatio=0.0,  # 눌림 신호: 그 코인 24h 거래대금 ÷ 7일 평균이 이 배수 이상일 때만 (0이면 끔)
    altVolRatio=0.0,  # 비트코인 강도 조건을 못 넘어도, 그 코인 거래대금이 이 배수 이상이면 통과 (0이면 끔)
    useMomo=False,    # 급등 추종 신호: 거래대금 급증 + 상승 힘 (30% 급등 분석에서 찾은 조합)
    momoVol=2.0,      # 24시간 거래대금 ÷ 7일 평균 이 배수 이상
    momoRsi=60.0,     # RSI 이 이상
    momoTrend=1.0,    # EMA20이 EMA50보다 이 % 이상 위 (정배열)
    momoStop=5.0,     # 급등 추종 손절: 매수가 아래 이 %
    momoTrail=8.0,    # 급등 추종 익절: 최고가에서 이 % 내려오면 팔기 (추적 손절)
    momoMaxBars=72,   # 급등 추종 최대 보유 시간
    maxDGap=10.0,     # 코인 일봉이 EMA20보다 이 % 넘게 위면 제외 (과열, 0이면 끔). 1년: +505,071 → +575,977원, 낙폭 89,886 → 56,497원, 앞뒤 절반 모두 개선
    maxH4Gap=0.0,     # 코인이 4시간 평균선(1시간봉 EMA80)보다 이 % 넘게 위면 제외 (0이면 끔)
    minVolTrend=0.5,  # 최근 6시간 거래량 ÷ 하루 평균(6시간 기준)이 이보다 작으면 제외 (0이면 끔). 1년: 낙폭 90,693 → 60,325원, 앞뒤 절반 모두 개선
    maxRsBtc=5.0,     # 24시간 동안 비트코인보다 이 %p 넘게 더 오른 코인은 제외 (0이면 끔). 180일: 끔 +293,246 / 3%p +372,011 / 5%p +416,598원
    minBtcGap=1.0,    # 비트코인 1시간봉이 EMA20보다 이 %만큼 위일 때만 신호 (180일 300만 한도: 이긴 비율 54→67%, 뒤쪽 절반 -57,865 → +80,675원)
    bigBtcGap=1.5,    # 좋은 차트 기준: 비트코인 1시간봉 종가가 EMA20보다 이 %만큼 위 (0이면 끔)
    capital=3000000,  # 총 투자금(원). 들고 있는 돈 합이 이걸 넘으면 새 매매 안 함 (0이면 제한 없음)
    feePct=0.04,      # 수수료(%) 매수·매도 각각
    slipPct=0.05,     # 슬리피지(%) 매수·매도 각각
    recent=2,         # 실시간 스캔: 최근 몇 개 봉 안의 신호를 보여줄지
    triggerBars=2,    # 돌파 진입: 신호 후 몇 봉 안에 신호봉 고가를 넘어야 하는지
    maxPerBar=0,      # 같은 시각(같은 봉)에 새로 살 수 있는 최대 코인 수 (0이면 제한 없음)
    dayStops=0,       # 하루에 손절이 이만큼 나오면 그날은 더 안 삼 (0이면 끔)
    maxOpen=0,        # 동시에 들고 있을 수 있는 최대 코인 수 (0이면 제한 없음). 넣는 돈 = 금액 × 이 숫자
    limitEntry=True,  # True: 지정가 매수 (하니엉아 실제 방식). 1년: 63번 +452,031원, 낙폭 34,961원. 돌파가 나온 뒤 그 가격(신호봉 고가)으로 다시 내려와야 체결, 매수 슬리피지 없음
    limitWait=3,
    limitBuffer=0.5,  # 지정가를 신호봉 고가보다 이 % 위에 걸기. 1년: +0 → +452,031 / +0.3·0.5 → 약 +610,000 / +1.0 → +638,277원
    beAt=0.0,         # 이만큼(R) 오르면 손절선을 매수가로 올림 (0이면 끔)
    partPct=0.0,      # 목표가에서 몇 % 팔지 (0 또는 100이면 전량). 나머지는 손절선을 매수가로 올리고 rr2까지 들고 감
    rr2=3.0,          # 나머지 물량 목표(R)
    maxBars2=32,      # 나머지 물량 최대 보유 봉 수
    stopAtr=0.7,      # 봉 저점 손절에서 ATR×이만큼 더 아래에 손절 (180일 비교: 0→+163,423 / 0.5→+248,483 / 0.7→+287,737원)
    useBtc1h=True, useFan=True, useVwap=True, useBreak=True,  # VWAP지지: 비트코인 일봉 상승장에서는 플러스
    useBtcD=True,      # 비트코인 일봉 종가 > EMA20 일 때만 신호 (180일: 낙폭 -146,510원 → -39,423원)
    useCoinD=False,    # True: 그 코인 일봉 종가 > EMA20 일 때만 신호 (180일: 수익을 줄여서 기본 끔)
    breakEntry=True,   # True: 다음 봉 시가 대신 '신호봉 고가 돌파' 때 매수
    barStop=True,      # True: ATR 대신 신호봉 저점 아래에 손절
    skipEvening=False, # True: 18~24시 신호 제외 (예전 설정. 지금은 아래 매매 시간으로 정함)
    hourFrom=6,       # 매수 알림 시각(신호봉 마감) 시작 - 이 시각부터
    hourTo=19,        # 이 시각 전까지 (6~19 = 아침 6시 ~ 저녁 6시 59분 알림). 저녁 7~11시 알림은 10만 원당 평균 손실이라 뺌
    weekendOff=True,  # True: 토·일 매수 안 함
    skipFrom=0, skipTo=0, midBtc=0.0,   # 이 시각 사이 알림은 안 삼 (같으면 끔). 업비트 실험: 낮 12~16시
    flatHour=0,       # 이 시각이 되면 들고 있는 코인을 정리 (0이면 끔, 23이면 밤 11시에 정리)
)
if scanner.UPBIT:
    # 업비트 1년: 낮 12~16시는 비트코인 1시간 강도 2%↑일 때만 → 80번 60% +42만 → 67번 70% +53만, 손실 구간 -7.1만 → -4.8만
    DEFAULTS.update(skipFrom=12, skipTo=16, midBtc=2.0)
else:
    # 12/28 빗썸 1년: 저녁 7~11시도 삼 + 24시간 폭 4% → 2% → 63번 +59.2만 (낙폭 -4.2만) → 86번 승률 67% +77.0만 (낙폭 -3.0만), 4구간 모두 +
    DEFAULTS.update(hourTo=23, minRange24=2.0)


def params(body=None):
    return scanner.params(body, DEFAULTS)


# ───────── 데이터 ─────────
def _conv(x):
    t = x["candle_date_time_kst"]
    return dict(o=float(x["opening_price"]), h=float(x["high_price"]), l=float(x["low_price"]),
                c=float(x["trade_price"]), v=float(x["candle_acc_trade_volume"]),
                t=t, ts=datetime.fromisoformat(t[:19]))


# ───────── 캔들 저장소: 한 번 받은 과거 봉은 서버 디스크에 두고, 다음엔 새 봉만 받음 ─────────
_CDIR = os.environ.get("CANDLE_CACHE", "/tmp/candles")
_KEYS = ("candle_date_time_kst", "opening_price", "high_price", "low_price", "trade_price", "candle_acc_trade_volume")
_clocks, _clock_all = {}, threading.Lock()


def _cpath(market, unit):
    return os.path.join(_CDIR, f"{scanner.EXCHANGE}_{market}_{unit}.json")


def _cload(market, unit):
    try:
        with open(_cpath(market, unit), encoding="utf-8") as f:
            d = json.load(f)
        return {r[0]: dict(zip(_KEYS, r)) for r in d["rows"]}, bool(d.get("start"))
    except Exception:
        return {}, False


def _csave(market, unit, got, start):
    try:
        os.makedirs(_CDIR, exist_ok=True)
        rows = [[x[k] for k in _KEYS] for _, x in sorted(got.items())]
        tmp = _cpath(market, unit) + f".{threading.get_ident()}.tmp"
        data = json.dumps({"rows": rows, "start": start}, separators=(",", ":"))   # dumps(C 인코더)가 dump보다 훨씬 빠름
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(tmp, _cpath(market, unit))
    except Exception:
        pass


def _cached(market, unit, path, need):
    """need개 이상 봉을 돌려줌. 저장된 봉이 있으면 최신 쪽만 받아 이어 붙이고,
    모자랄 때만 과거 쪽을 더 받음. 마지막(진행 중) 봉은 항상 새로 받은 값으로 덮어씀."""
    with _clock_all:
        lk = _clocks.setdefault((market, unit), threading.Lock())
    with lk:
        got, start = _cload(market, unit)
        n0, start0 = len(got), start
        top = max(got) if got else None
        to, pages = None, 0
        # 1) 최신 → 저장된 마지막 봉까지
        while True:
            q = {"market": market, "count": 200}
            if to:
                q["to"] = to
            raw = _get(path, q)
            pages += 1
            if not raw:
                break
            for x in raw:
                got[x["candle_date_time_kst"]] = {k: x[k] for k in _KEYS}
            old = min(x["candle_date_time_kst"] for x in raw)
            if len(raw) < 200:
                start = True
                break
            if (top and old <= top) or len(got) >= need + 1 or pages > need // 200 + 3:
                break
            to = old[:19].replace("T", " ")
        # 2) 모자라면 과거 쪽으로 더
        while len(got) < need + 1 and not start and pages < need // 200 + 6:
            to = min(got)[:19].replace("T", " ")
            raw = _get(path, {"market": market, "count": 200, "to": to})
            pages += 1
            n0 = len(got)
            for x in raw or []:
                got.setdefault(x["candle_date_time_kst"], {k: x[k] for k in _KEYS})
            if not raw or len(raw) < 200 or len(got) == n0:
                start = True
        if len(got) - n0 >= 3 or start != start0:     # 새로 마감된 봉이 몇 개 쌓였을 때만 저장 (매번 쓰면 느림)
            _csave(market, unit, got, start)
        return [got[k] for k in sorted(got)]


def fetch(market, unit, bars):
    """분봉을 bars개까지 과거로 이어서 불러옴 (마감된 봉만, 오래된 것부터)"""
    rows = [_conv(x) for x in _cached(market, unit, f"/candles/minutes/{unit}", bars)]
    return continuous(rows[:-1], unit)[-bars:]  # 진행 중인 마지막 봉 제외


def continuous(rows, unit, max_gap_hours=72):
    """빈 봉 채우기. 거래가 없거나 거래소 점검으로 빠진 봉은 직전 종가로 채움.
    2시간이 넘는 긴 공백(점검 등) 뒤의 첫 봉에는 gap 표시를 남겨, 그 직후는 신호를 쉬게 함.
    3일이 넘는 공백은 데이터 이상으로 보고 그 뒤 구간만 사용."""
    step = timedelta(minutes=unit)
    long_gap = max(1, int(timedelta(hours=2) / step))
    cut = int(timedelta(hours=max_gap_hours) / step)
    out = []
    for x in rows:
        if out:
            miss = int((x["ts"] - out[-1]["ts"]) / step) - 1
            if miss > cut:
                out = []
            elif miss > 0:
                p = out[-1]["c"]
                for k in range(miss):
                    ts = out[-1]["ts"] + step
                    out.append(dict(o=p, h=p, l=p, c=p, v=0.0, t=ts.isoformat(), ts=ts, filled=True))
                if miss > long_gap:
                    x = dict(x, gap=True)
        out.append(x)
    return out


def gap_block(cs, n=40):
    """긴 공백 직후 n개 봉은 신호를 쉬게 하는 표시 (지표가 다시 자리 잡을 시간)"""
    block, left = [False] * len(cs), 0
    for i, x in enumerate(cs):
        if x.get("gap"):
            left = n
        if left > 0 or x.get("filled"):
            block[i] = True
            left -= 1
    return block


# ───────── 지표 ─────────
def vwap_series(cs, hour):
    out, pv, vv, day = [], 0.0, 0.0, None
    for x in cs:
        d = (x["ts"] - timedelta(hours=hour)).date()
        if d != day:
            day, pv, vv = d, 0.0, 0.0
        pv += (x["h"] + x["l"] + x["c"]) / 3 * x["v"]
        vv += x["v"]
        out.append(pv / vv if vv else x["c"])
    return out


def atr_series(cs, n):
    out, a, prev = [None] * len(cs), None, None
    trs = []
    for i, x in enumerate(cs):
        tr = x["h"] - x["l"] if prev is None else max(x["h"] - x["l"], abs(x["h"] - prev), abs(x["l"] - prev))
        trs.append(tr)
        prev = x["c"]
        if i == n - 1:
            a = sum(trs) / n
        elif i >= n:
            a = (a * (n - 1) + tr) / n
        out[i] = a
    return out


def rsi_series(cl, n):
    out = [None] * len(cl)
    g = l = 0.0
    for i in range(1, len(cl)):
        d = cl[i] - cl[i - 1]
        up, dn = max(d, 0.0), max(-d, 0.0)
        if i <= n:
            g += up
            l += dn
            if i == n:
                g, l = g / n, l / n
            else:
                continue
        else:
            g = (g * (n - 1) + up) / n
            l = (l * (n - 1) + dn) / n
        out[i] = 100.0 if l == 0 else 100 - 100 / (1 + g / l)
    return out


def btc_filter(btc, n):
    """1시간봉이 '마감된 시각' 기준으로, 그때 종가 > EMA 였는지 돌려주는 함수"""
    cl = [x["c"] for x in btc]
    e = ema(cl, n)
    ends = [x["ts"] + timedelta(hours=1) for x in btc]
    ups = [i >= n and cl[i] > e[i] for i in range(len(btc))]

    def ok(t):
        k = bisect_right(ends, t) - 1
        return k >= 0 and ups[k]
    return ok


def htf_lookup(cs, step, n=20):
    """상위 봉(cs, 봉 길이 step)이 '마감된 시각' 기준으로 그때의 추세 정보를 돌려주는 함수.
    반환: t -> (종가 > EMA20 여부, 종가가 EMA20보다 몇 % 위/아래인지) 또는 None"""
    cl = [x["c"] for x in cs]
    e = ema(cl, n)
    ends = [x["ts"] + step for x in cs]

    def at(t):
        k = bisect_right(ends, t) - 1
        if k < n:
            return None
        return cl[k] > e[k], (cl[k] - e[k]) / e[k] * 100
    return at


def fetch_days(market, count=200):
    """일봉을 count개까지 과거로 이어서 불러옴 (오래된 것부터). 진행 중인 오늘 봉은
    htf_lookup에서 '마감 시각' 기준으로 자연히 제외됨."""
    return [_conv(x) for x in _cached(market, "D", "/candles/days", count)][-count:]


def _up(look, t):
    v = look(t) if look else None
    return bool(v and v[0])


# ───────── 신호 ─────────
def fib_ret(cs, i, look):
    """최근 look봉 안 상승 파동(저점 → 고점) 대비 지금 종가가 고점에서 얼마나 되돌렸는지 (0=고점, 1=저점)"""
    a = max(0, i - look)
    hi_k = max(range(a, i + 1), key=lambda k: cs[k]["h"])
    if hi_k == a:
        return None
    lo = min(cs[k]["l"] for k in range(a, hi_k + 1))
    hi = cs[hi_k]["h"]
    if hi <= lo:
        return None
    return (hi - cs[i]["c"]) / (hi - lo)


def dip_ret(cs, i, look):
    """12/28: 최근 look봉 상승 파동(저점→고점) 뒤 지금까지 가장 깊게 내려왔던 곳 (0=고점, 1=저점)"""
    a = max(0, i - look)
    hk = max(range(a, i + 1), key=lambda k: cs[k]["h"])
    if hk == a:
        return None
    lo = min(cs[k]["l"] for k in range(a, hk + 1))
    hi = cs[hk]["h"]
    if hi <= lo:
        return None
    return (hi - min(cs[k]["l"] for k in range(hk, i + 1))) / (hi - lo)


def swing_high(cs, i, look):
    a = max(0, i - look)
    return max(cs[k]["h"] for k in range(a, i)) if i > a else None


def _mid_ok(p, btc_gap, da):
    """쉬는 시간(skipFrom~skipTo)이어도 비트코인 1시간 강도가 midBtc% 이상이면 삼 (0이면 그냥 쉼)"""
    if not p.get("midBtc") or btc_gap is None:
        return False
    g = btc_gap(da)
    return g is not None and g[1] >= p["midBtc"]


TIME_KEYS = {"hourFrom", "hourTo", "weekendOff", "skipFrom", "skipTo", "midBtc"}
_OPEN = dict(hourFrom=0, hourTo=24, weekendOff=False, skipFrom=0, skipTo=0, midBtc=0.0)


def _time_ok(p, da, btc_gap):
    """signals 안의 매수 시간 조건과 똑같은 판정 (시간만 다른 실험은 신호를 한 번만 계산하고 이걸로 거름)"""
    return not ((p["weekendOff"] and da.isoweekday() >= 6) or not (p["hourFrom"] <= da.hour < p["hourTo"])
                or (p.get("skipFrom", 0) < p.get("skipTo", 0) and p["skipFrom"] <= da.hour < p["skipTo"]
                    and not _mid_ok(p, btc_gap, da)))


def _time_filter(raw, cs, p, btc_gap):
    step = timedelta(minutes=p["tf"])
    return [k if k and _time_ok(p, cs[i]["ts"] + step, btc_gap) else None for i, k in enumerate(raw)]


def signals(cs, p, btc_ok, coin_d=None, btc_d=None, btc_gap=None, btc_chg=None, cache=None):
    n = len(cs)
    cl = [x["c"] for x in cs]
    op = [x["o"] for x in cs]
    lo = [x["l"] for x in cs]
    vo = [x["v"] for x in cs]
    key = tuple(p[k] for k in ("vwapHour", "emaFast", "emaSlow", "atrLen", "rsiLen", "rvolLen", "rvolMin", "tf"))
    if cache is not None and key in cache:
        vw, ef, es, e80, s5, at, rs, va, fs, fev = cache[key]
    else:
        vw = vwap_series(cs, p["vwapHour"])
        ef, es = ema(cl, p["emaFast"]), ema(cl, p["emaSlow"])
        e80 = ema(cl, 80 * 60 // p["tf"]) if p["tf"] <= 60 else ema(cl, 20)
        s5 = sma(cl, max(1, 120 * 60 // p["tf"]))
        at = atr_series(cs, p["atrLen"])
        rs = rsi_series(cl, p["rsiLen"])
        va = sma(vo, p["rvolLen"])
        fp = scanner.params({"volMult": p["rvolMin"], "volLen": p["rvolLen"], "maxAge": 400})
        fs = scanner.fan_series(cs, fp)
        fev = {}
        for i, k in fs["events"]:
            fev.setdefault(i, set()).add(k)
        if cache is not None:
            cache[key] = (vw, ef, es, e80, s5, at, rs, va, fs, fev)

    sig = [None] * n
    e50 = ema(cl, 50)
    pv = [0.0]
    for x in vo:
        pv.append(pv[-1] + x)
    momo_prev = False
    blk = gap_block(cs)
    last_imp = -10 ** 9
    warm = max(p["emaSlow"], p["atrLen"], p["rsiLen"], p["rvolLen"]) + 1
    for i in range(1, n):
        if va[i] and vo[i] >= va[i] * p["rvolMin"] and cl[i] > op[i] and not blk[i]:
            last_imp = i
        if i < warm or blk[i] or at[i] is None or rs[i] is None or va[i] is None:
            continue
        if p["useMomo"] and i >= 168:
            mv = (pv[i + 1] - pv[i - 23]) / ((pv[i + 1] - pv[i - 167]) / 7) if pv[i + 1] > pv[i - 167] else 0
            cond = mv >= p["momoVol"] and rs[i] >= p["momoRsi"] and e50[i] and (es[i] / e50[i] - 1) * 100 >= p["momoTrend"]
            fresh = cond and not momo_prev
            momo_prev = cond
            if fresh:
                da = cs[i]["ts"] + timedelta(minutes=p["tf"])
                if not ((p["weekendOff"] and da.isoweekday() >= 6) or not (p["hourFrom"] <= da.hour < p["hourTo"])):
                    sig[i] = "급등추종"
                    continue
        if (cs[i]["ts"].hour - p["vwapHour"]) % 24 < p["vwapWarm"]:
            continue
        if not (cl[i] > vw[i] and ef[i] > es[i] and rs[i] <= p["rsiMax"]):
            continue
        done_at = cs[i]["ts"] + timedelta(minutes=p["tf"])
        if p["useBtc1h"] and not btc_ok(done_at):
            continue
        if p["useBtcD"] and not _up(btc_d, done_at):
            continue
        if p["maxRsBtc"] > 0 and btc_chg is not None:
            k0 = max(0, i - 1440 // p["tf"])
            bc = btc_chg(done_at)
            if bc is not None and (cl[i] - cl[k0]) / cl[k0] * 100 - bc > p["maxRsBtc"]:
                continue                       # 비트코인보다 이미 너무 많이 오른 코인(늦은 추격) 제외
        vr = None
        if (p["minVolRatio"] > 0 or p["altVolRatio"] > 0) and i >= 168 and pv[i + 1] > pv[i - 167]:
            vr = (pv[i + 1] - pv[i - 23]) / ((pv[i + 1] - pv[i - 167]) / 7)
        if p["minVolRatio"] > 0 and (vr is None or vr < p["minVolRatio"]):
            continue
        if p["minBtcGap"] > 0 and btc_gap is not None:
            g = btc_gap(done_at)
            if g is None or g[1] < p["minBtcGap"]:
                if not (p["altVolRatio"] > 0 and vr is not None and vr >= p["altVolRatio"]):
                    continue
        if p["useCoinD"] and not _up(coin_d, done_at):
            continue
        ks = fev.get(i, set())
        kind = None
        if p["useBreak"] and "돌파" in ks:
            kind = "돌파"
        elif p["useFan"] and "눌림" in ks:
            kind = "빗각눌림"
        elif (p["useVwap"] and 0 < i - last_imp <= p["impulseLook"]
              and lo[i] <= vw[i] * (1 + p["vwapTol"] / 100) and cl[i] > vw[i] and cl[i] > op[i]
              and va[i - 1] and vo[i - 1] < va[i - 1]):
            kind = "VWAP지지"
        if kind and not p["barStop"] and at[i] * p["atrMult"] / cl[i] * 100 < p["minStopPct"]:
            kind = None
        if kind and p["skipEvening"] and cs[i]["ts"].hour >= 18:
            kind = None
        if kind:
            da = cs[i]["ts"] + timedelta(minutes=p["tf"])     # 신호봉 마감 = 매수 알림 시각
            if (p["weekendOff"] and da.isoweekday() >= 6) or not (p["hourFrom"] <= da.hour < p["hourTo"]) \
                    or (p.get("skipFrom", 0) < p.get("skipTo", 0) and p["skipFrom"] <= da.hour < p["skipTo"]
                        and not _mid_ok(p, btc_gap, da)):
                kind = None
        if kind and p["maxDGap"] > 0 and coin_d is not None:
            g = coin_d(done_at)
            if g is not None and g[1] > p["maxDGap"]:
                kind = None
        if kind and p["maxH4Gap"] > 0 and e80[i] and (cl[i] - e80[i]) / e80[i] * 100 > p["maxH4Gap"]:
            kind = None
        if kind and p["minVolTrend"] > 0:
            v6 = sum(vo[max(0, i - 5):i + 1])
            v24 = sum(vo[max(0, i - 23):i + 1])
            if v24 and v6 / (v24 / 4) < p["minVolTrend"]:
                kind = None
        if kind and p["fibLook"] > 0:
            r = fib_ret(cs, i, p["fibLook"])
            if r is None or not (p["fibMin"] <= r <= p["fibMax"]):
                kind = None
        if kind and p.get("dipLook", 0) > 0:
            d = dip_ret(cs, i, p["dipLook"])
            if d is None or not (p["dipMin"] <= d <= p["dipMax"]):
                kind = None
        if kind and p["useSma5D"]:
            k5 = 120 * 60 // p["tf"]
            if i < k5 + 24 or not (cl[i] > s5[i] and s5[i] > s5[i - 24 * 60 // p["tf"]]):
                kind = None
        if kind and p["minRange24"] > 0:
            look = cs[max(0, i - 1440 // p["tf"]):i + 1]
            rng = (max(x["h"] for x in look) - min(x["l"] for x in look)) / cl[i] * 100
            if rng < p["minRange24"]:
                kind = None
        sig[i] = kind
    return sig, dict(vwap=vw, atr=at, rsi=rs, va=va, fan=fs["fan"], brks=fs["brks"], ef=ef, es=es)


# ───────── 백테스트 ─────────
def entry_fill(cs, i, p):
    """(진입 봉 번호, 진입가). 기본: 다음 봉 시가.
    돌파 진입: 다음 triggerBars개 봉 안에 신호봉 고가를 넘을 때 그 가격(갭이면 시가)에 매수."""
    if not p["breakEntry"]:
        return (i + 1, cs[i + 1]["o"]) if i + 1 < len(cs) else (None, None)
    trig = cs[i]["h"]
    for e in range(i + 1, min(i + 1 + p["triggerBars"], len(cs))):
        if cs[e]["h"] > trig:
            if not p.get("limitEntry"):
                return e, max(trig, cs[e]["o"])
            # 지정가: 신호봉 고가(+여유)에 매수 주문.
            # 여유가 있으면 돌파 순간 그 가격 이하로 바로 체결(시가가 이미 위로 뛰었으면 못 삼).
            # 여유가 0이면 돌파를 본 뒤 다음 봉부터 그 아래로 내려와야(관통) 체결.
            lim = trig * (1 + p.get("limitBuffer", 0) / 100)
            if p.get("limitBuffer", 0) > 0 and cs[e]["o"] <= lim:
                return e, max(trig, cs[e]["o"])
            for k in range(e + 1, min(e + 1 + p.get("limitWait", 3), len(cs))):
                if cs[k]["l"] < lim:
                    return k, min(lim, cs[k]["o"])
            return None, None
    return None, None


def stop_price(cs, i, at, p, entry):
    """기본: 진입가 - ATR×배수. 봉 저점 손절: 신호봉 저점 바로 아래(0.05%)."""
    if p["barStop"]:
        return cs[i]["l"] * (1 - 0.0005) - at[i] * p["stopAtr"]
    return entry - at[i] * p["atrMult"]


def simulate(cs, sig, at, p, market, name):
    fib_t = p.get("fibTarget", 0)
    fee, slip = p["feePct"] / 100, p["slipPct"] / 100
    trades, n, i = [], len(cs), 1
    while i < n - 1:
        if not sig[i] or not at[i]:
            i += 1
            continue
        e, entry = entry_fill(cs, i, p)
        if e is None:                # 돌파 진입: 정해진 봉 안에 신호봉 고가를 못 넘으면 매매 안 함
            i += 1
            continue
        if not p.get("limitEntry"):
            entry *= (1 + slip)
        momo = sig[i] == "급등추종"
        stop = entry * (1 - p["momoStop"] / 100) if momo else stop_price(cs, i, at, p, entry)
        risk = entry - stop
        if risk <= 0 or risk / entry * 100 < p["minStopPct"]:
            i += 1
            continue
        target = entry + risk * p["rr"]
        if fib_t:
            sh = swing_high(cs, i, fib_t)
            if sh and sh > entry + risk * 0.8:      # 최근 고점까지 손절폭 0.8배 이상 남았을 때만 고점을 목표로
                target = sh
        target2 = entry + risk * p["rr2"]
        part = p["partPct"] / 100 if 0 < p["partPct"] < 100 else 1.0
        raw0 = entry if p.get("limitEntry") else entry / (1 + slip)
        if momo:
            legs, rem, peak, j = [], 1.0, entry, e
            limit = e + p["momoMaxBars"]
            while j < n and j < limit:
                b = cs[j]
                lvl = max(stop, peak * (1 - p["momoTrail"] / 100))
                if b["l"] <= lvl:
                    kind = "손절" if lvl <= stop * 1.0001 else ("추적익절" if lvl > entry else "추적손절")
                    legs.append((1.0, min(lvl, b["o"]), kind))
                    rem = 0
                    break
                peak = max(peak, b["h"])
                j += 1
            target = peak
        else:
            cur, legs, rem, hit1 = stop, [], 1.0, False
            limit = e + p["maxBars"]
            j = e
            while j < n and j < limit and rem > 1e-9:
                b = cs[j]
                if p["flatHour"] and j > e and cs[j]["ts"].hour == p["flatHour"]:
                    legs.append((rem, b["o"], "밤정리"))
                    rem = 0
                    break
                if b["l"] <= cur:
                    legs.append((rem, min(cur, b["o"]), "손절" if cur < entry * 0.9999 else "본전"))
                    rem = 0
                    break
                if not hit1 and b["h"] >= target:
                    hit1 = True
                    legs.append((part, max(target, b["o"]), "익절"))
                    rem -= part
                    if rem <= 1e-9:
                        break
                    if rem > 1e-9:
                        cur = max(cur, entry)
                        limit = e + max(p["maxBars"], p["maxBars2"])
                        if b["h"] >= target2:
                            legs.append((rem, max(target2, b["o"]), "익절2"))
                            rem = 0
                            break
                elif hit1 and b["h"] >= target2:
                    legs.append((rem, max(target2, b["o"]), "익절2"))
                    rem = 0
                    break
                if p["beAt"] > 0 and b["h"] >= raw0 + risk * p["beAt"]:
                    cur = max(cur, entry)              # 다음 봉부터 본전 손절
                j += 1
        if rem > 1e-9:
            if j >= n:
                break               # 데이터 끝: 결과 미확정 매매는 제외
            j -= 1
            legs.append((rem, cs[j]["c"], "시간청산"))
        kinds = [k for _, _, k in legs]
        why = kinds[0] if len(kinds) == 1 else "익절+" + kinds[-1].replace("익절2", "2차익절")
        px = sum(f * x for f, x, _ in legs)
        if p.get("limitEntry"):          # 지정가 매도(목표가)는 슬리피지 없음, 손절·시간정리는 시장가
            out = sum(f * x * (1 if k.startswith("익절") else 1 - slip) for f, x, k in legs)
        else:
            out = px * (1 - slip)
        hold = cs[e:j + 1]
        aft = cs[j + 1:j + 1 + 24]                  # 청산 후 24봉
        mfe = (max(b["h"] for b in hold) - raw0) / risk
        mae = (min(b["l"] for b in hold) - raw0) / risk
        aft_hi = (max(b["h"] for b in aft) - raw0) / risk if aft else None
        aft_lo = (min(b["l"] for b in aft) - raw0) / risk if aft else None
        net = (out * (1 - fee) - entry * (1 + fee)) / (entry * (1 + fee))
        raw_entry = raw0
        gross_r = (px - raw_entry) / risk if risk else 0.0       # 수수료·슬리피지 빼기 전
        trades.append(dict(market=market, name=name, setup=sig[i], signalTime=cs[i]["t"],
                           entryTime=cs[e]["t"], exitTime=cs[j]["t"], entry=entry, stop=stop,
                           target=target, exit=out, why=why, bars=j - e + 1,
                           pct=net * 100, r=net * entry / risk if risk else 0.0, grossR=gross_r,
                           won=p["invest"] * net, grossWon=p["invest"] * (px - raw_entry) / raw_entry, si=i,
                           mfe=mfe, mae=mae, aftHi=aft_hi, aftLo=aft_lo))
        i = j + 1
    return trades


def context(t, cs, ind, d_at, h4_at, btc_d, btc_h1, tf=15):
    """매매 순간의 시장 상태를 기록 (원인 분석용, 매매 판단에는 아직 안 씀)"""
    i = t.pop("si")
    t["_i"] = i
    when = cs[i]["ts"] + timedelta(minutes=tf)      # 신호봉이 마감된 시각
    c = cs[i]["c"]

    def put(key, v):
        t[key + "Up"] = None if v is None else v[0]
        t[key + "Gap"] = None if v is None else v[1]
    put("btcD", btc_d(when))
    put("btcH1", btc_h1(when))
    put("coinD", d_at(when))
    put("coinH4", h4_at(when))
    va = ind["va"][i]
    t["rvol"] = cs[i]["v"] / va if va else None
    t["rsi"] = ind["rsi"][i]
    t["vwapGap"] = (c - ind["vwap"][i]) / ind["vwap"][i] * 100 if ind["vwap"][i] else None
    t["emaGap"] = (ind["ef"][i] - ind["es"][i]) / ind["es"][i] * 100 if ind["es"][i] else None
    t["atrPct"] = ind["atr"][i] / c * 100 if ind["atr"][i] else None
    t["stopPct"] = (t["entry"] - t["stop"]) / t["entry"] * 100
    t["fanBreaks"] = ind["brks"][i]
    t["fanGap"] = (c - ind["fan"][i]) / ind["fan"][i] * 100 if ind["fan"][i] else None
    look = cs[max(0, i - 1440 // tf):i + 1]         # 최근 24시간
    t["chg24h"] = (c - look[0]["c"]) / look[0]["c"] * 100
    t["range24h"] = (max(x["h"] for x in look) - min(x["l"] for x in look)) / c * 100
    t["hour"] = cs[i]["ts"].hour
    return t


def summarize(trades):
    n = len(trades)
    if not n:
        return dict(trades=0)
    rs = [t["r"] for t in trades]
    ws = [t.get("won", 0.0) for t in trades]
    wins = [r for r in rs if r > 0]
    loss = [r for r in rs if r <= 0]
    eq = peak = dd = 0.0
    eqw = peakw = ddw = 0.0
    for t in sorted(trades, key=lambda t: t["exitTime"]):
        eq += t["r"]
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
        eqw += t.get("won", 0.0)
        peakw = max(peakw, eqw)
        ddw = max(ddw, peakw - eqw)
    gw = sum(t.get("grossWon", t.get("won", 0.0)) for t in trades)
    win_won = sum(w for w in ws if w > 0)
    loss_won = -sum(w for w in ws if w <= 0)
    return dict(
        trades=n,
        winRate=len(wins) / n * 100,
        avgR=sum(rs) / n,
        totalR=sum(rs),
        grossR=sum(t.get("grossR", t["r"]) for t in trades),
        costR=sum(t.get("grossR", t["r"]) for t in trades) - sum(rs),
        avgStop=sum((t["entry"] - t["stop"]) / t["entry"] * 100 for t in trades) / n,
        avgPct=sum(t["pct"] for t in trades) / n,
        pf=(sum(wins) / -sum(loss)) if loss and sum(loss) < 0 else None,
        pfWon=(win_won / loss_won) if loss_won > 0 else None,
        maxDD=dd,
        totalWon=sum(ws),
        avgWon=sum(ws) / n,
        grossWon=gw,
        costWon=gw - sum(ws),
        maxDDWon=ddw,
        avgWinWon=win_won / max(1, sum(1 for w in ws if w > 0)),
        avgLossWon=-loss_won / max(1, sum(1 for w in ws if w <= 0)),
        avgBars=sum(t["bars"] for t in trades) / n,
        exits={k: sum(1 for t in trades if t["why"] == k) for k in ("익절", "손절", "시간청산")},
        exitsAll={k: sum(1 for t in trades if t["why"] == k) for k in sorted({t["why"] for t in trades})},
    )


STABLE = {"USDT", "USDC", "DAI", "USDE", "USDS", "USD1", "FDUSD", "TUSD", "PYUSD", "USDP"}


def _pool(p, progress):
    progress(0, 0, "코인 목록 불러오는 중")
    mk = scanner.krw_markets()
    names = dict(mk)
    tk = scanner.tickers([m for m, _ in mk])
    val = {m: float(tk.get(m, {}).get("acc_trade_price_24h") or 0) for m, _ in mk}
    pool = sorted((m for m in val if val[m] >= p["minValue"] and m[4:] not in STABLE),
                  key=lambda m: -val[m])[:p["topN"]]
    return pool, names, val


WD = "월화수목금토일"


def extra(t, cs, tf, btc_chg):
    """새 지표 기록 (분석용): 비트코인 대비 상대강도, 볼린저 폭, 20봉 고점까지 거리, 거래량 추세"""
    i = t.pop("_i")
    c = cs[i]["c"]
    when = cs[i]["ts"] + timedelta(minutes=tf)
    bc = btc_chg(when)
    t["rsBtc"] = t["chg24h"] - bc if bc is not None else None
    w = [x["c"] for x in cs[max(0, i - 19):i + 1]]
    if len(w) == 20:
        m = sum(w) / 20
        sd = (sum((x - m) ** 2 for x in w) / 20) ** 0.5
        t["bbWidth"] = 4 * sd / m * 100
    hi = max(x["h"] for x in cs[max(0, i - 20):i])
    t["toHigh20"] = (c - hi) / hi * 100
    v6 = sum(x["v"] for x in cs[max(0, i - 5):i + 1])
    v24 = sum(x["v"] for x in cs[max(0, i - 23):i + 1])
    t["volTrend"] = v6 / (v24 / 4) if v24 else None
    t["weekday"] = WD[when.weekday()]
    t["alertHour"] = when.hour


def time_tables(ts, btc1h, p, tf):
    """시간대·요일별: 이 전략 성적(10만 원당) + 비트코인 1시간봉 평균 등락"""
    def key_time(t):
        return datetime.fromisoformat(t["signalTime"]) + timedelta(minutes=tf)
    hrs = {h: dict(n=0, won=0.0, amt=0.0, bn=0, br=0.0, bu=0) for h in range(24)}
    dys = {d: dict(n=0, won=0.0, amt=0.0, bn=0, br=0.0, bu=0) for d in range(7)}
    for t in ts:
        a = key_time(t)
        for tab, k in ((hrs, a.hour), (dys, a.weekday())):
            tab[k]["n"] += 1
            tab[k]["won"] += t["won"]
            tab[k]["amt"] += t.get("amount", p["invest"])
    cut = btc1h[-1]["ts"] - timedelta(days=p["days"]) if btc1h else None
    for x in btc1h:
        if cut and x["ts"] < cut:
            continue
        r = (x["c"] - x["o"]) / x["o"] * 100
        for tab, k in ((hrs, x["ts"].hour), (dys, x["ts"].weekday())):
            tab[k]["bn"] += 1
            tab[k]["br"] += r
            tab[k]["bu"] += 1 if r > 0 else 0

    def row(label, v):
        return dict(label=label, trades=v["n"], won=v["won"],
                    per100k=v["won"] / v["amt"] * 100000 if v["amt"] else None,
                    btcAvg=v["br"] / v["bn"] if v["bn"] else None,
                    btcUp=v["bu"] / v["bn"] * 100 if v["bn"] else None)
    return ([row(f"{h}시", hrs[h]) for h in range(24)], [row(WD[d], dys[d]) for d in range(7)])


# 청산 방식 비교: 같은 신호로 청산만 바꿔서 한 번에 계산
EXIT_VARIANTS = [
    ("비트 강도 1% 또는 코인 거래대금 2배↑", dict(altVolRatio=2.0)),
    ("비트 강도 1% 또는 코인 거래대금 1.5배↑", dict(altVolRatio=1.5)),
    ("비트 강도 대신 코인 거래대금 2배↑", dict(minBtcGap=0.0, minVolRatio=2.0)),
    ("비트 강도 대신 코인 거래대금 1.5배↑", dict(minBtcGap=0.0, minVolRatio=1.5)),
    ("지금 설정 + 코인 거래대금 1.3배↑ (더 엄격)", dict(minVolRatio=1.3)),
    ("참고: 비트 강도 끔", dict(minBtcGap=0.0)),
]
# 업비트 전용 실험 (업비트 1년 매매기록: 비트 1시간 강도 1.3% 미만·낮 12~16시 알림이 앞·뒤 모두 손해,
#  익절 뒤에도 더 오른 매매가 많음)
UPBIT_DAY_VARIANTS = [
    ("참고: 빗썸 규칙 그대로 (12~16시도 삼)", dict(skipFrom=0, skipTo=0, midBtc=0.0)),
    ("12~16시는 아예 안 삼", dict(midBtc=0.0)),
    ("12~16시는 비트 강도 2.5%↑일 때만", dict(midBtc=2.5)),
    ("+ 비트 강도 1.3%↑ (하루 종일)", dict(minBtcGap=1.3)),
    ("+ 저녁 7~11시도 삼", dict(hourTo=23)),
    ("+ 주말도 삼", dict(weekendOff=False)),
]
if scanner.UPBIT:
    EXIT_VARIANTS = UPBIT_DAY_VARIANTS
SIGNAL_KEYS = ("minVolRatio", "altVolRatio", "useMomo", "momoVol", "momoRsi", "momoTrend", "useBreak", "useFan", "useVwap", "fibLook", "fibMin", "fibMax", "dipLook", "dipMin", "dipMax", "useSma5D", "minBtcGap", "maxRsBtc", "maxDGap", "maxH4Gap", "minVolTrend", "hourFrom", "hourTo", "weekendOff", "skipEvening", "skipFrom", "skipTo", "midBtc")


def size_trade(t, gap, p):
    """좋은 차트(비트코인 1시간 강세)면 큰 금액, 아니면 기본 금액. 손익(원)을 금액에 맞게 다시 계산"""
    big = p["bigBtcGap"] > 0 and gap is not None and gap >= p["bigBtcGap"] and p["investBig"] > p["invest"]
    amt = p["investBig"] if big else p["invest"]
    t["btcGap"] = gap
    t["big"] = big
    return resize(t, amt, p)


def resize(t, amt, p):
    if "won1" not in t:
        t["won1"] = t["won"] / p["invest"]
        t["gross1"] = t["grossWon"] / p["invest"]
    t["amount"] = amt
    t["won"] = t["won1"] * amt
    t["grossWon"] = t["gross1"] * amt
    return t


def cap_cash(trades, capital, p, rank=None):
    """총 투자금 한도 + 같은 시각 매수 개수 제한 + 하루 손절 횟수 제한.
    진입 순서대로, 조건을 다 통과할 때만 매매 (같은 시각이면 거래대금 큰 코인 먼저)"""
    rank = rank or {}
    out, opened = [], []          # (청산 시각, 금액)
    per_bar, stops = {}, []       # 같은 시각 매수 수, (청산 시각) 손절 기록
    for t in sorted(trades, key=lambda t: (t["entryTime"], -rank.get(t["market"], 0))):
        et = t["entryTime"]
        if p.get("maxPerBar") and per_bar.get(et, 0) >= p["maxPerBar"]:
            continue
        if p.get("dayStops") and sum(1 for x in stops if x < et and x[:10] == et[:10]) >= p["dayStops"]:
            continue
        opened = [x for x in opened if x[0] > et]
        if capital:
            free = capital - sum(a for _, a in opened)
            want = t.get("amount", p["invest"])
            if want > free and free >= p["invest"]:
                t = resize(dict(t), p["invest"], p)
                want = p["invest"]
            if want > free:
                continue
        else:
            want = t.get("amount", p["invest"])
        out.append(t)
        opened.append((t["exitTime"], want))
        per_bar[et] = per_bar.get(et, 0) + 1
        if t["why"] in ("손절",):
            stops.append(t["exitTime"])
    return out


def cap_open(trades, k, rank=None):
    """동시 보유 k개 제한: 진입 시각 순서로, 빈자리가 있을 때만 매매 (같은 시각이면 거래대금 큰 코인 먼저)"""
    if not k:
        return list(trades)
    rank = rank or {}
    out, opened = [], []
    for t in sorted(trades, key=lambda t: (t["entryTime"], -rank.get(t["market"], 0))):
        opened = [x for x in opened if x[0] > t["entryTime"]]
        w = t.get("slots", 1)          # 금액 2배 매매는 자리 2개 차지
        if sum(x[1] for x in opened) + w <= k:
            out.append(t)
            opened.append((t["exitTime"], w))
    return out


def backtest(body=None, progress=lambda d, t, m: None):
    p = params(body)
    t0 = time.time()
    # 12/21: 지금 거래대금 상위로 고르면 살아남은 코인만 들어감 → 그날그날 상위권에 든 적 있는 코인 전부 + 신호 때(전날) 상위 topN위 안만
    import pump as _pm
    pool, names, val, pool_note = _pm.hist_pool(dict(days=p["days"], topN=p["topN"], minValue=p["minValue"]), progress)
    tf = p["tf"] if p["tf"] in (15, 30, 60, 240) else 15
    p["tf"] = tf
    bars = p["days"] * 1440 // tf
    warm = 120
    progress(0, len(pool), "비트코인 1시간봉 불러오는 중")
    btc1h = fetch("KRW-BTC", 60, p["days"] * 24 + 60)
    btc_ok = btc_filter(btc1h, 20) if p["useBtc1h"] else (lambda t: True)
    btc_h1 = htf_lookup(btc1h, timedelta(hours=1))
    try:
        btc_d = htf_lookup(fetch_days("KRW-BTC", p["days"] + 60), timedelta(days=1))
    except Exception:
        btc_d = lambda t: None

    def one(m):
        cs = fetch(m, tf, bars + warm)
        if cs:
            starts.append(cs[min(warm, len(cs) - 1)]["t"])
        if len(cs) < warm + 50:
            return []
        try:
            d_at = htf_lookup(fetch_days(m, p["days"] + 60), timedelta(days=1))
        except Exception:
            d_at = lambda t: None
        cache = {}
        fast = not p["useMomo"]     # 급등추종이 꺼져 있으면 시간 조건은 신호 계산 뒤에 걸러도 결과가 같음
        if fast:
            raw, ind = signals(cs, {**p, **_OPEN}, btc_ok, d_at, btc_d, btc_h1, btc_chg, cache)
            for k in range(min(warm, len(raw))):
                raw[k] = None
            sig = _time_filter(raw, cs, p, btc_h1)
        else:
            sig, ind = signals(cs, p, btc_ok, d_at, btc_d, btc_h1, btc_chg, cache)
        for k in range(min(warm, len(sig))):
            sig[k] = None           # 지표가 자리 잡기 전 구간은 매매 안 함
        def gap_at(i):
            v = btc_h1(cs[i]["ts"] + timedelta(minutes=tf))
            return v[1] if v else None
        tr = [t for t in simulate(cs, sig, ind["atr"], p, m, names.get(m, m)) if _pm.day_rank_ok(t["signalTime"], m, p["topN"])]
        for t in tr:
            size_trade(t, gap_at(t["si"]), p)
        for vn, ov in EXIT_VARIANTS:
            pv = {**p, **ov}
            vs = sig
            if fast and set(ov) & set(SIGNAL_KEYS) and set(ov) & set(SIGNAL_KEYS) <= TIME_KEYS and not pv["useMomo"]:
                vs = _time_filter(raw, cs, pv, btc_h1)          # 시간만 다른 실험: 신호 다시 계산 안 함
            elif any(k in ov for k in SIGNAL_KEYS):
                vs, _ = signals(cs, pv, btc_ok, d_at, btc_d, btc_h1, btc_chg, cache)
                for k in range(min(warm, len(vs))):
                    vs[k] = None
            vt = [t for t in simulate(cs, vs, ind["atr"], pv, m, "") if _pm.day_rank_ok(t["signalTime"], m, p["topN"])]
            for t in vt:
                size_trade(t, gap_at(t.pop("si")), p)
            var.setdefault(vn, []).extend(vt)
        flags = {}
        for k in range(warm, len(cs)):
            if ind["es"][k]:
                flags[cs[k]["t"]] = cs[k]["c"] > ind["es"][k]
        breadth_parts.append(flags)
        if tr:
            try:
                h4_at = htf_lookup(fetch(m, 240, p["days"] * 6 + 60), timedelta(hours=4))
            except Exception:
                h4_at = lambda t: None
            for t in tr:
                context(t, cs, ind, d_at, h4_at, btc_d, btc_h1, tf)
                extra(t, cs, tf, btc_chg)
        return tr

    trades, errors, done, starts, var = [], 0, 0, [], {}
    breadth_parts = []
    b_ends = [x["ts"] + timedelta(hours=1) for x in btc1h]

    def btc_chg(t, hours=24):
        k = bisect_right(b_ends, t) - 1
        if k < hours:
            return None
        return (btc1h[k]["c"] - btc1h[k - hours]["c"]) / btc1h[k - hours]["c"] * 100
    progress(0, len(pool), "과거 데이터로 매매 재현 중")
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(one, m): m for m in pool}
        for fu in as_completed(futs):
            done += 1
            try:
                trades += fu.result()
            except Exception:
                errors += 1
            progress(done, len(pool), "과거 데이터로 매매 재현 중")

    up, tot = {}, {}
    for f in breadth_parts:
        for k, v in f.items():
            tot[k] = tot.get(k, 0) + 1
            up[k] = up.get(k, 0) + (1 if v else 0)
    for t in trades:
        k = t["signalTime"]
        t["breadth"] = up[k] / tot[k] * 100 if tot.get(k, 0) >= 10 else None
    if p.get("powerSize"):
        import day_trade as _dtr
        for t in trades:
            sc_, lv_, _ = _dtr.power(dict(power=t))
            t["power"], t["powerLv"] = sc_, lv_
            resize(t, t.get("amount", p["invest"]) * _dtr.SIZE[lv_], p)
    hour_tab = time_tables(var["분석용: 시간·요일·비트강도 제한 없음"], btc1h, p, tf) \
        if "분석용: 시간·요일·비트강도 제한 없음" in var else ([], [])
    raw = list(trades)
    if p["maxOpen"]:
        trades = cap_open(trades, p["maxOpen"], val)
        var = {k: cap_open(v, p["maxOpen"], val) for k, v in var.items()}
    rank = {m: k for k, m in enumerate(pool)}
    vp = dict(EXIT_VARIANTS)
    for k, ov in vp.items():
        if ov.get("poolCap") and k in var:
            var[k] = [t for t in var[k] if rank.get(t["market"], 0) < ov["poolCap"]]
        if ov.get("minValCap") and k in var:
            var[k] = [t for t in var[k] if val.get(t["market"], 0) >= ov["minValCap"]]
    trades = cap_cash(trades, p["capital"], p, val)
    var = {k: cap_cash(v, p["capital"], {**p, **vp.get(k, {})}, val) for k, v in var.items()}
    by_setup = {k: summarize([t for t in trades if t["setup"] == k]) for k in ("돌파", "빗각눌림", "VWAP지지")}
    coins = {}
    for t in trades:
        coins.setdefault(t["market"], []).append(t)
    by_coin = sorted(({"market": m, "name": v[0]["name"], **summarize(v)} for m, v in coins.items()),
                     key=lambda c: -c.get("totalWon", 0))
    trades.sort(key=lambda t: t["entryTime"], reverse=True)
    mid = sorted(t["entryTime"] for t in trades)[len(trades) // 2] if trades else ""

    q_end = datetime.utcnow() + timedelta(hours=9)
    q_start = q_end - timedelta(days=p["days"])
    q_edges = [(q_start + timedelta(days=p["days"] * k / 4)).strftime("%Y-%m-%dT%H:%M:%S") for k in range(5)]
    q_edges[0], q_edges[-1] = "0", "9999"

    def vrow(vn, ts):
        sm = summarize(ts)
        ws = sorted(t["won"] for t in ts)
        return dict(name=vn, trades=sm.get("trades", 0), winRate=sm.get("winRate", 0),
                    totalWon=sm.get("totalWon", 0), maxDDWon=sm.get("maxDDWon", 0), pfWon=sm.get("pfWon"),
                    firstWon=sum(t["won"] for t in ts if t["entryTime"] < mid),
                    secondWon=sum(t["won"] for t in ts if t["entryTime"] >= mid),
                    # 엄격 확인: 3달씩 4구간 · 큰 수익 5번 빼기 · 체결 0.25%씩 더 나쁘면
                    quarters=[round(sum(t["won"] for t in ts if a <= t["entryTime"] < b)) for a, b in zip(q_edges, q_edges[1:])],
                    noTop5=sum(ws[:-5]) if len(ws) > 5 else 0,
                    stressWon=sum(ws) - sum(t.get("amount", p["invest"]) for t in ts) * 0.005)
    exit_cmp = [vrow("지금 설정", trades)] + [vrow(vn, var.get(vn, [])) for vn, _ in EXIT_VARIANTS]
    # 12/26 밤: 🔥 가격차 과열 필터 — 신호 때 빗썸만 해외보다 유난히 비쌌던 매매를 뺀 경우 (같은 매매 목록에서 빼기만 한 근사값)
    try:
        import gap as _gap
        progress(len(pool), len(pool), "가격차(해외 시세) 확인 중")
        _dl = _gap.DevLookup(p["days"])
        for t in trades:
            d = _dl.at(t["market"], t["signalTime"], tf)
            t["gapDev"] = None if d is None else round(d, 2)
        for g in (3, 5):
            exit_cmp.append(vrow(f"지금 설정 + 🔥 가격차 과열 +{g}%↑ 안 삼 (근사)", [t for t in trades if t["gapDev"] is None or t["gapDev"] < g]))
        hot_tr = [t for t in trades if t["gapDev"] is not None and t["gapDev"] >= 3]
        exit_cmp.append(vrow("참고: 🔥 가격차 과열 +3%↑ 때 산 매매만", hot_tr))
    except Exception as e:
        exit_cmp.append(dict(vrow("", []), name=f"⚠️ 가격차 필터 오류 (필터 없이 계산됨): {str(e)[:60]}"))
    man = lambda w: f"{w / 10000:,.0f}만"
    if p["capital"]:
        exit_cmp.append(vrow(f"참고: 돈 제한 없을 때 ({man(p['invest'])}씩)", raw))
    return dict(exitCompare=exit_cmp, hourTable=hour_tab[0], dayTable=hour_tab[1], time=scanner.now_kst(), params=p, coins=len(pool), poolNote=pool_note, errors=errors,
                dataFrom=min(starts)[:16].replace("T", " ") if starts else None,
                seconds=round(time.time() - t0), summary=summarize(trades), bySetup=by_setup,
                byCoin=by_coin, trades=trades)


# ───────── 실시간 단타 스캔 ─────────
def scan(body=None, progress=lambda d, t, m: None):
    p = params(body)
    t0 = time.time()
    pool, names, val = _pool(p, progress)
    btc = fetch("KRW-BTC", 60, 80)
    btc_ok = btc_filter(btc, 20)
    try:
        btc_d = htf_lookup(fetch_days("KRW-BTC", 60), timedelta(days=1))
    except Exception:
        btc_d = lambda t: None
    btc_h1 = htf_lookup(btc, timedelta(hours=1))
    b_ends = [x["ts"] + timedelta(hours=1) for x in btc]

    def btc_chg(t, hours=24):
        k = bisect_right(b_ends, t) - 1
        if k < hours:
            return None
        return (btc[k]["c"] - btc[k - hours]["c"]) / btc[k - hours]["c"] * 100
    now_ok = btc_ok(btc[-1]["ts"] + timedelta(hours=1)) if btc else False
    btc_gap_now = None
    if len(btc) > 21:
        e20 = ema([x["c"] for x in btc], 20)
        btc_gap_now = (btc[-1]["c"] - e20[-1]) / e20[-1] * 100     # 마감된 마지막 1시간봉 기준
    big_now = p["bigBtcGap"] > 0 and btc_gap_now is not None and btc_gap_now >= p["bigBtcGap"]
    amount_now = p["investBig"] if big_now else p["invest"]
    if not p["useBtc1h"]:
        btc_ok = lambda t: True

    def one(m):
        cs = fetch(m, p["tf"] if p["tf"] in (15, 30, 60, 240) else 15, 199)
        if len(cs) < 60:
            return None
        coin_d = htf_lookup(fetch_days(m, 60), timedelta(days=1)) if (p["useCoinD"] or p["maxDGap"] > 0) else None
        sig, ind = signals(cs, p, btc_ok, coin_d, btc_d, btc_h1, btc_chg)
        last = len(cs) - 1
        hit = [i for i in range(max(0, last - p["recent"] + 1), last + 1) if sig[i]]
        c, vw, at = cs[last]["c"], ind["vwap"][last], ind["atr"][last]
        si = hit[-1] if hit else last
        entry = cs[si]["h"] if (hit and p["breakEntry"]) else c   # 돌파 진입이면 신호봉 고가가 매수 기준가
        momo = bool(hit) and sig[si] == "급등추종"
        stop = entry * (1 - p["momoStop"] / 100) if momo else (stop_price(cs, si, ind["atr"], p, entry) if at else None)
        risk = entry - stop if stop is not None else None
        ok = risk is not None and risk > 0
        # 1/2 엉아: 단타 힘 점수용 (백테스트 context/extra와 같은 정의 · 신호봉 기준)
        pw = {}
        if hit and si >= 24:
            cl_ = [x["c"] for x in cs]
            pw["chg24h"] = (cl_[si] - cl_[si - 24]) / cl_[si - 24] * 100 if cl_[si - 24] else None
            w_ = cl_[max(0, si - 19):si + 1]
            if len(w_) == 20:
                mu_ = sum(w_) / 20
                pw["bbWidth"] = 4 * (sum((x - mu_) ** 2 for x in w_) / 20) ** 0.5 / mu_ * 100
            pw["emaGap"] = (ind["ef"][si] - ind["es"][si]) / ind["es"][si] * 100 if ind["es"][si] else None
            try:
                cd_ = coin_d or htf_lookup(fetch_days(m, 60), timedelta(days=1))
                v_ = cd_(cs[si]["ts"] + timedelta(minutes=p["tf"]))
                pw["coinDGap"] = v_[1] if v_ else None
            except Exception:
                pw["coinDGap"] = None
        flags_ = {cs[k]["t"]: cs[k]["c"] > ind["es"][k] for k in range(max(0, last - 8), last + 1) if ind["es"][k]}
        return dict(market=m, symbol=m[4:], name=names.get(m, m), status=sig[si] if hit else None, power=pw, _flags=flags_,
                    signalTime=cs[si]["t"] if hit else None, time=cs[last]["t"], close=c,
                    vwap=vw, vwapDist=(c - vw) / vw * 100 if vw else None,
                    rvol=(cs[last]["v"] / ind["va"][last]) if ind["va"][last] else None,
                    rsi=ind["rsi"][last], atr=at, entry=entry, breakEntry=p["breakEntry"], limitEntry=p["limitEntry"],
                    stop=stop if ok else None, target=(None if momo else entry + risk * p["rr"]) if ok else None,
                    momo=momo, momoTrail=p["momoTrail"],
                    value24h=val.get(m, 0), amount=amount_now if hit else None,
                    barsAfter=(last - si) if hit else None,
                    highAfter=max((cs[k]["h"] for k in range(si + 1, last + 1)), default=None) if hit else None)

    rows, errors, done = [], 0, 0
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = [ex.submit(one, m) for m in pool]
        for fu in as_completed(futs):
            done += 1
            try:
                r = fu.result()
                if r:
                    rows.append(r)
            except Exception:
                errors += 1
            progress(done, len(pool), "코인 검사 중")
    up_, tot_ = {}, {}                          # 1/2: 시장 폭 = 그 시각 1시간 EMA20 위에 있는 코인 비율
    for r in rows:
        for k, v in (r.pop("_flags", None) or {}).items():
            tot_[k] = tot_.get(k, 0) + 1
            up_[k] = up_.get(k, 0) + (1 if v else 0)
    for r in rows:
        k = r.get("signalTime")
        if k and r.get("power") is not None:
            r["power"]["breadth"] = up_[k] / tot_[k] * 100 if tot_.get(k, 0) >= 10 else None
    order = {"돌파": 0, "빗각눌림": 1, "VWAP지지": 2}
    rows.sort(key=lambda r: (order.get(r["status"], 9), -(r["value24h"] or 0)))
    btcd = btc_d(datetime.now(scanner.KST).replace(tzinfo=None)) if btc_d else None
    return dict(time=scanner.now_kst(), btc1hUp=now_ok, btcGap=btc_gap_now, bigNow=big_now, btcDUp=bool(btcd and btcd[0]), params=p, scanned=len(pool),
                errors=errors, seconds=round(time.time() - t0), rows=rows)
