"""빗썸 실전매매 대시보드 (12/21~) — 조회만 해요. 주문을 내는 코드는 이 파일에 없어요.

Render 환경변수 (빗썸 서비스 bithumb-fan-scanner에만)
- BITHUMB_ACCESS_KEY / BITHUMB_SECRET_KEY : 자동매매와 같은 키 (화면·로그에 절대 안 나옴)
- BITHUMB_PROXY : Fixie 주소 (키에 등록한 고정 IP로 나가야 해서)
- DASH_PIN      : 대시보드 비밀번호 (없으면 계좌 정보를 아예 안 보여줌)
- REAL_START    : 실전 시작일 (기본 2026-12-21) · REAL_BASE : 시작 자금 (기본 200000)

Fixie 무료 한도(한 달 500번)를 자동매매와 같이 쓰니까, 새로고침 한 번에 개인 API는 2번만 불러요
(/v1/accounts, /v1/orders). 현재가는 공개 시세라 Fixie를 안 거쳐요. 결과는 10분 동안 재사용해요.
"""
import base64
import hashlib
import hmac
import json
import os
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

import requests

API = "https://api.bithumb.com"
KST = timezone(timedelta(hours=9))
CACHE_SEC = 600

_cache = {"at": 0.0, "data": None}
_lock = threading.Lock()
_bad = {"n": 0, "until": 0.0}


def _env(k, d=""):
    return (os.environ.get(k) or d).strip()


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _token(qs):
    pl = dict(access_key=_env("BITHUMB_ACCESS_KEY"), nonce=str(uuid.uuid4()), timestamp=int(time.time() * 1000))
    if qs:
        pl.update(query_hash=hashlib.sha512(qs.encode()).hexdigest(), query_hash_alg="SHA512")
    h = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = _b64(json.dumps(pl, separators=(",", ":")).encode())
    sig = _b64(hmac.new(_env("BITHUMB_SECRET_KEY").encode(), f"{h}.{p}".encode(), hashlib.sha256).digest())
    return f"{h}.{p}.{sig}"


def _get(path, qs=""):
    """개인 API 조회 (GET만). 키·주소는 오류 문구에도 안 넣어요"""
    px = _env("BITHUMB_PROXY")
    r = requests.get(API + path + ("?" + qs if qs else ""), headers={"Authorization": "Bearer " + _token(qs)},
                     timeout=15, proxies={"http": px, "https": px} if px else None)
    try:
        j = r.json()
    except Exception:
        j = {}
    if r.status_code >= 400:
        e = (j.get("error") or {}) if isinstance(j, dict) else {}
        raise RuntimeError(f"빗썸 {r.status_code} {e.get('name', '')} {e.get('message', '')}".strip()[:160])
    return j


def _f(v):
    try:
        return float(v or 0)
    except Exception:
        return 0.0


def _when(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(KST)
    except Exception:
        return None


def _bot(o):
    cid = str(o.get("client_order_id") or "")
    return cid.startswith("pump-") or cid.startswith("tp")


def _prices(markets):
    if not markets:
        return {}
    out = {}
    for m in sorted(markets):                                   # 공개 시세라 Fixie 안 거침
        try:
            r = requests.get(API + "/v1/ticker", params={"markets": m}, timeout=8)
            for t in (r.json() if r.ok else []):
                out[t["market"]] = _f(t.get("trade_price"))
        except Exception:
            pass
    return out


def build(accts, orders, prices, start, base, now):
    """계좌·주문 목록 → 대시보드 숫자 (자동매매 주문만 손익 계산)"""
    orders = sorted((o for o in orders if (_when(o.get("created_at")) or now) >= start),
                    key=lambda o: str(o.get("created_at")))
    pos, closed, opened = {}, [], []
    for o in orders:
        m, side, st = o.get("market"), o.get("side"), o.get("state")
        q, funds, fee = _f(o.get("executed_volume")), _f(o.get("executed_funds")), _f(o.get("paid_fee"))
        bot = _bot(o)
        t = _when(o.get("created_at"))
        if st in ("wait", "watch"):
            if bot or (side == "ask" and m in pos):
                opened.append(dict(market=m, side=side, price=_f(o.get("price")), vol=_f(o.get("volume")),
                                   left=_f(o.get("remaining_volume")), at=f"{t:%m/%d %H:%M}" if t else "",
                                   kind="매수 대기" if side == "bid" else ("익절 대기" if bot else "매도 대기")))
        if q <= 0:
            continue
        if side == "bid" and bot:
            p = pos.setdefault(m, dict(qty=0.0, cost=0.0, since=t))
            p["qty"] += q
            p["cost"] += funds + fee
        elif side == "ask" and m in pos and pos[m]["qty"] > 0 and (bot or not o.get("client_order_id")):
            p = pos[m]
            sq = min(q, p["qty"])
            avg = p["cost"] / p["qty"]
            got = (funds - fee) * (sq / q)
            pnl = got - avg * sq
            closed.append(dict(market=m, qty=sq, buy=avg, sell=got / sq if sq else 0, pnl=round(pnl),
                               pct=round(pnl / (avg * sq) * 100, 2) if avg * sq else 0,
                               buyAt=f"{p['since']:%m/%d %H:%M}" if p.get("since") else "",
                               sellAt=f"{t:%m/%d %H:%M}" if t else "", day=f"{t:%Y-%m-%d}" if t else "",
                               how="익절" if str(o.get("client_order_id") or "").startswith("tp") else "정리"))
            p["qty"] -= sq
            p["cost"] -= avg * sq
            if p["qty"] <= 1e-9:
                pos.pop(m)
    tpx = {o["market"]: o["price"] for o in opened if o["kind"] == "익절 대기"}
    holds = []
    for m, p in pos.items():
        cur = prices.get(m) or 0
        avg = p["cost"] / p["qty"] if p["qty"] else 0
        val = cur * p["qty"]
        holds.append(dict(market=m, qty=p["qty"], avg=avg, cur=cur, value=round(val), cost=round(p["cost"]),
                          pnl=round(val - p["cost"]) if cur else None,
                          pct=round((cur / avg - 1) * 100, 2) if cur and avg else None,
                          tp=tpx.get(m) or round(avg * 1.15, 8), since=f"{p['since']:%m/%d %H:%M}" if p.get("since") else ""))
    krw = sum(_f(a.get("balance")) + _f(a.get("locked")) for a in accts if a.get("currency") == "KRW")
    coins = []
    for a in accts:
        c = a.get("currency")
        q = _f(a.get("balance")) + _f(a.get("locked"))
        if c == "KRW" or q <= 0:
            continue
        cur = prices.get(f"KRW-{c}") or 0
        coins.append(dict(coin=c, qty=q, value=round(cur * q), avg=_f(a.get("avg_buy_price"))))
    real = sum(c["pnl"] for c in closed)
    unreal = sum(h["pnl"] or 0 for h in holds)
    days = {}
    for c in closed:
        days[c["day"]] = days.get(c["day"], 0) + c["pnl"]
    wins = sum(1 for c in closed if c["pnl"] > 0)
    return dict(ok=True, at=f"{now:%Y-%m-%d %H:%M}", start=f"{start:%Y-%m-%d}", base=base,
                realized=round(real), unrealized=round(unreal), equity=round(base + real + unreal),
                ret=round((real + unreal) / base * 100, 2) if base else 0,
                trades=len(closed), wins=wins, days=days, closed=closed[::-1], holds=holds, open=opened,
                krw=round(krw), coins=sorted(coins, key=lambda c: -c["value"]),
                account=round(krw + sum(c["value"] for c in coins)))


def snapshot(pin, force=False):
    want = _env("DASH_PIN")
    if not want:
        return dict(ok=False, why="Render 환경변수에 DASH_PIN(대시보드 비밀번호)이 아직 없어요.")
    if time.time() < _bad["until"]:
        return dict(ok=False, why="비밀번호를 여러 번 틀려서 5분 동안 잠겼어요.")
    if not hmac.compare_digest(str(pin or "").encode(), want.encode()):
        _bad["n"] += 1
        if _bad["n"] >= 5:
            _bad.update(n=0, until=time.time() + 300)
        return dict(ok=False, why="비밀번호가 달라요.", pin=True)
    _bad["n"] = 0
    if not (_env("BITHUMB_ACCESS_KEY") and _env("BITHUMB_SECRET_KEY")):
        return dict(ok=False, why="Render 환경변수에 빗썸 키가 아직 없어요.")
    with _lock:
        if _cache["data"] and time.time() - _cache["at"] < CACHE_SEC:
            d = dict(_cache["data"])
            d["cached"] = True
            d["fresh"] = int(CACHE_SEC - (time.time() - _cache["at"]))
            return d
        now = datetime.now(KST)
        try:
            start = datetime.fromisoformat(_env("REAL_START", "2026-12-21")).replace(tzinfo=KST)
        except Exception:
            start = datetime(2026, 12, 21, tzinfo=KST)
        base = _f(_env("REAL_BASE", "200000")) or 200000
        try:
            accts = _get("/v1/accounts")
            qs = "states[]=wait&states[]=done&states[]=cancel&limit=100&order_by=desc"   # 빗썸 예제처럼 [] 그대로 해시
            orders = _get("/v1/orders", qs)
        except Exception as e:
            return dict(ok=False, why=f"빗썸 조회 실패: {e}")
        mk = {o.get("market") for o in orders if o.get("market")}
        mk |= {f"KRW-{a['currency']}" for a in accts if a.get("currency") not in ("KRW", None)
               and _f(a.get("balance")) + _f(a.get("locked")) > 0}
        try:
            px = _prices(mk)
        except Exception:
            px = {}
        d = build(accts, orders, px, start, base, now)
        d["full"] = len(orders) >= 100
        _cache.update(at=time.time(), data=d)
        return dict(d, cached=False, fresh=CACHE_SEC)
