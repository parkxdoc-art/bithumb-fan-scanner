"""빗썸·업비트 급등주 자동매매 (12/20 시작) — EXCHANGE=upbit 이면 업비트

- 연습(기본): 실제 주문은 하지 않고 "이렇게 주문했을 거예요"만 텔레그램으로 보냄
- 실전: GitHub Secrets에 BITHUMB_LIVE=1, BITHUMB_ACCESS_KEY, BITHUMB_SECRET_KEY 가 모두 있을 때만 진짜 주문
  · API 키 권한은 자산조회 · 주문조회 · 주문하기만. 출금하기는 절대 켜지 않음

규칙 (빗썸 급등주 최종본과 같음)
- 알림 뜬 후보를 지정가(종가 -2%)로 빗썸 6시간 · 업비트 3시간 동안 사기 · 한 번 BITHUMB_AMOUNT원(기본 50만) · 동시에 BITHUMB_MAX개(기본 2)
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
from datetime import timedelta, timezone
KST = timezone(timedelta(hours=9))
from urllib.parse import urlencode

import requests

UP = os.environ.get("EXCHANGE", "").lower() == "upbit"
P = "UPBIT_" if UP else "BITHUMB_"
NAME = "업비트" if UP else "빗썸"
API = "https://api.upbit.com" if UP else "https://api.bithumb.com"
KEY = os.environ.get(P + "ACCESS_KEY", "").strip()
SECRET = os.environ.get(P + "SECRET_KEY", "").strip()
LIVE = os.environ.get(P + "LIVE", "").strip() == "1" and bool(KEY and SECRET)
AMT = float(os.environ.get(P + "AMOUNT") or (300000 if UP else 500000))
BIG = float(os.environ.get(P + "AMOUNT_BIG") or (500000 if UP else AMT))   # 업비트 RSI70↑ 강할 때
MAXPOS = int(os.environ.get(P + "MAX") or 2)
PROXY = os.environ.get("BITHUMB_PROXY", "").strip()      # Fixie 고정 IP 주소 (거래소 요청만 이쪽으로, 빗썸·업비트 같이 씀)
if UP and PROXY:   # 업비트는 IP 1개만 등록 가능 → Fixie 주소의 서버 이름을 고정 IP 하나로 바꿔서 그 IP로만 나가게
    from urllib.parse import urlsplit, urlunsplit
    _u = urlsplit(PROXY)
    PROXY = urlunsplit(_u._replace(netloc=_u.netloc.rsplit("@", 1)[0] + "@" + os.environ.get("UPBIT_IP", "52.87.82.133") + ":" + str(_u.port or 80)))
PX = {"http": PROXY, "https": PROXY} if PROXY else None


def _alt_px():
    """12/22: Fixie 서버 하나가 안 될 때 다른 고정 IP 서버로 (빗썸은 두 IP 다 등록돼 있음 · 업비트는 1개라 없음)"""
    if UP or not PROXY:
        return []
    from urllib.parse import urlsplit, urlunsplit
    u = urlsplit(PROXY)
    out = []
    for ip in ("52.87.82.133", "52.5.155.132"):
        p = urlunsplit(u._replace(netloc=u.netloc.rsplit("@", 1)[0] + "@" + ip + ":" + str(u.port or 80)))
        out.append({"http": p, "https": p})
    return out
TAG = f"🤖 {NAME} 자동" + ("" if LIVE else "(연습)")
WAIT_H = 3 if UP else 6     # 12/25 빗썸: 지정가 6시간 유지 (pump.LIVE_WAIT와 같게) · 업비트 3시간
# 사지면 거래소에 미리 걸어둘 익절 지정가: (몇 %, 수량 비율) — 업비트 +10% 절반 · +15% 나머지 / 빗썸 +15% 전부
TPS = [(10, 0.5), (15, 0.5)] if UP else [(15, 1.0)]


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


FX_FILE = "alerts_state_fixie.json"     # 12/22: Fixie(고정 IP) 무료 한 달 500번 — 몇 번 썼는지 세기 (캐시에 같이 저장됨)


def fx_count(add=0):
    from datetime import datetime as _dt
    mon = _dt.now(KST).strftime("%Y-%m")
    try:
        d = json.load(open(FX_FILE))
    except Exception:
        d = {}
    if add and PX:
        d[mon] = int(d.get(mon) or 0) + add
        try:
            json.dump(d, open(FX_FILE, "w"))
        except Exception:
            pass
    return int(d.get(mon) or 0)


def api(method, path, params=None):
    fx_count(1)
    r = None
    for px in [PX] + _alt_px():
        hd = {"Authorization": f"Bearer {_token(params)}"}
        try:
            if method == "POST":
                r = requests.post(API + path, json=params, headers=hd, timeout=15, proxies=px)
            else:
                r = requests.request(method, API + path, params=params, headers=hd, timeout=15, proxies=px)
            break
        except (requests.exceptions.ProxyError, requests.exceptions.ConnectTimeout, requests.exceptions.SSLError) as e:
            # 연결 자체가 안 된 경우만 다른 서버로 (주문이 거래소에 갔는지 모르는 응답 지연은 다시 안 보냄 → 두 번 주문 방지)
            last = e
            print("거래소 연결 실패 → 다른 고정 IP로", type(e).__name__)
    if r is None:
        raise last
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
    p = dict(market=market, side=side)
    p["ord_type" if UP else "order_type"] = order_type
    if price is not None:
        p["price"] = _num(price)
    if volume is not None:
        p["volume"] = _num(volume)
    if cid:
        p["identifier" if UP else "client_order_id"] = cid
    return api("POST", "/v1/orders" if UP else "/v2/orders", p)


def get_order(oid):
    return api("GET", "/v1/order", dict(uuid=oid))


def cancel(oid):
    if UP:
        return api("DELETE", "/v1/order", dict(uuid=oid))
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


def limit_order(market, side, px, vol, cid):
    """지정가 주문 — 호가 단위가 안 맞아 거절되면 더 큰 단위로 내려서 다시 (최대 4번)"""
    t, err = tick(px), None
    for m in (1, 5, 10, 100):
        p2 = math.floor(px / (t * m) + 1e-9) * (t * m)
        if p2 <= 0:
            break
        try:
            return order(market, side, "limit", p2, vol, cid=f"{cid}-{m}"), p2
        except RuntimeError as e:
            err = e
            if not any(k in str(e).lower() for k in ("price", "가격", "단위", "tick", "invalid")):
                raise
    raise err


def _mark_stop(st, it, now):
    """12/25: 봇 코인이 -5% 손절로 팔렸다는 기록 (♻️ 재매수는 실제로 손절된 코인만)"""
    if not it.get("re"):
        st.setdefault("lastStop", {})[it["market"]] = f"{now:%Y-%m-%d %H:%M}"


def cancel_rebuys(st, msgs, why):
    """♻️ 재매수 기다리는 주문 취소 (비트코인 24시간 -2%↓ 등)"""
    keep = []
    for it in st.get("auto", []):
        if it.get("re") and it.get("state") == "buy":
            try:
                if LIVE and it.get("buyId"):
                    o = get_order(it["buyId"])
                    if float(o.get("executed_volume") or 0) > 0:     # 조금이라도 사졌으면 그대로 두고 평소처럼 관리
                        keep.append(it)
                        continue
                    if o.get("state") == "wait":
                        cancel(it["buyId"])
                msgs.append(f"{TAG} · ♻️ {it['name']}\n✋ {why} → 재매수 주문 취소했어요")
                continue
            except Exception as e:
                msgs.append(f"{TAG} · ♻️ {it['name']}\n⚠️ 재매수 주문 취소 실패 (다음 시간에 다시): {e}")
        keep.append(it)
    st["auto"] = keep


def on_signal(st, r, buy, now, msgs, big=False, pp=None):
    """급등주 알림을 보낼 때: 자리가 있으면 지정가 매수 (연습이면 주문했을 거라고만)
    12/25: pp['re'] = ♻️ 손절 뒤 재매수 (빗썸 · 봇이 실제로 손절한 코인만 · 그 코인을 지금 안 들고 있을 때만)"""
    if st.get("halt"):            # 1/1 안전장치 작동 중 → 새로 안 삼 (들고 있는 건 그대로 관리)
        return
    a = st.setdefault("auto", [])
    aid = f"{r['market']}|{r['time']}" + ("|re" if pp and pp.get("re") else "")
    if any(x["id"] == aid for x in a):
        return
    re_ = bool(pp and pp.get("re"))
    bear = bool(pp and pp.get("bear"))
    if re_ and bear:
        return                                         # 12/31 🐻 하락장 모드에선 손절 뒤 재매수 안 함 (백테스트 그대로)
    if re_:
        from datetime import datetime as _dt
        ls = (st.get("lastStop") or {}).get(r["market"])
        if UP or not ls or now - _dt.strptime(ls, "%Y-%m-%d %H:%M") > timedelta(hours=8):
            return                                     # 봇이 손절한 기록이 없으면(모의만 손절) 재매수 안 함
        if any(x["market"] == r["market"] and x["state"] in ("buy", "hold") for x in a):
            return
    nm = f"{r.get('name') or r['market']}"
    for key, lab in (("dayauto", "단타"), ("tlauto", "추세선"), ("swauto", "스윙")):   # 12/28: 다른 봇이 사려고 걸어둔 코인도 안 삼
        if any(x.get("market") == r["market"] and x.get("state") in ("buy", "hold") for x in st.get(key, [])):
            msgs.append(f"{TAG} · {nm}\n⏭️ {lab} 자동매매가 같은 코인을 관리 중이라 안 사요")
            return
    live_n = sum(1 for x in a if x["state"] in ("buy", "hold"))
    if live_n >= MAXPOS:
        msgs.append(f"{TAG} · {nm}\n⏸️ 이미 {MAXPOS}개 들고 있어서 이번 후보는 안 사요")
        return
    px = down(buy)
    amt = BIG if big else AMT
    if bear:
        amt = amt / 2                                  # 12/31 🐻 처음엔 반만 · 사지면 -3%에 나머지 반
    vol = math.floor(amt / px * 1e8) / 1e8
    it = dict(id=aid, market=r["market"], name=nm, limit=px, vol=vol, amt=round(px * vol), placed=f"{now:%Y-%m-%d %H:%M}", state="buy")
    if bear:
        it.update(bear=True, split=float(pp.get("split") or 3), half2=amt, lockAt=float(pp.get("lockAt") or 5), lockPct=float(pp.get("lockPct") or 2))
    if re_:
        it["re"] = True
    if pp:
        it["pp"] = dict(pp)       # 모의 계산 기록이 지워져도 이걸로 다시 계산 (손절 놓치지 않게)
    try:
        if LIVE:
            acc = accounts()
            mine = acc.get(r["market"].split("-")[1]) or {}
            have = (float(mine.get("balance") or 0) + float(mine.get("locked") or 0)) * px
            if have >= 5000 and not any(x["market"] == r["market"] and x["state"] in ("buy", "hold") for x in a):
                # 12/22: 엉아가 이미 가진 코인은 봇이 안 삼 (봇 코인과 섞이지 않게)
                msgs.append(f"{TAG} · {nm}\n⏭️ 엉아가 이미 가진 코인(약 {_w(have)}원어치)이라 자동매매는 안 사요")
                return
            if float((acc.get("KRW") or {}).get("balance") or 0) < px * vol * 1.003:
                msgs.append(f"{TAG} · {nm}\n⚠️ 원화가 모자라서 못 사요 (필요 {_w(px * vol)}원)")
                return
            o, p2 = limit_order(r["market"], "bid", px, vol, f"pump-{int(time.time())}")
            it["buyId"] = _oid(o)
            st["seenBuy"] = (st.get("seenBuy") or [])[-200:] + [it["buyId"]]
            it["limit"] = p2
        a.append(it)
        msgs.append(f"{TAG} · {'♻️ 재매수 · ' if re_ else ''}{nm}\n🛒 지정가 매수 {_num(vol)}개 × {_num(px)}원 (약 {_w(px * vol)}원) · {WAIT_H}시간 안에 안 사지면 취소"
                    + (" · 손절가보다 더 빠진 자리 (처음 산 값 -10%) · 사지면 손절 -5% · 🔒 +7%→+3% · 익절 +15% 그대로" if re_ else "")
                    + (" · 💪 강해서 크게" if big and BIG != AMT else "")
                    + (f"\n🐻 하락장 모드: 반만 샀어요 · 사지면 -{it['split']:g}%에 나머지 반 주문 · 손절 평균 -5% · 🔒 +{it['lockAt']:g}%→+{it['lockPct']:g}%" if bear else "")
                    + ("" if LIVE else "\n(연습이라 실제 주문은 안 했어요)"))
    except Exception as e:
        msgs.append(f"{TAG} · {nm}\n⚠️ 매수 주문 실패: {e}")


def run(st, now, pres, msgs, quick=False):
    """매시간: 체결 확인 → 익절 주문 걸기 → 모의 계산이 '정리'라고 하면 팔기
    quick=True (정각 사이 1분 확인에서): 살 주문의 체결만 확인 → 사졌으면 바로 익절 주문 걸고 손절 지켜보기 시작"""
    if not quick and KEY and SECRET and not st.get("keyOk"):                            # 키 넣고 처음 한 번: 잔고만 읽어서 연결 확인 (주문 X)
        try:
            ip = "?"
            try:
                ip = requests.get("https://api.ipify.org", proxies=PX, timeout=10).text.strip()
            except Exception:
                pass
            msgs.append(f"🔑 {NAME} API 키 연결 확인 완료\n· 원화 잔고 {_w(krw())}원\n· 나가는 IP {ip}" + ("" if PROXY else " (⚠️ 고정 IP 주소 없음)") + "\n· 지금은 " + ("실전 주문 모드" if LIVE else "연습 모드 (실제 주문 안 함)"))
            st["keyOk"] = True
        except Exception as e:
            if not st.get("keyErr"):
                msgs.append(f"🔑 {NAME} API 키 연결 실패: {e}\n(권한·IP 등록·BITHUMB_PROXY를 확인해 주세요)")
                st["keyErr"] = True
    a = st.get("auto", [])
    miss = [it["pp"] for it in a if it.get("pp") and it["id"] not in pres] if not quick else []
    if miss:                       # 12/22: 모의 기록이 없어진 자리도 직접 계산 (손절·정리 놓치지 않게)
        try:
            import paper
            for u in paper.check(miss).get("results", []):
                pres[u["id"]] = u
        except Exception as e:
            print("자동매매 모의 계산 실패", e)
    keep = []
    for it in a:
        if quick and (it["state"] != "buy" or it["id"] not in pres):
            keep.append(it)
            continue
        try:
            u = pres.get(it["id"]) or {}
            s = u.get("status", "")
            if it["state"] == "buy":
                filled = 0.0
                if LIVE and it.get("buyId"):
                    o = get_order(it["buyId"])
                    filled = float(o.get("executed_volume") or 0)
                    from datetime import datetime as _dt
                    old = now - _dt.strptime(it["placed"], "%Y-%m-%d %H:%M") >= timedelta(hours=WAIT_H - 1, minutes=50)
                    wait = o.get("state") == "wait"
                    if filled <= 0:
                        if wait and not old and s != "미체결 취소":     # 아직 지정가 시간 안 지남 → 계속 기다림
                            keep.append(it)
                            continue
                        if wait:
                            cancel(it["buyId"])                          # 시간 지남 → 주문 취소 (거래소에 남겨두지 않음)
                        msgs.append(f"{TAG} · {it['name']}\n✋ {WAIT_H}시간 안에 안 사져서 매수 주문 취소했어요")
                        continue
                    if wait and not old and s in ("주문 대기", ""):       # 일부만 사졌고 아직 시간 남음 → 더 기다림
                        keep.append(it)
                        continue
                    if wait:
                        cancel(it["buyId"])                              # 일부만 사졌으면 나머지는 취소
                        time.sleep(1)
                        o = get_order(it["buyId"])
                        filled = float(o.get("executed_volume") or filled)
                    # 12/22: 실제 평균 체결가 (지정가보다 싸게 사졌으면 손절·익절선도 그 값 기준) — 이상하면 지정가 그대로
                    try:
                        funds = float(o.get("executed_funds") or 0) or sum(float(t.get("funds") or 0) for t in o.get("trades") or [])
                        avg = funds / filled if funds and filled else 0
                        if it["limit"] * 0.9 <= avg <= it["limit"] * 1.0001:
                            it["avg"] = avg
                    except Exception:
                        pass
                else:
                    if s in ("주문 대기", ""):
                        keep.append(it)
                        continue
                    if s == "미체결 취소":
                        msgs.append(f"{TAG} · {it['name']}\n✋ {WAIT_H}시간 안에 안 사져서 매수 취소 (연습)")
                        continue
                    filled = it["vol"]
                if LIVE and filled * it["limit"] < 5500:       # 5천 원 밑으로 조금만 사지면 거래소 최소 주문이 안 돼서 팔 수가 없음
                    msgs.append(f"{TAG} · {it['name']}\n⚠️ 아주 조금만 사졌어요 ({_num(filled)}개 · 약 {_w(filled * it['limit'])}원) → 최소 주문(5천 원)보다 작아서 자동매매에서 뺐어요. 앱에서 직접 정리해 주세요")
                    continue
                it.update(state="hold", qty=filled, entry=it.get("avg") or it["limit"], tps=[], filledAt=f"{now:%Y-%m-%d %H:%M}")
                if s == "미체결 취소" or not it.get("pp"):
                    it["nopaper"] = True      # 모의 계산은 안 샀다고 봄 → 정리는 1분 확인이 직접 (손절·지키기·12시간·3일)
                left, lines = filled, []
                for n, (pct, frac) in enumerate(TPS):
                    q = left if n == len(TPS) - 1 else math.floor(filled * frac * 1e8) / 1e8
                    left -= q
                    px = down(it["entry"] * (1 + pct / 100))
                    oid = None
                    if LIVE:
                        try:
                            o, px = limit_order(it["market"], "ask", px, q, f"tp{pct}-{int(time.time())}")
                            oid = _oid(o)
                        except Exception as e:                       # 익절 주문이 실패해도 모의 계산으로 팔 때 시장가로 정리됨
                            msgs.append(f"{TAG} · {it['name']}\n⚠️ 익절 지정가 주문 실패 ({e}) → 익절가 닿으면 시장가로 팔게요")
                    it["tps"].append(dict(pct=pct, px=px, q=q, id=oid))
                    lines.append(f"+{pct}% {_num(px)}원에 {_num(q)}개")
                b2 = _place_b2(it, st, msgs) if it.get("bear") else ""
                msgs.append(f"{TAG} · {it['name']}\n✅ 매수 체결 {_num(filled)}개 × {_num(it['entry'])}원\n"
                            f"🎯 익절 지정가 매도 걸어둠: " + " · ".join(lines) + "\n"
                            + (b2 if it.get("bear") else "손절 -5% · +10% 절반 팔린 뒤엔 산 가격 아래로 오면 정리" if UP else "손절 -5% · +7% 넘으면 +3% 지키기"))
            if it["state"] == "hold":
                if it.get("nopaper"):          # 12/22: 실제로는 사졌는데 모의는 '안 사짐' → 바로 팔지 말고 1분 확인이 규칙대로 관리
                    keep.append(it)
                    continue
                if u.get("peakPct") is not None:
                    it["pk"] = max(float(it.get("pk") or 0), float(u["peakPct"]))
                it["perr"] = int(it.get("perr") or 0) + 1 if s in ("오류", "", "신호봉을 못 찾음") else 0
                if it["perr"] == 3:
                    msgs.append(f"⚠️ {TAG} · {it['name']}\n3시간째 1시간봉 계산이 안 돼요 → 힘없음·비트 급락·3일 정리를 못 하고 있어요 "
                                f"(손절 -5%·+3% 지키기는 1분 확인으로 계속 지켜요). 앱에서 한 번 확인해 주세요")
                if s in ("보유중", "주문 대기", "", "오류", "신호봉을 못 찾음"):
                    la, lp_ = (float(it.get("lockAt") or 5), float(it.get("lockPct") or 2)) if it.get("bear") else (7, 3)
                    if not UP and (u.get("peakPct") or 0) >= la and not it.get("lockSent"):
                        it["lockSent"] = True
                        msgs.append(f"{TAG} · {it['name']}\n🔒 +{la:g}% 넘었어요 → +{lp_:g}% {_num(it['entry'] * (1 + lp_ / 100))}원 아래로 오면 팔아요")
                    if UP and u.get("halfDone") and not it.get("halfSent"):
                        it["halfSent"] = True
                        msgs.append(f"{TAG} · {it['name']}\n✂️ +10% 절반 익절 · 나머지는 산 가격 {_num(it['entry'])}원 아래로 오면 정리")
                    keep.append(it)
                    continue
                sold = 0.0
                if LIVE:
                    waiting = False
                    for t in it.get("tps", []):
                        if not t.get("id"):
                            continue
                        o = get_order(t["id"])
                        sold += float(o.get("executed_volume") or 0)
                        if o.get("state") == "wait":
                            waiting = True
                    if s.startswith("익절") and waiting and not it.get("tpWait"):   # 1시간봉으론 닿았는데 아직 덜 팔렸으면 한 시간만 더 기다림
                        it["tpWait"] = True
                        msgs.append(f"{TAG} · {it['name']}\n⏳ 익절가에 닿았는데 아직 다 안 팔렸어요 → 한 시간 더 기다리고, 그래도 남으면 시장가로 정리해요")
                        keep.append(it)
                        continue
                if s.startswith("익절") and (not LIVE or sold >= float(it.get("qty") or 0) * 0.999):
                    msgs.append(f"{TAG} · {it['name']}\n🎉 +15% 익절 매도 완료 · 모의 기준 {u.get('pct', 0):+.2f}%")
                    continue
                info = ""
                if LIVE:                                                  # 그 밖의 정리: 익절 주문 취소 → 봇 수량만 시장가 매도 → 팔렸는지 확인
                    try:
                        done, q, info = close_pos(it, u.get("last"), why=s)
                    except Exception as ex:
                        done, q, info = False, 0, str(ex)[:120]
                    if not done:
                        _fail(it, msgs, info)
                        keep.append(it)
                        continue
                if s.startswith("손절"):
                    _mark_stop(st, it, now)
                msgs.append(f"{TAG} · {it['name']}\n💸 정리 매도 ({s}) · 모의 기준 {u.get('pct', 0):+.2f}%"
                            + (f" · {info}" if LIVE else "\n(연습이라 실제 주문은 안 했어요)"))
                continue
            keep.append(it)
        except Exception as e:
            msgs.append(f"{TAG} · {it.get('name')}\n⚠️ 처리 중 오류: {e}")
            keep.append(it)
    st["auto"] = keep


# ───────────── 들고 있으면 1분마다 손절·지키는 선 확인 (12/22) ─────────────
def _prices(markets):
    u = "https://api.upbit.com/v1/ticker" if UP else "https://api.bithumb.com/v1/ticker"
    try:
        r = requests.get(u, params=dict(markets=",".join(markets)), timeout=10).json()
        return {x["market"]: float(x["trade_price"]) for x in r}
    except Exception:
        out = {}                # 한 코인이 거래 정지 등으로 오류면 나머지라도 따로따로
        for m in markets:
            try:
                out[m] = float(requests.get(u, params=dict(markets=m), timeout=10).json()[0]["trade_price"])
            except Exception:
                pass
        if not out:
            raise
        return out


def close_pos(it, price=None, line=None, why=""):
    """12/22 손절 안전장치: 남은 익절 주문 취소 → 묶였던 코인이 풀릴 때까지 기다림 → 봇 수량만 시장가 매도 → 실제로 팔렸는지 확인.
    돌려줌: (끝났는지, 이번에 판 수량, 설명). 끝나지 않았으면 다음 확인 때 다시 시도."""
    _b2_settle(it, None, stop_rest=True)        # 12/31 🐻 나머지 반 매수 주문 취소 (사진 만큼은 같이 팜)
    sold, pre_cancel = 0.0, False
    for t in it.get("tps", []):
        if not t.get("id") or t.get("gone"):
            continue
        try:
            o = get_order(t["id"])
        except RuntimeError as e:
            if "404" in str(e) or "not_found" in str(e).lower():   # 거래소에 없는 주문 = 이미 끝난 것
                t["gone"] = True
                t["done"] = True
                continue
            raise
        if o.get("state") == "cancel" and not it.get("closing") and not it.get("soldMkt") and not t.get("byBot"):
            pre_cancel = True          # 봇이 취소한 적 없는데 이미 취소돼 있음 = 예전 기록 (이미 정리한 자리) 또는 앱에서 직접 취소
        if o.get("state") == "wait":
            cancel(t["id"])
            t["byBot"] = True
            for _ in range(5):
                time.sleep(1)
                o = get_order(t["id"])
                if o.get("state") != "wait":
                    break
        sold += float(o.get("executed_volume") or 0)
        t["done"] = o.get("state") != "wait"
    if any(t.get("id") and not t.get("done") and not t.get("gone") for t in it.get("tps", [])):
        return False, 0.0, "익절 주문이 아직 안 취소됐어요"
    if pre_cancel:
        # 엉아가 따로 가진 같은 코인을 봇 것으로 알고 팔지 않게: 정리는 하지 않고 목록에서만 뺌
        return True, 0.0, "익절 주문이 이미 취소돼 있어서 (이미 정리됐거나 앱에서 직접 취소) 봇 목록에서만 뺐어요 — 남은 코인이 있으면 앱에서 확인해 주세요"
    need = float(it.get("qty") or 0) - sold - float(it.get("soldMkt") or 0)
    px = price or float(it.get("entry") or 0)
    if need <= 0 or need * px < 5000:                       # 남은 게 없거나 최소 주문(5천 원)보다 작음
        return True, 0.0, "남은 수량 없음" if need <= 1e-8 else f"남은 {_num(need)}개는 5천 원 미만이라 그대로 둠"
    coin = it["market"].split("-")[1]
    bal = 0.0
    for _ in range(6):                                      # 취소한 주문에 묶였던 코인이 풀릴 때까지 (최대 6초)
        bal = float((accounts().get(coin) or {}).get("balance") or 0)
        if bal >= need * 0.999:
            break
        time.sleep(1)
    q = math.floor(min(bal, need) * 1e8) / 1e8
    if q <= 0 or q * px < 5000:
        if it.get("sellFail"):                             # 한 번 실패한 뒤 잔고가 없어졌으면 = 앱에서 직접 판 것
            return True, 0.0, "거래소에 남은 코인이 없어서 (직접 정리하신 걸로 보고) 끝냈어요"
        return False, 0.0, f"팔 수 있는 잔고가 없어요 (거래소 잔고 {_num(bal)}개)"
    try:
        tag = _cidtag(it, price, line) + _why_code(why)
        o = order(it["market"], "ask", "market", volume=q, cid=f"cut-{int(time.time())}{tag}")
    except RuntimeError as e:
        # 12/22: 시장가가 거절되면(자는 새벽에도) 사람 없이 바로 '지금가 -3%' → '-10%' 지정가로 (낮게 걸면 그 자리에서 사는 호가에 팔림)
        o = None
        for k in (0.97, 0.90):
            try:
                o, _p = limit_order(it["market"], "ask", down(px * k), q, f"cut{int(k * 100)}-{int(time.time())}{tag}")
                break
            except Exception:
                pass
        if o is None:
            raise e
    ex = 0.0
    for _ in range(5):
        time.sleep(1)
        d = get_order(_oid(o))
        ex = float(d.get("executed_volume") or 0)
        if d.get("state") in ("done", "cancel") or ex >= q * 0.999:
            break
    it["soldMkt"] = float(it.get("soldMkt") or 0) + ex
    left = need - ex
    if left * px >= 5000:
        return False, ex, f"{_num(ex)}개만 팔리고 {_num(left)}개 남음"
    return True, ex, f"{_num(ex)}개 매도 완료"


def _why_code(why):
    """1/1: 왜 팔았는지를 주문 이름 끝에 한 글자로 (대시보드가 '손절'만 찍던 것 고침)"""
    w = str(why or "")
    for k, code in (("바꿔 타기", "v"), ("지키기", "k"), ("비트", "b"), ("힘없", "w"), ("본전", "e"), ("손절", "s"), ("일 지나", "t"), ("시간", "t"), ("지표", "f")):
        if k in w:
            return f"-R{code}"
    return "-Rx" if w else ""


def _cidtag(it, price, line):
    """12/30 실전 vs 백테스트 비교: 팔기로 한 선(L)과 그때 가격(P)을 산 값 대비 만분율로 주문 이름에 남김 (금액은 안 남김)"""
    try:
        e = float(it.get("entry") or 0)
        if not e or not price:
            return ""
        ln = line if line and line < price * 1.5 else (it.get("_ln") or price)
        return f"-L{round(ln / e * 10000)}-P{round(price / e * 10000)}"
    except Exception:
        return ""


def _place_b2(it, st, msgs):
    """12/31 🐻 하락장 모드: 처음 반이 사지면 산 값 -split%에 나머지 반 지정가 매수 (이름 pump-b2- · 대시보드·재확인이 봇 주문으로 앎)"""
    e = float(it["entry"])
    p2 = down(e * (1 - float(it.get("split") or 3) / 100))
    it["p2"] = p2
    stop = (e + p2) / 2 * 0.95
    note = f"🐻 나머지 반: {_num(p2)}원(-{it.get('split', 3):g}%)에 지정가 매수 걸어둠 · 손절 {_num(stop)}원 (두 번 산 평균 -5%) · 🔒 +{it.get('lockAt', 5):g}% 넘으면 +{it.get('lockPct', 2):g}% 지키기"
    if not LIVE:
        return note + " (연습)"
    try:
        vol = math.floor(float(it.get("half2") or it.get("amt") or 0) / p2 * 1e8) / 1e8
        if float((accounts().get("KRW") or {}).get("balance") or 0) < p2 * vol * 1.003:
            it["p2"] = None
            return f"🐻 원화가 모자라서 나머지 반 주문은 못 걸었어요 → 반만 들고 손절 -5% · 🔒 +{it.get('lockAt', 5):g}%→+{it.get('lockPct', 2):g}%"
        o, px2 = limit_order(it["market"], "bid", p2, vol, f"pump-b2-{int(time.time())}")
        it.update(b2Id=_oid(o), p2=px2, b2Got=0.0)
        st["seenBuy"] = (st.get("seenBuy") or [])[-200:] + [it["b2Id"]]
        return note
    except Exception as ex:
        it["p2"] = None
        return f"🐻 ⚠️ 나머지 반 주문 실패 ({str(ex)[:60]}) → 반만 들고 손절 -5%"


def _b2_settle(it, msgs, stop_rest=False):
    """나머지 반 주문 확인: 사진 만큼 수량·평균값 반영 · stop_rest면 남은 주문 취소 (정리·지키기 들어갈 때) · 다 끝나면 b2 끝"""
    if not it.get("b2Id"):
        return False
    o = get_order(it["b2Id"])
    if stop_rest and o.get("state") == "wait":
        cancel(it["b2Id"])
        for _ in range(5):
            time.sleep(1)
            o = get_order(it["b2Id"])
            if o.get("state") != "wait":
                break
    ex = float(o.get("executed_volume") or 0)
    new = ex - float(it.get("b2Got") or 0)
    if new > 0:
        try:
            funds = float(o.get("executed_funds") or 0) or sum(float(x.get("funds") or 0) for x in o.get("trades") or [])
            a2 = funds / ex if funds and ex else float(it["p2"])
        except Exception:
            a2 = float(it["p2"])
        q1 = float(it.get("qty") or 0)
        e1 = float(it.get("e1") or it["entry"])
        it.setdefault("e1", e1)
        it["qty"] = q1 + new
        it["entry"] = (e1 * (q1 - float(it.get("b2Got") or 0)) + a2 * ex) / it["qty"]
        it["b2Got"] = ex
    if o.get("state") != "wait":
        it["b2Id"] = None
        it["b2Done"] = ex > 0
    return new > 0


def _reset_tp(it, msgs):
    """나머지 반이 사진 뒤: 익절 주문을 다시 (평균값 +15% · 전체 수량)"""
    sold = 0.0
    for t in it.get("tps", []):
        if not t.get("id") or t.get("gone") or t.get("done"):
            continue
        o = get_order(t["id"])
        if o.get("state") == "wait":
            cancel(t["id"])
            t["byBot"] = True
            for _ in range(5):
                time.sleep(1)
                o = get_order(t["id"])
                if o.get("state") != "wait":
                    break
        sold += float(o.get("executed_volume") or 0)
        t["done"] = o.get("state") != "wait"
    q = math.floor((float(it["qty"]) - sold - float(it.get("soldMkt") or 0)) * 1e8) / 1e8
    px = down(float(it["entry"]) * (1 + TPS[-1][0] / 100))
    for _ in range(6):
        if float((accounts().get(it["market"].split("-")[1]) or {}).get("balance") or 0) >= q * 0.999:
            break
        time.sleep(1)
    o, px = limit_order(it["market"], "ask", px, q, f"tp{TPS[-1][0]}-{int(time.time())}")
    it["tps"].append(dict(pct=TPS[-1][0], px=px, q=q, id=_oid(o)))
    return px, q


def _place_lock(it, lp):
    """12/29 엉아: +7% 찍고 내려오면 +3% 가격에 지정가 매도를 미리 걸어둠 (시장가로 팔다 아래로 밀리는 것 막기)
    익절(+15%) 지정가를 먼저 취소 → 코인이 풀리면 → 남은 봇 수량을 +3% 지정가로 · 이 주문도 tps에 넣어서 close_pos가 취소·계산하게"""
    _b2_settle(it, None, stop_rest=True)        # 12/31 🐻 나머지 반 주문이 남아 있으면 취소 (사진 만큼은 수량에 넣음)
    sold = 0.0
    for t in it.get("tps", []):
        if not t.get("id") or t.get("gone"):
            continue
        o = get_order(t["id"])
        if o.get("state") == "wait":
            cancel(t["id"])
            t["byBot"] = True
            for _ in range(5):
                time.sleep(1)
                o = get_order(t["id"])
                if o.get("state") != "wait":
                    break
        sold += float(o.get("executed_volume") or 0)
        t["done"] = o.get("state") != "wait"
    need = float(it.get("qty") or 0) - sold - float(it.get("soldMkt") or 0)
    if need * lp < 5000:
        return False
    coin = it["market"].split("-")[1]
    bal = 0.0
    for _ in range(6):
        bal = float((accounts().get(coin) or {}).get("balance") or 0)
        if bal >= need * 0.999:
            break
        time.sleep(1)
    q = math.floor(min(bal, need) * 1e8) / 1e8
    if q * lp < 5000:
        return False
    tk = tick(lp)
    o, p2 = limit_order(it["market"], "ask", math.ceil(lp / tk - 1e-9) * tk, q, f"lock-{int(time.time())}")
    it.setdefault("tps", []).append(dict(pct=3, px=p2, q=q, id=_oid(o), lock=True))
    it.update(lockId=_oid(o), lockPx=p2, lockQ=q)
    return True


def _lock_floor(it, p, e, now, msgs, lp=None, trig=None, tag=None, label="+3% 지키기"):
    """돌려줌: (keep 그대로 둠 / done 지정가로 다 팔림 / market 시장가로 정리해야 함, 판 평균값)
    12/29: 급등주 +3% · 추세선 +2% · 스윙 본절·최고가 -15% 선에서 같이 씀 (lp=지정가로 팔 값, trig=이 값까지 내려오면 지정가를 걺)"""
    from datetime import datetime as _dt
    lp = lp or e * 1.03
    trig = trig or e * 1.04
    tag = tag or TAG
    if not it.get("lockId"):
        if p > trig:                     # 아직 위 → 1분(가까우면 10초)마다 지켜보기만
            return "keep", None
        if p < lp:                       # 12/29 엉아: 이미 지키는 선 아래로 훅 빠졌으면 기다리지 않고 바로 시장가
            return "market", None
        try:
            if not _place_lock(it, lp):
                return "market", None
        except Exception as ex:
            msgs.append(f"{tag} · {it['name']}\n⚠️ {label} 지정가 매도를 못 걸어서 시장가로 정리해요 ({str(ex)[:80]})")
            return "market", None
        it["lockAt"] = it["lockChk"] = f"{now:%Y-%m-%d %H:%M:%S}"
        msgs.append(f"{tag} · {it['name']}\n🔒 {label}: {_num(it['lockPx'])}원에 지정가 매도를 걸었어요 "
                    f"(지금 {_num(p)}원 · 그 아래로 빠지면 바로 시장가로 정리)")
        return "keep", None
    t0 = _dt.strptime(it["lockAt"], "%Y-%m-%d %H:%M:%S")
    tc = _dt.strptime(it.get("lockChk") or it["lockAt"], "%Y-%m-%d %H:%M:%S")
    fall = p < lp or now - t0 >= timedelta(minutes=10)     # 12/29 엉아: +3% 아래로 빠지면 바로 시장가 (급등주는 훅 빠짐)
    if not fall and now - tc < timedelta(seconds=20):
        return "keep", None
    it["lockChk"] = f"{now:%Y-%m-%d %H:%M:%S}"
    o = get_order(it["lockId"])
    ex = float(o.get("executed_volume") or 0)
    if o.get("state") == "done" or ex >= float(it["lockQ"]) * 0.999:
        try:
            funds = float(o.get("executed_funds") or 0) or sum(float(x.get("funds") or 0) for x in o.get("trades") or [])
            avg = funds / ex if funds and ex else float(it["lockPx"])
        except Exception:
            avg = float(it["lockPx"])
        msgs.append(f"{tag} · {it['name']}\n💸 정리 매도 ({label} · 지정가) · {_num(ex)}개 × 평균 {_num(avg)}원 = 산 값 대비 {(avg / e - 1) * 100:+.2f}%")
        return "done", avg
    return ("market" if fall else "keep"), None


def _fail(it, msgs, why):
    """정리 매도 실패: 처음·3번째·이후 30번마다 알림 (1분마다 같은 알림이 쏟아지지 않게)"""
    it["sellFail"] = int(it.get("sellFail") or 0) + 1
    it["closing"] = True        # 이제부터는 가격과 상관없이 1분마다 다시 팔기 시도
    n = it["sellFail"]
    if n == 1:
        msgs.append(f"{TAG} · {it['name']}\n⚠️ 정리 매도가 안 됐어요: {why}\n→ 1분마다 다시 시도해요")
    elif n == 3 or n % 30 == 0:
        msgs.append(f"🚨 {TAG} · {it['name']}\n정리 매도가 {n}번째 안 되고 있어요: {why}\n"
                    f"👉 빗썸 앱에서 이 코인 미체결 주문을 취소하고 <b>직접 시장가로 팔아 주세요</b> (팔면 봇은 남은 게 없는 걸 보고 알아서 끝내요)")


def _touched(it, now):
    """12/30: 지금 가격이 지정가보다 위로 올라가 있어도, 지난 확인 뒤 1분봉 저가가 지정가에 닿았으면 체결됐을 수 있음
    (예전엔 지금 가격만 봐서, 사지고 바로 오르면 다음 정각까지 익절·손절이 비었음) · 공개 시세라 Fixie 안 씀"""
    try:
        r = requests.get(("https://api.upbit.com" if UP else "https://api.bithumb.com") + "/v1/candles/minutes/1",
                         params=dict(market=it["market"], count=15), timeout=8).json()
        since = it.get("bchk") or it.get("placed") or ""
        lim = float(it["limit"])
        for c in r:
            t = str(c.get("candle_date_time_kst", ""))[:16].replace("T", " ")
            if (not since or t >= since[:16]) and float(c["low_price"]) <= lim * 1.001:
                return True
    except Exception:
        return True        # 확인이 안 되면 그냥 주문 상태를 봄 (5분에 한 번)
    return False


def guard(st, msgs, price_fn=None):
    """정각 사이 (들고 있으면 1분마다): 들고 있는 코인 지금 가격이 손절선(-5%)·지키는 선 아래면 바로 정리.
    매수·익절 주문·그 밖의 정리(힘없음·비트 급락·지표·3일)는 그대로 매시간 1시간봉으로 판단.
    시세는 공개 시세라 Fixie를 안 씀 (팔 때만 씀)"""
    from datetime import datetime as _dt
    now = _dt.now(KST).replace(tzinfo=None)
    act = [it for it in st.get("auto", []) if it.get("state") in ("hold", "buy")]
    if not act:
        return
    px = (price_fn or _prices)(sorted({it["market"] for it in act}))
    # 12/22: 살 주문이 정각 사이에 사지면 다음 정각까지 손절·익절이 비어 있었음
    # → 지금 가격이 지정가 근처(이하)면 5분마다 체결 확인, 사졌으면 바로 익절 주문 걸고 손절 지켜보기 시작
    chk = {}
    for it in st.get("auto", []):
        p = px.get(it["market"])
        if it.get("state") == "buy" and LIVE and it.get("buyId") and p and (p <= float(it["limit"]) * 1.003 or _touched(it, now)):
            last = it.get("bchk") or ""
            if not last or now - _dt.strptime(last, "%Y-%m-%d %H:%M") >= timedelta(minutes=5):
                it["bchk"] = f"{now:%Y-%m-%d %H:%M}"
                chk[it["id"]] = {"status": "주문 대기"}
    if chk:
        run(st, now, chk, msgs, quick=True)
    if any(it.get("state") == "hold" and it["market"] not in px for it in st.get("auto", [])):
        px.update((price_fn or _prices)(sorted({it["market"] for it in st.get("auto", []) if it.get("state") == "hold"})))
    keep = []
    for it in st.get("auto", []):
        p = px.get(it["market"]) if it.get("state") == "hold" else None
        if not p:
            keep.append(it)
            continue
        e = float(it["entry"])
        it["peakPx"] = max(float(it.get("peakPx") or e), p, e * (1 + float(it.get("pk") or 0) / 100))
        # 12/31 🐻 하락장 모드: 나머지 반 주문 확인 (가격이 닿았을 때 · 아니면 10분에 한 번)
        if LIVE and it.get("b2Id"):
            last = it.get("b2chk") or ""
            if p <= float(it.get("p2") or 0) * 1.003 or not last or now - _dt.strptime(last, "%Y-%m-%d %H:%M") >= timedelta(minutes=10):
                it["b2chk"] = f"{now:%Y-%m-%d %H:%M}"
                try:
                    if _b2_settle(it, msgs):
                        e = float(it["entry"])
                        tpx, tq = _reset_tp(it, msgs)
                        msgs.append(f"{TAG} · {it['name']}\n🐻 나머지 반도 사졌어요 → 모두 {_num(it['qty'])}개 · 평균 {_num(e)}원\n"
                                    f"🎯 익절 {_num(tpx)}원(+15%)에 {_num(tq)}개 다시 걸어둠 · 손절 {_num(e * 0.95)}원 (평균 -5%)")
                except Exception as ex:
                    msgs.append(f"{TAG} · {it['name']}\n⚠️ 나머지 반 확인 중 오류 (다음에 다시): {str(ex)[:80]}")
        lk_at, lk_p = (float(it.get("lockAt") or 5), float(it.get("lockPct") or 2)) if it.get("bear") else (7.0, 3.0)
        line, why = e * 0.95, "손절 -5%"
        if it.get("bear") and it.get("p2") and not it.get("b2Done") and (it.get("b2Id") or not LIVE):
            line = (e + float(it["p2"])) / 2 * 0.95        # 나머지 반이 아직이면: 두 번 산 평균 -5% 자리
        if not UP and it["peakPx"] >= e * (1 + lk_at / 100):
            line, why = e * (1 + lk_p / 100), f"+{lk_p:g}% 지키기"
        if UP and (it.get("halfSent") or it["peakPx"] >= e * 1.10):
            line, why = e, "본전 지키기"
        if it.get("nopaper") and p > line and it.get("filledAt"):   # 모의 계산이 없는 자리: 12시간 +3% 못 감 · 3일 정리도 직접
            hrs = (now - _dt.strptime(it["filledAt"], "%Y-%m-%d %H:%M")).total_seconds() / 3600
            if hrs >= 72:
                line, why = p * 2, "3일 정리"
            elif hrs >= 12 and it["peakPx"] < e * 1.03 and 6 <= now.hour < 23:
                line, why = p * 2, "12시간 +3% 못 감"
        if LIVE and not UP and why.endswith("% 지키기") and not it.get("closing"):   # 12/29: 시장가 대신 +3% 지정가를 먼저
            r, _avg = _lock_floor(it, p, e, now, msgs, lp=e * (1 + lk_p / 100), trig=e * (1 + (lk_p + 1) / 100), label=why)
            if r == "keep":
                keep.append(it)
                continue
            if r == "done":
                continue
            it["_ln"] = e * (1 + lk_p / 100)
            line, why = p * 2, f"+{lk_p:g}% 아래로 빠져서 시장가"
        if p > line and not it.get("closing"):
            keep.append(it)
            continue
        if it.get("closing"):
            why = "다시 시도"
        try:
            done, q, info = close_pos(it, p, line, why) if LIVE else (True, it.get("qty"), "")
        except Exception as ex:
            done, q, info = False, 0, str(ex)[:120]
        if done and LIVE and info.startswith("익절 주문이 이미 취소"):
            msgs.append(f"⚠️ {TAG} · {it['name']}\n{info}")
        elif done and LIVE and info == "남은 수량 없음":
            msgs.append(f"{TAG} · {it['name']}\n🎉 익절 지정가가 이미 다 팔려 있었어요 (+{TPS[-1][0]}%)")
        elif done:
            if why == "손절 -5%":
                _mark_stop(st, it, now)
            msgs.append(f"{TAG} · {it['name']}\n💸 정리 매도 ({why} · 1분 확인) · 지금 {_num(p)}원 = 산 값 대비 {(p / e - 1) * 100:+.2f}%"
                        + (f" · {info}" if LIVE else "\n(연습이라 실제 주문은 안 했어요)"))
        else:
            _fail(it, msgs, info)
            keep.append(it)
    st["auto"] = keep


def reconcile(st, msgs):
    """12/22 빗썸 실전: 실행이 새로 시작될 때 한 번 — 봇이 낸 매수 주문(pump-) 중 기록에 없는 게 있으면
    (주문 넣고 기록 저장 전에 멈춘 경우) 안 사졌으면 취소, 사졌으면 봇 목록에 넣어서 익절 주문·손절을 이어서 함"""
    if UP or not LIVE:
        return
    import real
    from datetime import datetime as _dt
    known = set(st.get("seenBuy") or []) | {it.get("buyId") for it in st.get("auto", []) + st.get("tlauto", []) + st.get("dayauto", []) + st.get("swauto", [])}
    lst = real._get("/v1/orders", "states[]=wait&states[]=done&states[]=cancel&limit=100&order_by=desc")
    now = _dt.now(KST).replace(tzinfo=None)
    for o in lst:
        oid = _oid(o)
        cid = str(o.get("client_order_id") or "")
        if o.get("side") != "bid" or not (cid.startswith("pump-") or cid.startswith("tl-") or cid.startswith("day-") or cid.startswith("sw-")) or oid in known:
            continue
        try:
            made = _dt.fromisoformat(str(o.get("created_at"))[:19])
        except Exception:
            continue
        if now - made > timedelta(days=3):
            continue
        st.setdefault("seenBuy", []).append(oid)
        nm = o.get("market")
        if o.get("state") == "wait" and float(o.get("executed_volume") or 0) <= 0:
            cancel(oid)
            msgs.append(f"🛟 {TAG} · {nm}\n기록에 없는 매수 주문이 거래소에 남아 있어서 취소했어요")
            continue
        q = float(o.get("executed_volume") or 0)
        if q <= 0:
            continue
        if o.get("state") == "wait":
            cancel(oid)
        bal = float((accounts().get(nm.split("-")[1]) or {}).get("balance") or 0)
        if bal < q * 0.99:            # 이미 판 것 (기록만 없어진 경우) → 건드리지 않음
            continue
        px = float(o.get("price") or 0)
        rec = dict(id=f"{nm}|rec-{oid[:8]}", market=nm, name=nm, limit=px, vol=q, amt=round(px * q), placed=f"{made:%Y-%m-%d %H:%M}", state="buy", buyId=oid)
        if cid.startswith("day-"):           # 단타: 손절·익절가 기록이 없으니 산 값 -3% / +4.5%로
            rec.update(stopPx=px * 0.97, tgtPx=px * 1.045)
        if cid.startswith("sw-"):            # 12/28 스윙: 손절 기록이 없으니 산 값 -10%로 · 매수 기한은 지금(바로 체결 확인)
            rec.update(stopPx=px * 0.9, tps=[], until=f"{made:%Y-%m-%d %H:%M}")
        st.setdefault("tlauto" if cid.startswith("tl-") else "dayauto" if cid.startswith("day-") else "swauto" if cid.startswith("sw-") else "auto", []).append(rec)
        msgs.append(f"🛟 {TAG} · {nm}\n기록에 없던 매수 체결({_num(q)}개)을 찾아서 봇 목록에 다시 넣었어요 → 익절 주문 걸고 손절 지켜봐요")
