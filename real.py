"""빗썸 실전매매 숫자 계산 (12/21~) — 조회만 해요. 주문을 내는 코드는 이 파일에 없어요.

GitHub Actions 자동매매 실행(alerts.yml, 빗썸)이 live_record.py로 이 계산을 불러서
결과를 잠가(암호화) live-data 브랜치에 남기고, 대시보드(static/live.html)가 비밀번호로 열어요.
Render에는 키가 필요 없어요.
"""
import base64
import hashlib
import hmac
import json
import os
import time
import uuid
from datetime import datetime, timedelta, timezone

import requests

API = "https://api.bithumb.com"
KST = timezone(timedelta(hours=9))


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
    try:                       # Fixie 사용 횟수 세기 (coin_trade.fx_count와 같은 파일)
        import json as _j
        from datetime import datetime as _d, timedelta as _t, timezone as _z
        mon = _d.now(_z(_t(hours=9))).strftime("%Y-%m")
        try:
            d = _j.load(open("alerts_state_fixie.json"))
        except Exception:
            d = {}
        if px:
            d[mon] = int(d.get(mon) or 0) + 1
            _j.dump(d, open("alerts_state_fixie.json", "w"))
    except Exception:
        pass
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
    # 12/30: 손절(cut)·지키기(lock)·추세선(tl)·단타(day)·스윙(sw) 주문도 자동매매로 인정
    return cid.startswith(("pump-", "tp", "cut", "lock-", "tl-", "tltp", "day-", "daytp", "sw-"))


KIND = (("pump-", "급등주"), ("tl-", "추세선"), ("day-", "단타"), ("sw-", "스윙"))
FEE = 0.0004


def _kind(cid):
    for k, v in KIND:
        if str(cid or "").startswith(k):
            return v
    return "기타"


def _lp(cid):
    """주문 이름 끝의 -L(팔기로 한 선)·-P(그때 가격) 만분율 읽기"""
    import re
    m = re.search(r"-L(\d+)-P(\d+)", str(cid or ""))
    return (int(m.group(1)) / 10000, int(m.group(2)) / 10000) if m else (None, None)


WHY = dict(s="손절", k="지키기", b="비트 정리", w="힘없어 정리", e="본전 정리", t="시간 정리", f="지표 전 정리", v="스윙으로 바꿔 타기", x="정리")


def _how(o, pnl=None):
    cid = str(o.get("client_order_id") or "")
    if cid.startswith(("tp", "tltp", "daytp")):
        return "익절"
    if cid.startswith("cut"):
        import re
        m = re.search(r"-R([a-z])$", cid)
        if m and m.group(1) != "x":
            return WHY.get(m.group(1), "정리")
        # 1/1: 이유 글자가 없으면 '팔기로 한 선'(L)과 그때 가격(P)으로 짐작 — 산 값 대비 만분율
        L, P = _lp(cid)
        if L:
            if abs(L - P) < 0.0002:
                return "조건 정리 (시간·비트·힘없음)"
            if L < 0.998:
                return f"손절 (선 {(L - 1) * 100:+.1f}%)"
            if L <= 1.002:
                return "본전 정리"
            return f"지키기 (선 {(L - 1) * 100:+.1f}%)"
        if pnl is not None:
            return "손절" if pnl < 0 else "수익 정리"    # 12/30 전 주문은 이유 기록이 없음
        return "정리"
    if cid.startswith("lock-"):
        return "지키기"
    return "정리"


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
            p = pos.setdefault(m, dict(qty=0.0, cost=0.0, since=t, lim=0.0, kind=_kind(o.get("client_order_id"))))
            p["qty"] += q
            p["cost"] += funds + fee
            p["lim"] += (_f(o.get("price")) or funds / q) * q       # 백테스트는 신호 지정가에 산 걸로 계산
        elif side == "ask" and m in pos and pos[m]["qty"] > 0:   # 12/30: 자동매매로 산 코인을 판 건 주문 이름과 상관없이 다 판 것으로
            p = pos[m]
            sq = min(q, p["qty"])
            avg = p["cost"] / p["qty"]
            got = (funds - fee) * (sq / q)
            pnl = got - avg * sq
            cid = str(o.get("client_order_id") or "")
            lim = p["lim"] / p["qty"] if p["qty"] else avg
            fill = (funds / q) if q else 0
            L, P = _lp(cid)
            if L:                                  # 시장가 정리: 선 가격 = 산 값 × L
                fill_buy = (p["cost"] / p["qty"]) / (1 + FEE)   # 봇의 '산 값'(entry)과 같은 체결가
                ideal = fill_buy * L
                lag, slip = (P - L) * 100, (fill / (fill_buy * P) - 1) * 100 if P else None
            elif o.get("ord_type") in (None, "limit") and cid.startswith(("tp", "tltp", "daytp", "lock-")) and _f(o.get("price")):
                ideal, lag, slip = _f(o.get("price")), 0.0, (fill / _f(o.get("price")) - 1) * 100
            else:
                ideal = lag = slip = None
            bt = round((ideal * (1 - FEE) / (lim * (1 + FEE)) - 1) * 100, 2) if ideal and lim else None
            closed.append(dict(market=m, qty=sq, buy=avg, sell=got / sq if sq else 0, pnl=round(pnl),
                               pct=round(pnl / (avg * sq) * 100, 2) if avg * sq else 0,
                               buyAt=f"{p['since']:%m/%d %H:%M}" if p.get("since") else "",
                               sellAt=f"{t:%m/%d %H:%M}" if t else "", day=f"{t:%Y-%m-%d}" if t else "",
                               how=_how(o, pnl), kind=p.get("kind", "기타"), bt=bt,
                               lag=round(lag, 2) if lag is not None else None,
                               slip=round(slip, 2) if slip is not None else None))
            p["qty"] -= sq
            p["cost"] -= avg * sq
            if p["qty"] <= 1e-9:
                pos.pop(m)
    # 12/30: 계좌에 코인이 거의 없으면 이미 판 것 (주문 기록이 빠졌어도 보유로 남지 않게)
    bal = {f"KRW-{a.get('currency')}": _f(a.get("balance")) + _f(a.get("locked")) for a in accts}
    if accts:
        for m in [m for m, p in pos.items() if bal.get(m, 0) < p["qty"] * 0.1]:
            pos.pop(m)
            opened = [o for o in opened if o["market"] != m]
    missed = [dict(market=o.get("market"), price=_f(o.get("price")), created=str(o.get("created_at") or ""),
                   kind=_kind(o.get("client_order_id")), id=o.get("_id"), touched=o.get("_touched"))
              for o in orders if o.get("side") == "bid" and _bot(o) and o.get("state") == "cancel" and _f(o.get("executed_volume")) <= 0]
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
                trades=len(closed), wins=wins, missed=missed[::-1], days=days, closed=closed[::-1], holds=holds, open=opened,
                krw=round(krw), coins=sorted(coins, key=lambda c: -c["value"]),
                account=round(krw + sum(c["value"] for c in coins)))
