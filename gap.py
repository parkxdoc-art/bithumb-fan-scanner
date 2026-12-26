"""거래소 가격차 실험 (12/26) — 빗썸 가격이 해외(게이트·OKX)보다 비싸게/싸게 튈 때, 그 뒤 빗썸 가격이 어떻게 움직였나

가격차(김프) = 빗썸 원화 가격 ÷ (해외 USDT 가격 × 빗썸 USDT 원화 가격) - 1
  → 달러 환율이 아니라 빗썸 USDT 가격으로 나누니까 환율·USDT 김프는 빠지고, '이 코인만' 비싸거나 싼 정도만 남음
평소 가격차 = 직전 72시간(1시간봉) 가격차의 가운데값
튐 = 지금 가격차 - 평소 가격차

  · 🔥 과열: 튐이 +기준% 이상 (빗썸만 유난히 비쌈) → 그 뒤 빗썸 가격이 떨어졌나? (고점 경고로 쓸 수 있나)
  · 🧊 할인: 튐이 -기준% 이하 (빗썸만 유난히 쌈)   → 그 뒤 빗썸 가격이 올랐나? (매수 후보로 쓸 수 있나)

비교 기준: 같은 코인 같은 기간의 '아무 때나 산 경우' 평균 → 이것보다 확실히 좋아야 의미 있음
확실한지 보려고 기간을 앞·뒤 반으로 나눠서 둘 다 같은 방향인지도 봄 (한쪽만 좋으면 우연일 수 있음)
매매 계산: 신호 다음 봉 시가에 사서 익절/손절/최대 보유 시간 · 수수료+미끄러짐 왕복 0.25%
"""
import statistics as stx
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta

import requests

import daytrade
import scanner

DEFAULTS = dict(
    days=180,        # 볼 기간(일)
    top=60,          # 빗썸 24시간 거래대금 상위 몇 개
    base=72,         # 평소 가격차 = 직전 몇 시간 가운데값
    th=3.0,          # 튐 기준(%)
    gapHold=24,      # 같은 코인 같은 신호는 몇 시간에 한 번만
    tp=5.0,          # 할인 매수 익절(%)
    sl=4.0,          # 할인 매수 손절(%)
    hold=24,         # 최대 보유(시간)
    cost=0.25,       # 왕복 수수료+미끄러짐(%)
    amount=500000,   # 한 번 금액(원)
)
HS = (4, 12, 24)


def params(body=None):
    return scanner.params(body, DEFAULTS)


# ───────── 해외 1시간봉 (게이트 → 안 되면 OKX) ─────────
S = requests.Session()


def _kst(sec):
    return datetime.utcfromtimestamp(int(sec)) + timedelta(hours=9)


def _gate(sym, days):
    out, end = {}, int(time.time())
    start = end - days * 86400 - 80 * 3600
    t = start
    while t < end:
        t2 = min(end, t + 900 * 3600)
        r = S.get("https://api.gateio.ws/api/v4/spot/candlesticks",
                  params=dict(currency_pair=f"{sym}_USDT", interval="1h", **{"from": t, "to": t2}), timeout=15)
        if r.status_code != 200:
            raise RuntimeError(f"gate {r.status_code}")
        for x in r.json():
            out[_kst(x[0])] = float(x[2])
        t = t2 + 3600
    return out


def _okx(sym, days):
    out, after = {}, ""
    stop = time.time() - days * 86400 - 80 * 3600
    for _ in range(80):
        q = dict(instId=f"{sym}-USDT", bar="1H", limit=100)
        if after:
            q["after"] = after
        j = S.get("https://www.okx.com/api/v5/market/history-candles", params=q, timeout=15).json()
        d = j.get("data") or []
        if j.get("code") not in ("0", 0) or not d:
            if not out:
                raise RuntimeError(f"okx {j.get('code')} {j.get('msg', '')}"[:60])
            break
        for x in d:
            out[_kst(int(x[0]) // 1000)] = float(x[4])
        after = d[-1][0]
        if int(after) / 1000 < stop:
            break
        time.sleep(0.12)
    return out


def foreign(sym, days):
    errs = []
    for name, fn in (("게이트", _gate), ("OKX", _okx)):
        try:
            d = fn(sym, days)
            if len(d) > 48:
                return name, d
            errs.append(f"{name} 봉 부족")
        except Exception as e:
            errs.append(f"{name} {str(e)[:40]}")
    raise RuntimeError(" / ".join(errs))


# ───────── 계산 ─────────
def _stats(xs):
    if not xs:
        return dict(n=0)
    return dict(n=len(xs), avg=sum(xs) / len(xs), med=stx.median(xs), win=sum(1 for x in xs if x > 0) / len(xs) * 100)


def analyze_coin(rows, fx, usdt, p):
    """rows: 빗썸 1시간봉(오래된→최근). 이 코인의 신호와 그 뒤 수익률"""
    prem, idx = [], []
    for i, r in enumerate(rows):
        f, u = fx.get(r["ts"]), usdt.get(r["ts"])
        if f and u:
            prem.append(r["c"] / (f * u) - 1)
            idx.append(i)
    n = len(rows)
    ev, allr, last = [], {h: [] for h in HS}, {}
    for k in range(len(idx)):
        i = idx[k]
        if i + 1 >= n:
            continue
        e = rows[i + 1]["o"]
        for h in HS:
            if i + h < n:
                allr[h].append((rows[i + h]["c"] / e - 1) * 100)
        if k < p["base"]:
            continue
        win = prem[k - p["base"]:k]
        dev = (prem[k] - stx.median(win)) * 100
        kind = "hot" if dev >= p["th"] else "cold" if dev <= -p["th"] else None
        if not kind or (kind in last and i - last[kind] < p["gapHold"]):
            continue
        last[kind] = i
        fr = {h: ((rows[i + h]["c"] / e - 1) * 100 if i + h < n else None) for h in HS}
        # 매매 계산 (할인 = 사기, 과열 = 참고로 같은 방식)
        tp, sl = e * (1 + p["tp"] / 100), e * (1 - p["sl"] / 100)
        out, why = None, "시간"
        for j in range(i + 1, min(n, i + 1 + p["hold"])):
            b = rows[j]
            if b["l"] <= sl:
                out, why = sl, "손절"
                break
            if b["h"] >= tp:
                out, why = tp, "익절"
                break
        if out is None:
            j = min(n - 1, i + p["hold"])
            out = rows[j]["c"]
        ev.append(dict(kind=kind, t=rows[i]["t"], dev=dev, prem=prem[k] * 100, fr=fr,
                       trade=(out / e - 1) * 100 - p["cost"], why=why, half=None))
    return ev, allr


def backtest(p, progress=None):
    t0 = time.time()
    names = dict(scanner.krw_markets())
    mk = [m for m in names if m != "KRW-USDT"]
    tk = scanner.tickers(mk)
    pool = sorted(mk, key=lambda m: -float(tk.get(m, {}).get("acc_trade_price_24h") or 0))[:p["top"]]
    bars = p["days"] * 24 + p["base"] + 30
    if progress:
        progress(0, len(pool), "빗썸 USDT 시세 받는 중")
    usdt = {r["ts"]: r["c"] for r in daytrade.fetch("KRW-USDT", 60, bars)}
    if len(usdt) < 100:
        raise RuntimeError("빗썸 USDT 원화 시세를 못 받았어요")
    events, base_all, skipped, src, nolist = [], {h: [] for h in HS}, [], {}, []

    def one(m):
        sym = m[4:]
        name_src, fx = foreign(sym, p["days"])
        rows = daytrade.fetch(m, 60, bars)
        ev, allr = analyze_coin(rows, fx, usdt, p)
        return m, name_src, ev, allr

    done = 0
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(one, m): m for m in pool}
        for fu in as_completed(futs):
            done += 1
            m = futs[fu]
            try:
                m, s, ev, allr = fu.result()
                src[s] = src.get(s, 0) + 1
                for e in ev:
                    e.update(market=m, name=names.get(m, m))
                events += ev
                for h in HS:
                    base_all[h] += allr[h]
            except Exception as e:
                msg = str(e)
                if "gate 400" in msg and "51001" in msg:      # 두 곳 다 '그런 코인 없음' → 해외 미상장 (오류 아님)
                    nolist.append(names.get(m, m))
                else:
                    skipped.append(f"{names.get(m, m)}({msg[:50]})")
            if progress:
                progress(done, len(pool), f"{done}/{len(pool)} · 신호 {len(events)}개")
    if not events and len(skipped) + len(nolist) == len(pool):
        raise RuntimeError("해외 거래소 시세를 하나도 못 받았어요 (오류) — " + "; ".join(skipped[:3]))
    # 앞·뒤 반 나누기 (시간 기준)
    ts = sorted(e["t"] for e in events)
    mid = ts[len(ts) // 2] if ts else ""
    for e in events:
        e["half"] = "앞" if e["t"] < mid else "뒤"

    def group(kind):
        evs = [e for e in events if e["kind"] == kind]
        g = dict(n=len(evs))
        for h in HS:
            g[f"r{h}"] = _stats([e["fr"][h] for e in evs if e["fr"][h] is not None])
        for half in ("앞", "뒤"):
            g[half] = _stats([e["fr"][24] for e in evs if e["half"] == half and e["fr"][24] is not None])
        tr = [e["trade"] for e in evs]
        g["trade"] = _stats(tr)
        g["tradeWon"] = sum(tr) / 100 * p["amount"]
        g["why"] = {k: sum(1 for e in evs if e["why"] == k) for k in ("익절", "손절", "시간")}
        g["drop24"] = (sum(1 for e in evs if (e["fr"][24] or 0) <= -3) / len(evs) * 100) if evs else None
        return g

    base = {f"r{h}": _stats(base_all[h]) for h in HS}
    recent = sorted(events, key=lambda e: e["t"], reverse=True)[:30]
    return dict(params=p, base=base, hot=group("hot"), cold=group("cold"), recent=recent,
                coins=len(pool) - len(skipped) - len(nolist), pool=len(pool), skipped=skipped, nolist=nolist, src=src,
                secs=round(time.time() - t0), mid=mid)


# ───────── 다른 백테스트에서 쓰는 '그 시각 가격차 튐' 조회 (12/26 밤) ─────────
class DevLookup:
    """market → {1시간봉 시작 시각: 튐%}. 필요한 코인만 한 번씩 받아 둠. 해외에 없거나 못 받으면 None(= 필터 안 걸림)"""

    def __init__(self, days, base=72):
        self.days, self.base, self.cache, self.err, self.close = days, base, {}, {}, {}
        rows = daytrade.fetch("KRW-USDT", 60, days * 24 + base + 60)
        self.usdt = {r["ts"]: r["c"] for r in rows}

    def series(self, market):
        if market in self.cache:
            return self.cache[market]
        out = None
        try:
            _, fx = foreign(market[4:], self.days + 5)
            rows = daytrade.fetch(market, 60, self.days * 24 + self.base + 60)
            self.close[market] = {r["ts"]: r["c"] for r in rows}
            prem, tss = [], []
            for r in rows:
                f, u = fx.get(r["ts"]), self.usdt.get(r["ts"])
                if f and u:
                    prem.append(r["c"] / (f * u) - 1)
                    tss.append(r["ts"])
            out = {}
            for k in range(self.base, len(prem)):
                out[tss[k]] = (prem[k] - stx.median(prem[k - self.base:k])) * 100
        except Exception as e:
            self.err[market] = str(e)[:60]
        self.cache[market] = out
        return out

    def at(self, market, signal_time, tf=60):
        """신호봉(tf분) 마감 시점에 이미 마감된 마지막 1시간봉의 튐%"""
        s = self.series(market)
        if not s:
            return None
        st = datetime.fromisoformat(str(signal_time)[:19])
        end = st + timedelta(minutes=tf)
        h = end.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
        return s.get(h)


def overheat_exit(trades, dl, th, fee_pct, slip_pct):
    """들고 있는 동안 1시간봉 마감 때 가격차 튐이 th% 이상이면 그 봉 종가에 바로 판 것으로 바꿔 계산 (원래 팔기 전에만)"""
    fee, slip = fee_pct / 100, slip_pct / 100
    out, changed = [], 0
    for t in trades:
        s, cl = dl.series(t["market"]), dl.close.get(t["market"])
        nt = t
        if s and cl:
            h = datetime.fromisoformat(t["entryTime"][:19])
            end = datetime.fromisoformat(t["exitTime"][:19])
            while h < end:
                d = s.get(h)
                if d is not None and d >= th and h in cl:
                    c = cl[h] * (1 - slip)
                    pct = (c * (1 - fee) / (t["entry"] * (1 + fee)) - 1) * 100
                    nt = dict(t, exit=c, exitTime=(h + timedelta(hours=1)).isoformat(), pct=pct,
                              won=t.get("amount", 0) * pct / 100, why="🔥과열팔기",
                              bars=int((h - datetime.fromisoformat(t["entryTime"][:19])).total_seconds() // 3600) + 1)
                    changed += 1
                    break
                h += timedelta(hours=1)
        out.append(nt)
    return out, changed
