"""📐 추세선 돌파 실전 자동매매 (12/26 시작 · 빗썸만) — 급등주 자동매매(coin_trade)와 같은 거래소 함수를 씀

규칙 (tl_alert.LIVE · 백테스트 8년 220번 · 승률 53% · +317만(한 번 100만))
- 📐 🟢 진입 신호(4시간봉 마감)가 나면 바로 사기: 지금가 +0.5% 지정가 (사실상 시장가 · 너무 비싸게 사지 않게 상한)
  · 4시간 안에 다 안 사지면 남은 주문 취소 (조금이라도 사졌으면 그만큼만 관리)
- 사지면 거래소에 +10% 익절 지정가 매도를 바로 걸어둠
- 1분 확인(guard.py): 손절 -3% · +5% 한 번 찍으면 그 뒤엔 +2% 아래로 오면 정리 · 10일 지나면 정리
- 한 번 TL_AMT원 (기본 5만) · 동시에 TL_MAX개 (기본 5) · 급등주가 들고 있는 코인 · 엉아가 가진 코인은 안 삼
- 키·주문 함수·안전장치(익절 취소 → 잔고 풀림 기다림 → 시장가 → 거절되면 -3%/-10% 지정가 → 팔렸는지 확인)는 coin_trade 그대로
"""
import math
import os
import time
from datetime import datetime, timedelta

import coin_trade as ct

AMT = float(os.environ.get("BITHUMB_TL_AMOUNT") or 50000)     # 12/28: 10만 → 5만 (그 돈을 스윙에)
MAXN = int(os.environ.get("BITHUMB_TL_MAX") or 5)       # 12/28: 3 → 5칸 (합친 백테스트에서 3칸이 좋은 신호를 버림)
STOP, LOCK_AT, LOCK_TO, TP = 3.0, 5.0, 2.0, 10.0
HOLD_H = 240                        # 10일
BUY_H = 4                           # 산다고 건 주문 유지 시간
ON = not ct.UP and os.environ.get("BITHUMB_TL_LIVE", "1") != "0"     # 업비트는 안 함 · 끄려면 BITHUMB_TL_LIVE=0
TAG = "🤖📐 빗썸 추세선 자동" + ("" if ct.LIVE else "(연습)")


def _now():
    return datetime.now(ct.KST).replace(tzinfo=None)


def _t(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M")


def active(st):
    return [it for it in st.get("tlauto", []) if it.get("state") in ("buy", "hold")]


def on_entry(st, m, name, ref, now, msgs, tj):
    """📐 진입 신호 → 자리가 있으면 바로 지정가(지금가 +0.5%) 매수"""
    if st.get("halt"):            # 1/1 안전장치 작동 중 → 새로 안 삼 (들고 있는 건 그대로 관리)
        return
    if not ON:
        return
    a = st.setdefault("tlauto", [])
    aid = f"{m}|{tj}"
    if any(x["id"] == aid for x in a):
        return
    if len(active(st)) >= MAXN:
        msgs.append(f"{TAG} · {name}\n⏸️ 이미 {MAXN}개 들고 있어서 이번 신호는 안 사요 (모의 기록은 계속)")
        return
    if any(x["market"] == m and x.get("state") in ("buy", "hold") for x in st.get("auto", []) + st.get("dayauto", []) + st.get("swauto", [])):
        msgs.append(f"{TAG} · {name}\n⏭️ 급등주·단타 자동매매가 같은 코인을 들고 있어서 안 사요")
        return
    try:
        p = ct._prices([m]).get(m) or ref
    except Exception:
        p = ref
    if p > ref * 1.03:              # 신호 뒤 이미 3% 넘게 올랐으면 쫓아 사지 않음 (백테스트는 다음 봉 시가)
        msgs.append(f"{TAG} · {name}\n⏭️ 신호 뒤 벌써 {(p / ref - 1) * 100:+.1f}% 올라서 안 사요 (기준 {ct._num(ref)}원 → 지금 {ct._num(p)}원)")
        return
    px = ct.down(p * 1.005)
    vol = math.floor(AMT / px * 1e8) / 1e8
    it = dict(id=aid, market=m, name=name, limit=px, vol=vol, amt=round(px * vol), placed=f"{now:%Y-%m-%d %H:%M}", state="buy", ref=ref)
    if ct.LIVE:
        try:
            acc = ct.accounts()
            coin = m.split("-")[1]
            mine = float((acc.get(coin) or {}).get("balance") or 0) + float((acc.get(coin) or {}).get("locked") or 0)
            if mine * p >= 5000 and not any(x["market"] == m for x in a + st.get("auto", [])):
                msgs.append(f"{TAG} · {name}\n⏭️ 엉아가 이미 가진 코인이라 안 사요 (봇 것과 섞이지 않게)")
                return
            k = float((acc.get("KRW") or {}).get("balance") or 0)
            if k < px * vol * 1.001:
                msgs.append(f"{TAG} · {name}\n⚠️ 원화가 모자라서 못 샀어요 (필요 {ct._w(px * vol)}원 · 있음 {ct._w(k)}원)")
                return
            o, px2 = ct.limit_order(m, "bid", px, vol, f"tl-{int(time.time())}")
            it.update(buyId=ct._oid(o), limit=px2)
            st.setdefault("seenBuy", []).append(it["buyId"])
        except Exception as e:
            msgs.append(f"{TAG} · {name}\n⚠️ 매수 주문 실패: {e}")
            return
    a.append(it)
    msgs.append(f"{TAG} · {name}\n🛒 추세선 진입 매수 {ct._num(vol)}개 × {ct._num(it['limit'])}원 (약 {ct._w(it['limit'] * vol)}원 · 지금가 +0.5% 지정가)\n"
                f"· 사지면 익절 +{TP:g}% 지정가 · 손절 -{STOP:g}% · 🔒 +{LOCK_AT:g}% 찍으면 +{LOCK_TO:g}% 지키기 · 10일 정리 (1분마다 확인)"
                + ("" if ct.LIVE else "\n(연습이라 실제 주문은 안 했어요)"))


def _place_tp(it, msgs):
    px = ct.down(it["entry"] * (1 + TP / 100))
    oid = None
    if ct.LIVE:
        try:
            o, px = ct.limit_order(it["market"], "ask", px, it["qty"], f"tltp-{int(time.time())}")
            oid = ct._oid(o)
        except Exception as e:
            msgs.append(f"{TAG} · {it['name']}\n⚠️ 익절 지정가 주문 실패 ({e}) → +{TP:g}% 닿으면 1분 확인이 시장가로 팔아요")
    it["tps"] = [dict(pct=TP, px=px, q=it["qty"], id=oid)]


def run(st, now, msgs):
    """매시간 + 1분 확인에서: 산다고 건 주문 체결 확인 → 사졌으면 익절 지정가 걸기 / 4시간 지나면 남은 주문 취소"""
    keep = []
    for it in st.get("tlauto", []):
        try:
            if it["state"] == "buy":
                old = now - _t(it["placed"]) >= timedelta(hours=BUY_H)
                filled, avg = it["vol"], it["limit"]
                if ct.LIVE:
                    o = ct.get_order(it["buyId"])
                    filled = float(o.get("executed_volume") or 0)
                    wait = o.get("state") == "wait"
                    if wait and not old and filled < it["vol"] * 0.999:
                        keep.append(it)
                        continue
                    if wait:
                        ct.cancel(it["buyId"])
                        time.sleep(1)
                        o = ct.get_order(it["buyId"])
                        filled = float(o.get("executed_volume") or filled)
                    if filled <= 0:
                        msgs.append(f"{TAG} · {it['name']}\n✋ {BUY_H}시간 안에 안 사져서 매수 주문 취소했어요")
                        continue
                    try:
                        funds = float(o.get("executed_funds") or 0) or sum(float(t.get("funds") or 0) for t in o.get("trades") or [])
                        a2 = funds / filled if funds and filled else 0
                        if it["limit"] * 0.9 <= a2 <= it["limit"] * 1.0001:
                            avg = a2
                    except Exception:
                        pass
                    if filled * avg < 5500:
                        msgs.append(f"{TAG} · {it['name']}\n⚠️ 아주 조금만 사졌어요 ({ct._num(filled)}개 · 약 {ct._w(filled * avg)}원) → 최소 주문(5천 원)보다 작아서 뺐어요. 앱에서 직접 정리해 주세요")
                        continue
                it.update(state="hold", qty=filled, entry=avg, filledAt=f"{now:%Y-%m-%d %H:%M}", peakPx=avg)
                _place_tp(it, msgs)
                e = avg
                msgs.append(f"{TAG} · {it['name']}\n✅ 매수 체결 {ct._num(filled)}개 × {ct._num(e)}원\n"
                            f"🎯 익절 +{TP:g}% {ct._num(it['tps'][0]['px'])}원 지정가 걸어둠 · 손절 -{STOP:g}% {ct._num(e * (1 - STOP / 100))}원 · "
                            f"🔒 +{LOCK_AT:g}% {ct._num(e * (1 + LOCK_AT / 100))}원 찍으면 +{LOCK_TO:g}% {ct._num(e * (1 + LOCK_TO / 100))}원 지키기")
            elif it["state"] == "hold" and ct.LIVE:
                t = (it.get("tps") or [{}])[0]
                if t.get("id"):
                    o = ct.get_order(t["id"])
                    if float(o.get("executed_volume") or 0) >= float(it["qty"]) * 0.999:
                        msgs.append(f"{TAG} · {it['name']}\n🎉 +{TP:g}% 익절 매도 완료 ({ct._num(t['px'])}원)")
                        _done(st, it, TP)
                        continue
            keep.append(it)
        except Exception as e:
            msgs.append(f"{TAG} · {it.get('name')}\n⚠️ 처리 중 오류: {e}")
            keep.append(it)
    st["tlauto"] = keep


def _done(st, it, pct):
    r = st.setdefault("tlrec", [])
    r.append(dict(m=it["market"], name=it["name"], entry=it.get("entry"), pct=round(float(pct), 2), at=f"{_now():%Y-%m-%d %H:%M}"))
    st["tlrec"] = r[-200:]


def guard(st, msgs, price_fn=None):
    """1분마다: 살 주문이 지정가 근처면 체결 확인 · 들고 있으면 손절 -3% / 🔒 +5% 찍은 뒤 +2% / +10% 넘었는데 안 팔림 / 10일"""
    now = _now()
    act = active(st)
    if not act:
        return
    px = (price_fn or ct._prices)(sorted({it["market"] for it in act}))
    last = st.get("tlBchk") or ""
    if any(it["state"] == "buy" for it in act) and (not last or now - _t(last) >= timedelta(minutes=5)):
        st["tlBchk"] = f"{now:%Y-%m-%d %H:%M}"
        run(st, now, msgs)              # 살 주문 체결 확인은 5분마다 (Fixie 아끼기 · 지금가 +0.5% 지정가라 보통 바로 사짐)
    keep = []
    for it in st.get("tlauto", []):
        p = px.get(it["market"]) if it.get("state") == "hold" else None
        if not p:
            keep.append(it)
            continue
        e = float(it["entry"])
        it["peakPx"] = max(float(it.get("peakPx") or e), p)
        line, why = e * (1 - STOP / 100), f"손절 -{STOP:g}%"
        if it["peakPx"] >= e * (1 + LOCK_AT / 100):
            line, why = e * (1 + LOCK_TO / 100), f"+{LOCK_TO:g}% 지키기"
            if not it.get("lockSent"):
                it["lockSent"] = True
                msgs.append(f"{TAG} · {it['name']}\n🔒 +{LOCK_AT:g}% 찍었어요 → 이제 +{LOCK_TO:g}% {ct._num(line)}원 아래로 오면 팔아요 (익절 +{TP:g}%는 그대로)")
        if now - _t(it["filledAt"]) >= timedelta(hours=HOLD_H):
            line, why = p * 2, "10일 정리"
        if p >= e * (1 + TP / 100) * 1.005 and not (it.get("tps") or [{}])[0].get("id"):
            line, why = p * 2, f"+{TP:g}% 익절 (지정가가 없어서 시장가)"
        if ct.LIVE and why.endswith("지키기") and not it.get("closing"):   # 12/29: +3%까지 내려오면 +2% 지정가 · 그 아래면 바로 시장가
            r, avg = ct._lock_floor(it, p, e, now, msgs, lp=line, trig=e * (1 + (LOCK_TO + 1) / 100), tag=TAG, label=why)
            if r == "keep":
                keep.append(it)
                continue
            if r == "done":
                _done(st, it, (avg / e - 1) * 100)
                continue
            it["_ln"] = line
            line, why = p * 2, f"{why} 선 아래로 빠져서 시장가"
        if p > line and not it.get("closing"):
            keep.append(it)
            continue
        if it.get("closing"):
            why = "다시 시도"
        try:
            done, q, info = ct.close_pos(it, p, line, why) if ct.LIVE else (True, it.get("qty"), "")
        except Exception as ex:
            done, q, info = False, 0, str(ex)[:120]
        if done and ct.LIVE and info == "남은 수량 없음":
            msgs.append(f"{TAG} · {it['name']}\n🎉 익절 지정가가 이미 다 팔려 있었어요 (+{TP:g}%)")
            _done(st, it, TP)
        elif done:
            pct = (p / e - 1) * 100
            msgs.append(f"{TAG} · {it['name']}\n💸 정리 매도 ({why} · 1분 확인) · 지금 {ct._num(p)}원 = 산 값 대비 {pct:+.2f}%"
                        + (f" · {info}" if ct.LIVE else "\n(연습이라 실제 주문은 안 했어요)"))
            _done(st, it, pct)
        else:
            it["name"] = it.get("name")
            ct._fail(it, msgs, info)
            keep.append(it)
    st["tlauto"] = keep
