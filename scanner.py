"""빗각 눌림 스캐너 (빗썸 KRW 전체 코인)

순서: 비트코인 일봉 추세 → 코인 일봉 → 4시간봉 → 1시간봉 → 15분봉 빗각 신호
신호:
  돌파  - 1-2-3 고점 하락 추세선 위로 15분봉 마감 + 빗각 위 + 강한 거래량
  눌림  - 상승 빗각 근처까지 내려왔다가 선 위 양봉 마감 + 직전 봉 거래량이 평균보다 적음
  근접  - 빗각 위에 있고 선까지 거리가 가까움 (눌림 대기)
  이탈  - 빗각 아래로 마감 + 강한 거래량 (경고)
모든 판단은 마감된 봉만 사용 (진행 중인 마지막 봉 제외).

PC에서 바로 실행:  python3 scanner.py
"""
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))


def now_kst():
    return datetime.now(KST).strftime("%Y-%m-%d %H:%M")

# 거래소 선택: Render 환경 변수 EXCHANGE=upbit 이면 업비트, 없으면 빗썸 (두 API는 형식이 거의 같음)
import os as _os
EXCHANGE = (_os.environ.get("EXCHANGE") or "bithumb").strip().lower()
UPBIT = EXCHANGE == "upbit"
EX_NAME = "업비트" if UPBIT else "빗썸"
BASE = "https://api.upbit.com/v1" if UPBIT else "https://api.bithumb.com/v1"
_session = requests.Session()
_session.headers.update({"accept": "application/json"})

DEFAULTS = dict(
    pvL=10,          # 피벗 왼쪽 봉 수
    pvR=5,           # 피벗 오른쪽 봉 수 (확정 지연)
    maxAge=180,      # 기준 저점 유효 봉 수
    touchPct=0.3,    # 빗각 터치 허용 오차(%)
    nearPct=1.5,     # '근접'으로 볼 빗각까지 거리(%)
    cool=8,          # 같은 신호 최소 간격(봉)
    volLen=20,       # 거래량 평균 기간
    volMult=2.0,     # 강한 거래량 배수
    emaLen=20,       # 추세 필터 EMA 기간
    maxBreak=3,      # 추세 종료로 볼 빗각 이탈 횟수
    recent=4,        # 최근 몇 개 15분봉 안의 신호를 보여줄지 (4 = 1시간)
    minValue=1e9,    # 24시간 최소 거래대금(원)
    useBtc=True, useD=True, use4h=True, use1h=True,
)


ZERO_OK = {"vwapHour", "vwapWarm", "maxOpen", "maxPerBar", "dayStops", "hourFrom", "flatHour", "fibLook", "fibTarget"}


def params(body=None, defaults=None):
    p = dict(defaults or DEFAULTS)
    for k, v in (body or {}).items():
        if k not in p or v is None or v == "":
            continue
        try:
            if isinstance(p[k], bool):
                p[k] = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "on", "yes")
            elif isinstance(p[k], int):
                p[k] = max(0 if k in ZERO_OK else 1, int(float(v)))
            else:
                p[k] = max(0.0, float(v))
        except (TypeError, ValueError):
            pass
    return p


# ───────── 빗썸 API (초당 약 14회로 제한) ─────────
_lock = threading.Lock()
_last = [0.0]
GAP = 0.11 if UPBIT else 0.05   # 업비트는 초당 10회 제한


def _get(path, query=None, tries=4):
    for k in range(tries):
        with _lock:
            wait = _last[0] + GAP - time.time()
            if wait > 0:
                time.sleep(wait)
            _last[0] = time.time()
        try:
            r = _session.get(BASE + path, params=query, timeout=10)
            if r.status_code == 429:
                time.sleep(1 + k)
                continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            if k == tries - 1:
                raise
            time.sleep(1 + k)
    raise RuntimeError(EX_NAME + " 요청이 계속 거절됐어요: " + path)


def krw_markets():
    data = _get("/market/all", {"isDetails": "false"})
    return [(m["market"], m.get("korean_name") or m["market"]) for m in data
            if str(m.get("market", "")).startswith("KRW-")]


def tickers(markets):
    out = {}
    for i in range(0, len(markets), 100):
        for t in _get("/ticker", {"markets": ",".join(markets[i:i + 100])}):
            out[t["market"]] = t
    return out


def candles(market, tf, count=200):
    path = "/candles/days" if tf == "D" else f"/candles/minutes/{tf}"
    raw = list(reversed(_get(path, {"market": market, "count": count})))
    rows = [dict(o=float(x["opening_price"]), h=float(x["high_price"]), l=float(x["low_price"]),
                 c=float(x["trade_price"]), v=float(x["candle_acc_trade_volume"]),
                 t=x["candle_date_time_kst"]) for x in raw]
    return rows[:-1]  # 진행 중인 마지막 봉 제외


# ───────── 계산 ─────────
def ema(vals, n):
    k, e, out = 2 / (n + 1), None, []
    for v in vals:
        e = v if e is None else v * k + e * (1 - k)
        out.append(e)
    return out


def sma(vals, n):
    out, s = [None] * len(vals), 0.0
    for i, v in enumerate(vals):
        s += v
        if i >= n:
            s -= vals[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def trend_up(cs, n):
    """마지막 마감봉 종가가 EMA 위면 True"""
    if len(cs) < n + 1:
        return None
    closes = [x["c"] for x in cs]
    return closes[-1] > ema(closes, n)[-1]


def _line(x1, y1, x2, y2, x):
    return y1 + (y2 - y1) * (x - x1) / (x2 - x1)


def fan_series(cs, p):
    """봉마다 빗각·하락추세선 값과 신호(눌림/돌파/이탈)를 계산. 백테스트에서도 그대로 사용."""
    n = len(cs)
    L, R = p["pvL"], p["pvR"]
    lo = [x["l"] for x in cs]
    hi = [x["h"] for x in cs]
    cl = [x["c"] for x in cs]
    op = [x["o"] for x in cs]
    vo = [x["v"] for x in cs]
    va = sma(vo, p["volLen"])

    aY = aX = fY = fX = None   # 빗각: 기준 저점 → 높은 저점
    hY = hX = rY = rX = None   # 하락 추세선: 최고 고점 → 낮은 고점
    brk = 0
    fan = [None] * n
    res = [None] * n
    events = []
    brks = [0] * n
    last_pull = last_brk = -10 ** 9

    for i in range(n):
        j = i - R
        if j - L >= 0:
            # 피벗 저점
            if lo[j] < min(lo[j - L:j]) and lo[j] <= min(lo[j + 1:i + 1]):
                pl = lo[j]
                if aY is None or pl < aY or i - aX > p["maxAge"]:
                    aY, aX, fY, fX, brk = pl, j, None, None, 0
                else:
                    cur = None if fY is None else _line(aX, aY, fX, fY, j)
                    if fY is None or pl < cur:
                        fY, fX = pl, j      # 더 완만한 다음 빗각
            # 피벗 고점
            if hi[j] > max(hi[j - L:j]) and hi[j] >= max(hi[j + 1:i + 1]):
                ph = hi[j]
                if hY is None or ph >= hY or (aX is not None and hX < aX):
                    hY, hX, rY, rX = ph, j, None, None
                else:
                    rY, rX = ph, j

        fan[i] = None if fY is None else _line(aX, aY, fX, fY, i)
        res[i] = None if rY is None else _line(hX, hY, rX, rY, i)
        if i == 0:
            continue

        f, f1 = fan[i], fan[i - 1]
        cross_dn = f is not None and f1 is not None and cl[i] < f and cl[i - 1] >= f1
        cross_res = (res[i] is not None and res[i - 1] is not None
                     and cl[i] > res[i] and cl[i - 1] <= res[i - 1])
        if cross_dn:
            brk += 1
        strong = va[i] is not None and vo[i] >= va[i] * p["volMult"]
        dead = brk >= p["maxBreak"]

        touch = (f is not None and lo[i] <= f * (1 + p["touchPct"] / 100)
                 and cl[i] > f and cl[i] > op[i])
        quiet = va[i - 1] is not None and vo[i - 1] < va[i - 1]
        if touch and quiet and not dead and i - last_pull >= p["cool"]:
            events.append((i, "눌림"))
            last_pull = i
        if cross_res and f is not None and cl[i] > f and strong and not dead and i - last_brk >= p["cool"]:
            events.append((i, "돌파"))
            last_brk = i
        if cross_dn and strong:
            events.append((i, "이탈"))
        brks[i] = brk

    return dict(fan=fan, res=res, events=events, brks=brks, va=va)


def analyze_15m(cs, p):
    s = fan_series(cs, p)
    fan, res, events, va = s["fan"], s["res"], s["events"], s["va"]
    cl = [x["c"] for x in cs]
    vo = [x["v"] for x in cs]
    brk = s["brks"][-1]
    last = len(cs) - 1
    f = fan[last]
    recent = [(i, k) for i, k in events if i > last - p["recent"]]
    status = recent[-1][1] if recent else None
    dist = None if f is None else (cl[last] - f) / f * 100
    if status is None and dist is not None and 0 <= dist <= p["nearPct"] and brk < p["maxBreak"]:
        status = "근접"
    return dict(
        status=status,
        signalTime=cs[recent[-1][0]]["t"] if recent else None,
        close=cl[last],
        fan=f,
        res=res[last],
        dist=dist,
        volRatio=(vo[last] / va[last]) if va[last] else None,
        breaks=brk,
        dead=brk >= p["maxBreak"],
        time=cs[last]["t"],
    )


ORDER = {"돌파": 0, "눌림": 1, "근접": 2, "이탈": 3}


def scan(p=None, progress=lambda done, total, msg: None):
    p = params(p)
    started = time.time()
    progress(0, 0, "코인 목록 불러오는 중")
    mk = krw_markets()
    names = dict(mk)
    tk = tickers([m for m, _ in mk])

    progress(0, 0, "비트코인 일봉 확인 중")
    btc_up = trend_up(candles("KRW-BTC", "D"), p["emaLen"])
    base = dict(time=now_kst(), btcUp=btc_up, markets=len(mk), params=p)
    if p["useBtc"] and not btc_up:
        return dict(base, blocked=True, scanned=0, passed=0, rows=[], errors=0,
                    seconds=round(time.time() - started))

    pool = [m for m, _ in mk if float(tk.get(m, {}).get("acc_trade_price_24h") or 0) >= p["minValue"]]
    steps = (("D", "d", p["useD"]), ("240", "h4", p["use4h"]), ("60", "h1", p["use1h"]))

    def one(m):
        try:
            for tf, _, use in steps:
                if use and not trend_up(candles(m, tf), p["emaLen"]):
                    return None
            a = analyze_15m(candles(m, "15"), p)
            a.update(market=m, symbol=m[4:], name=names.get(m, m),
                     value24h=float(tk.get(m, {}).get("acc_trade_price_24h") or 0))
            return a
        except Exception as e:  # 한 코인 실패가 전체를 멈추지 않게
            return dict(market=m, error=str(e))

    rows, errors, done = [], 0, 0
    progress(0, len(pool), "코인 검사 중")
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(one, m) for m in pool]
        for fu in as_completed(futs):
            done += 1
            r = fu.result()
            if r is not None:
                if "error" in r:
                    errors += 1
                else:
                    rows.append(r)
            progress(done, len(pool), "코인 검사 중")

    rows.sort(key=lambda r: (ORDER.get(r["status"], 9), -(r["value24h"] or 0)))
    return dict(base, blocked=False, scanned=len(pool), passed=len(rows), rows=rows,
                errors=errors, seconds=round(time.time() - started))


if __name__ == "__main__":
    def show(d, t, msg):
        print(f"\r{msg} {d}/{t}   ", end="", flush=True)

    out = scan(None, show)
    print()
    print(f"[{out['time']}] 비트코인 일봉: {'상승' if out['btcUp'] else '약세'}")
    if out["blocked"]:
        print("비트코인 일봉이 약세라 매수 신호를 껐어요.")
    else:
        print(f"검사 {out['scanned']}개 · 상위 시간대 통과 {out['passed']}개 · 오류 {out['errors']}개 · {out['seconds']}초")
        for r in out["rows"]:
            if not r["status"]:
                continue
            fan = f"{r['fan']:,.4g}" if r["fan"] else "-"
            dist = f"{r['dist']:+.2f}%" if r["dist"] is not None else "-"
            vr = f"{r['volRatio']:.1f}배" if r["volRatio"] else "-"
            print(f"{r['status']:<3} {r['name']}({r['symbol']}) 종가 {r['close']:,.4g} · 빗각 {fan} ({dist}) · 거래량 {vr} · 이탈 {r['breaks']}회")
