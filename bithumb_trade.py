"""빗썸 급등주 자동매매 (12/20 시작)

- 연습(기본): 실제 주문은 하지 않고 "이렇게 주문했을 거예요"만 텔레그램으로 보냄
- 실전: GitHub Secrets에 BITHUMB_LIVE=1, BITHUMB_ACCESS_KEY, BITHUMB_SECRET_KEY 가 모두 있을 때만 진짜 주문
  · API 키 권한은 자산조회 · 주문조회 · 주문하기만. 출금하기는 절대 켜지 않음

규칙 (빗썸 급등주 최종본과 같음)
- 알림 뜬 후보를 지정가(종가 +0.5%)로 3시간 동안 사기 · 한 번 BITHUMB_AMOUNT원(기본 50만) · 동시에 BITHUMB_MAX개(기본 2)
- 사지면 바로 +15% 지정가 매도(익절) 걸어두기
- 그 밖의 정리(손절 -5% · +7% 넘은 뒤 +3% 지키기 · 12시간 +3% 못 감 · 비트 급락 · 지표 전 · 3일)는
  매시간 모의 계산(paper._pump)이 "정리"라고 하면 익절 주문을 취소하고 시장가로 팖
"""
import base64
import hashlib
import hmac
import json
import math
import os
import time
import uuid
from datetime import timedelta
from urllib.parse import urlencode

import requests

API = "https://api.bithumb.com"
KEY = os.environ.get("BITHUMB_ACCESS_KEY", "").strip()
SECRET = os.environ.get("BITHUMB_SECRET_KEY", "").strip()
LIVE = os.environ.get("BITHUMB_LIVE", "").strip() == "1" and bool(KEY and SECRET)
AMT = float(os.environ.get("BITHUMB_AMOUNT") or 500000)
MAXPOS = int(os.environ.get("BITHUMB_MAX") or 2)
PROXY = os.environ.get("BITHUMB_PROXY", "").strip()      # Fixie 고정 IP 주소 (빗썸 요청만 이쪽으로)
PX = {"http": PROXY, "https": PROXY} if PROXY else None
TAG = "🤖 빗썸 자동" + ("" if LIVE else "(연습)")


# ───────────── API (JWT HS256 · query_hash SHA512) ─────────────
def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _token(params=None):
    pl = dict(access_key=KEY, nonce=str(uuid.uuid4()), timestamp=int(time.time() * 1000))
    if params:
        pl.update(query_hash=hashlib.sha512(urlencode(params).encode()).hexdigest(), query_hash_alg="SHA512")
    h = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    p = _b64(json.dumps(pl, separators=(",", ":")).encode())
    sig = _b64(hmac.new(SECRET.encode(), f"{h}.{p}".encode(), hashlib.sha256).digest())
    return f"{h}.{p}.{sig}"


def api(method, path, params=None):
    hd = {"Authorization": f"Bearer {_token(params)}"}
    if method == "POST":
        r = requests.post(API + path, json=params, headers=hd, timeout=15, proxies=PX)
    else:
        r = requests.request(method, API + path, params=params, headers=hd, timeout=15, proxies=PX)
    try:
        j = r.json()
    except Exception:
        j = {"raw": r.text[:200]}
    if r.status_code >= 400:
        e = (j.get("error") or {}) if isinstance(j, dict) else {}
        raise RuntimeError(f"{r.status_code} {e.get('name', '')} {e.get('message', '') or j}"[:200])
    return j


def accounts():
    return {a["currency"]: a for a in api("GET", "/v1/accounts")}


def krw():
    return float((accounts().get("KRW") or {}).get("balance") or 0)


def order(market, side, order_type, price=None, volume=None, cid=None):
    p = dict(market=market, side=side, order_type=order_type)
    if price is not None:
        p["price"] = _num(price)
    if volume is not None:
        p["volume"] = _num(volume)
    if cid:
        p["client_order_id"] = cid
    return api("POST", "/v2/orders", p)


def get_order(oid):
    return api("GET", "/v1/order", dict(uuid=oid))


def cancel(oid):
    return api("DELETE", "/v2/order", dict(order_id=oid))


def _num(v):
    s = f"{v:.8f}".rstrip("0").rstrip(".")
    return s or "0"


def tick(price):
    """원화 마켓 호가 단위 (업비트·빗썸 공통 구간 기준) — 지정가는 이 단위로 내림"""
    for lo, t in ((2000000, 1000), (1000000, 500), (500000, 100), (100000, 50), (10000, 10), (1000, 1),
                  (100, 0.1), (10, 0.01), (1, 0.001), (0.1, 0.0001), (0.01, 0.00001), (0, 0.000001)):
        if price >= lo:
            return t
    return 0.000001


def down(price):
    t = tick(price)
    return math.floor(price / t + 1e-9) * t


def _oid(o):
    return o.get("uuid") or o.get("order_id") or o.get("id")


# ───────────── 텔레그램 쪽에서 부르는 부분 ─────────────
def _w(v):
    return f"{round(v):,}"


def on_signal(st, r, buy, now, msgs):
    """급등주 알림을 보낼 때: 자리가 있으면 지정가 매수 (연습이면 주문했을 거라고만)"""
    a = st.setdefault("auto", [])
    aid = f"{r['market']}|{r['time']}"
    if any(x["id"] == aid for x in a):
        return
    live_n = sum(1 for x in a if x["state"] in ("buy", "hold"))
    nm = f"{r.get('name') or r['market']}"
    if live_n >= MAXPOS:
        msgs.append(f"{TAG} · {nm}\n⏸️ 이미 {MAXPOS}개 들고 있어서 이번 후보는 안 사요")
        return
    px = down(buy)
    vol = math.floor(AMT / px * 1e8) / 1e8
    it = dict(id=aid, market=r["market"], name=nm, limit=px, vol=vol, amt=round(px * vol), placed=f"{now:%Y-%m-%d %H:%M}", state="buy")
    try:
        if LIVE:
            if krw() < px * vol * 1.003:
                msgs.append(f"{TAG} · {nm}\n⚠️ 원화가 모자라서 못 사요 (필요 {_w(px * vol)}원)")
                return
            o = order(r["market"], "bid", "limit", px, vol, cid=f"pump-{int(time.time())}")
            it["buyId"] = _oid(o)
        a.append(it)
        msgs.append(f"{TAG} · {nm}\n🛒 지정가 매수 {_num(vol)}개 × {_num(px)}원 (약 {_w(px * vol)}원) · 3시간 안에 안 사지면 취소"
                    + ("" if LIVE else "\n(연습이라 실제 주문은 안 했어요)"))
    except Exception as e:
        msgs.append(f"{TAG} · {nm}\n⚠️ 매수 주문 실패: {e}")


def run(st, now, pres, msgs):
    """매시간: 체결 확인 → 익절 주문 걸기 → 모의 계산이 '정리'라고 하면 팔기"""
    if KEY and SECRET and not st.get("keyOk"):                            # 키 넣고 처음 한 번: 잔고만 읽어서 연결 확인 (주문 X)
        try:
            ip = "?"
            try:
                ip = requests.get("https://api.ipify.org", proxies=PX, timeout=10).text.strip()
            except Exception:
                pass
            msgs.append(f"🔑 빗썸 API 키 연결 확인 완료\n· 원화 잔고 {_w(krw())}원\n· 나가는 IP {ip}" + ("" if PROXY else " (⚠️ 고정 IP 주소 없음)") + "\n· 지금은 " + ("실전 주문 모드" if LIVE else "연습 모드 (실제 주문 안 함)"))
            st["keyOk"] = True
        except Exception as e:
            if not st.get("keyErr"):
                msgs.append(f"🔑 빗썸 API 키 연결 실패: {e}\n(권한·IP 등록·BITHUMB_PROXY를 확인해 주세요)")
                st["keyErr"] = True
    a = st.get("auto", [])
    keep = []
    for it in a:
        try:
            u = pres.get(it["id"]) or {}
            s = u.get("status", "")
            if it["state"] == "buy":
                filled = 0.0
                if LIVE and it.get("buyId"):
                    o = get_order(it["buyId"])
                    filled = float(o.get("executed_volume") or 0)
                    if o.get("state") == "wait" and s == "미체결 취소":       # 3시간 지남 → 남은 주문 취소
                        cancel(it["buyId"])
                    done = o.get("state") in ("done", "cancel") or s not in ("주문 대기", "")
                    if filled <= 0 and done:
                        msgs.append(f"{TAG} · {it['name']}\n✋ 3시간 안에 안 사져서 매수 주문 취소했어요")
                        continue
                    if filled <= 0 or (o.get("state") == "wait" and s in ("주문 대기", "")):
                        keep.append(it)
                        continue
                    if o.get("state") == "wait":
                        cancel(it["buyId"])                              # 일부만 사졌으면 나머지는 취소
                else:
                    if s in ("주문 대기", ""):
                        keep.append(it)
                        continue
                    if s == "미체결 취소":
                        msgs.append(f"{TAG} · {it['name']}\n✋ 3시간 안에 안 사져서 매수 취소 (연습)")
                        continue
                    filled = it["vol"]
                it.update(state="hold", qty=filled, entry=it["limit"])
                tp = down(it["entry"] * 1.15)
                if LIVE:
                    o = order(it["market"], "ask", "limit", tp, filled, cid=f"tp-{int(time.time())}")
                    it["tpId"] = _oid(o)
                msgs.append(f"{TAG} · {it['name']}\n✅ 매수 체결 {_num(filled)}개 × {_num(it['entry'])}원\n"
                            f"🎯 +15% {_num(tp)}원에 익절 지정가 매도 걸어둠 · 손절 -5% · +7% 넘으면 +3% 지키기")
            if it["state"] == "hold":
                if s in ("보유중", "주문 대기", "", "오류", "신호봉을 못 찾음"):
                    if (u.get("peakPct") or 0) >= 7 and not it.get("lockSent"):
                        it["lockSent"] = True
                        msgs.append(f"{TAG} · {it['name']}\n🔒 +7% 넘었어요 → +3% {_num(it['entry'] * 1.03)}원 아래로 오면 팔아요")
                    keep.append(it)
                    continue
                if s.startswith("익절"):
                    if LIVE and it.get("tpId"):
                        o = get_order(it["tpId"])
                        if o.get("state") == "wait":                      # 1시간봉으론 닿았는데 아직 덜 팔렸으면 다음 시간에 다시 확인
                            keep.append(it)
                            continue
                    msgs.append(f"{TAG} · {it['name']}\n🎉 +15% 익절 매도 완료")
                    continue
                if LIVE:                                                  # 그 밖의 정리: 익절 주문 취소 → 남은 수량 시장가 매도
                    if it.get("tpId"):
                        try:
                            cancel(it["tpId"])
                        except Exception:
                            pass
                    coin = it["market"].split("-")[1]
                    bal = float((accounts().get(coin) or {}).get("balance") or 0)
                    q = min(bal, float(it.get("qty") or 0))                 # 봇이 산 수량만 (엉아가 따로 가진 건 안 팜)
                    if q > 0:
                        order(it["market"], "ask", "market", volume=math.floor(q * 1e8) / 1e8)
                msgs.append(f"{TAG} · {it['name']}\n💸 정리 매도 ({s}) · 모의 기준 {u.get('pct', 0):+.2f}%"
                            + ("" if LIVE else "\n(연습이라 실제 주문은 안 했어요)"))
                continue
            keep.append(it)
        except Exception as e:
            msgs.append(f"{TAG} · {it.get('name')}\n⚠️ 처리 중 오류: {e}")
            keep.append(it)
    st["auto"] = keep
