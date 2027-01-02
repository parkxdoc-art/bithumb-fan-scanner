"""⚡ 단타 실전 자동매매 (12/27 시작 · 빗썸만) — 추세선 자동매매(tl_trade)와 같은 방식, 거래소 함수는 coin_trade 그대로

규칙 (단타 최종본 · 텔레그램 "✅ 단타 매수 자리"와 같은 신호)
- 1시간봉 신호봉 고가를 마감한 봉이 넘고(가짜 돌파 아님) 시간 안이면 → 진입가(고가 +0.5%) 이하 지정가로 사기
  · 3시간 안에 다 안 사지면 남은 주문 취소 (조금이라도 사졌으면 그만큼만 관리)
- 사지면 거래소에 익절가(손절폭의 1.5배 위) 지정가 매도를 바로 걸어둠
- 1분 확인(guard.py): 손절가 아래로 오면 정리 · 16시간 지나면 정리
- 한 번 BITHUMB_DAY_AMOUNT원 (기본 10만) · 원화가 있는 만큼 (급등주·추세선과 같은 돈을 씀, 모자라면 안 삼)
- 급등주·추세선·지키미가 들고 있는 코인, 엉아가 가진 코인은 안 삼
- 끄려면 GitHub Secrets에 BITHUMB_DAY_LIVE=0
"""
import math
import os
import time
from datetime import datetime, timedelta

import coin_trade as ct

AMT = float(os.environ.get("BITHUMB_DAY_AMOUNT") or 100000)
# 1/2 엉아: 단타 힘 점수로 금액 나누기 — 약함(0~6점) 0.6배 · 중간(7~11) 1배 · 강함(12~) 1.4배
#   8년 백테스트 앞 4년(2019~22)으로 칸을 정하고 뒤 4년에서 확인 · 100만 통장 1년 시험 +54.6만 → +57.1만
SIZE = (0.6, 1.0, 1.4)
_DED = {"chg24h": [1.2594, 2.3755, 3.4458, 5.2811], "bbWidth": [2.9763, 4.0805, 5.4456, 7.4189], "emaGap": [0.2288, 0.4242, 0.6311, 0.9888],
        "breadth": [64.0351, 74.359, 83.5443, 91.8033], "coinDGap": [-2.6605, 0.802, 3.3166, 5.9298]}
_PN = {"chg24h": "24시간 상승", "bbWidth": "밴드 폭", "emaGap": "1시간 힘", "breadth": "시장 폭", "coinDGap": "일봉 안 뜨거움"}


def power(r):
    """힘 점수 0~20 (칸마다 0~4점 · 값이 없으면 2점) → (점수, 단계 0/1/2, 설명)"""
    from bisect import bisect_right
    pw = r.get("power") or {}
    s, miss = 0, []
    for k, ed in _DED.items():
        v = pw.get(k)
        if v is None:
            s += 2
            miss.append(_PN[k])
            continue
        b = bisect_right(ed, v)
        s += (4 - b) if k == "coinDGap" else b
    lv = 0 if s < 7 else 1 if s < 12 else 2
    return s, lv, miss
MAXN = int(os.environ.get("BITHUMB_DAY_MAX") or 99)       # 따로 개수 제한 없음 (원화가 있는 만큼)
HOLD_H = 16
BUY_H = 3
ON = not ct.UP and os.environ.get("BITHUMB_DAY_LIVE", "1") != "0"
TAG = "🤖⚡ 빗썸 단타 자동" + ("" if ct.LIVE else "(연습)")


def _now():
    return datetime.now(ct.KST).replace(tzinfo=None)


def _t(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M")


def active(st):
    return [it for it in st.get("dayauto", []) if it.get("state") in ("buy", "hold")]


def _busy(st, m):
    for key in ("auto", "tlauto", "dayauto", "swauto"):
        if any(x.get("market") == m and x.get("state") in ("buy", "hold") for x in st.get(key, [])):
            return key
    if any(x.get("market") == m for x in st.get("mine", [])):
        return "mine"
    return None


def on_entry(st, r, lim, stop, tgt, now, msgs):
    """✅ 단타 매수 자리 → 진입가 이하 지정가 매수"""
    if st.get("halt"):            # 1/1 안전장치 작동 중 → 새로 안 삼 (들고 있는 건 그대로 관리)
        return
    if not ON:
        return
    m, name = r["market"], r.get("name") or r["market"]
    a = st.setdefault("dayauto", [])
    aid = f"{m}|{r['signalTime']}"
    if any(x["id"] == aid for x in a):
        return
    if len(active(st)) >= MAXN:
        msgs.append(f"{TAG} · {name}\n⏸️ 이미 {MAXN}개 들고 있어서 이번 신호는 안 사요")
        return
    b = _busy(st, m)
    if b:
        msgs.append(f"{TAG} · {name}\n⏭️ {dict(auto='급등주 자동매매', tlauto='추세선 자동매매', dayauto='단타 자동매매', swauto='스윙 자동매매', mine='지키미')[b]}가 같은 코인을 관리 중이라 안 사요")
        return
    px = ct.down(lim)
    sc, lv, miss = power(r)
    amt = max(6000, AMT * SIZE[lv])
    vol = math.floor(amt / px * 1e8) / 1e8
    it = dict(id=aid, market=m, name=name, limit=px, vol=vol, amt=round(px * vol), placed=f"{now:%Y-%m-%d %H:%M}", state="buy",
              stopPx=float(stop), tgtPx=float(tgt), power=sc, powerLv=lv)
    if ct.LIVE:
        try:
            acc = ct.accounts()
            coin = m.split("-")[1]
            have = float((acc.get(coin) or {}).get("balance") or 0) + float((acc.get(coin) or {}).get("locked") or 0)
            if have * px >= 5000:
                msgs.append(f"{TAG} · {name}\n⏭️ 엉아가 이미 가진 코인이라 안 사요 (봇 것과 섞이지 않게)")
                return
            k = float((acc.get("KRW") or {}).get("balance") or 0)
            if k < px * vol * 1.001:
                msgs.append(f"{TAG} · {name}\n⚠️ 원화가 모자라서 못 샀어요 (필요 {ct._w(px * vol)}원 · 있음 {ct._w(k)}원) — 오류 아님, 돈이 다 쓰인 상태")
                return
            o, px2 = ct.limit_order(m, "bid", px, vol, f"day-{int(time.time())}")
            it.update(buyId=ct._oid(o), limit=px2)
            st.setdefault("seenBuy", []).append(it["buyId"])
        except Exception as e:
            msgs.append(f"{TAG} · {name}\n⚠️ 매수 주문 실패: {e}")
            return
    a.append(it)
    msgs.append(f"{TAG} · {name}\n🛒 단타 매수 주문 {ct._num(vol)}개 × {ct._num(it['limit'])}원 이하 (약 {ct._w(it['limit'] * vol)}원 · 지정가 {BUY_H}시간)\n"
                f"· 사지면 익절 {ct._num(tgt)}원 지정가 · 손절 {ct._num(stop)}원 · {HOLD_H}시간 지나면 정리 (1분마다 확인)\n"
                f"· 힘 점수 {sc}/20 → {('약함', '중간', '강함')[lv]} · 금액 {SIZE[lv]:g}배"
                + (f" (값 없어 보통으로 친 것: {', '.join(miss)})" if miss else "")
                + ("" if ct.LIVE else "\n(연습이라 실제 주문은 안 했어요)"))


def _place_tp(it, msgs):
    px = ct.down(it["tgtPx"])
    oid = None
    if ct.LIVE:
        try:
            o, px = ct.limit_order(it["market"], "ask", px, it["qty"], f"daytp-{int(time.time())}")
            oid = ct._oid(o)
        except Exception as e:
            msgs.append(f"{TAG} · {it['name']}\n⚠️ 익절 지정가 주문 실패 ({e}) → 익절가 닿으면 1분 확인이 시장가로 팔아요")
    it["tps"] = [dict(pct=0, px=px, q=it["qty"], id=oid)]


def run(st, now, msgs):
    """매시간 + 1분 확인에서: 산다고 건 주문 체결 확인 → 사졌으면 익절 지정가 걸기 / 3시간 지나면 남은 주문 취소"""
    keep = []
    for it in st.get("dayauto", []):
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
                        msgs.append(f"{TAG} · {it['name']}\n✋ {BUY_H}시간 안에 안 사져서 매수 주문 취소했어요 (가격이 진입가 위에 있었어요)")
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
                elif not old:
                    keep.append(it)            # 연습: 지정가 근처인지는 1분 확인이 봄
                    continue
                it.update(state="hold", qty=filled, entry=avg, filledAt=f"{now:%Y-%m-%d %H:%M}")
                if it["stopPx"] >= avg:       # 산 값이 손절가보다 낮게 사졌으면 손절을 산 값 -3%로
                    it["stopPx"] = avg * 0.97
                if it["tgtPx"] <= avg:
                    it["tgtPx"] = avg * 1.045
                _place_tp(it, msgs)
                msgs.append(f"{TAG} · {it['name']}\n✅ 매수 체결 {ct._num(filled)}개 × {ct._num(avg)}원\n"
                            f"🎯 익절 {ct._num(it['tps'][0]['px'])}원 ({(it['tps'][0]['px'] / avg - 1) * 100:+.1f}%) 지정가 걸어둠 · "
                            f"손절 {ct._num(it['stopPx'])}원 ({(it['stopPx'] / avg - 1) * 100:+.1f}%) · {HOLD_H}시간 지나면 정리")
            elif it["state"] == "hold" and ct.LIVE and it.get("nearTp"):   # Fixie 아끼기: 익절가 근처였을 때만 체결 확인
                t = (it.get("tps") or [{}])[0]
                if t.get("id"):
                    o = ct.get_order(t["id"])
                    if float(o.get("executed_volume") or 0) >= float(it["qty"]) * 0.999:
                        pct = (t["px"] / float(it["entry"]) - 1) * 100
                        msgs.append(f"{TAG} · {it['name']}\n🎉 익절 매도 완료 ({ct._num(t['px'])}원 · {pct:+.2f}%)")
                        _done(st, it, pct)
                        continue
            keep.append(it)
        except Exception as e:
            msgs.append(f"{TAG} · {it.get('name')}\n⚠️ 처리 중 오류: {e}")
            keep.append(it)
    st["dayauto"] = keep


def _done(st, it, pct):
    r = st.setdefault("dayrec", [])
    r.append(dict(m=it["market"], name=it["name"], entry=it.get("entry"), pct=round(float(pct), 2), won=round(float(it.get("qty") or 0) * float(it.get("entry") or 0) * float(pct) / 100),
                  at=f"{_now():%Y-%m-%d %H:%M}"))
    st["dayrec"] = r[-300:]


def guard(st, msgs, price_fn=None):
    """1분마다: 살 주문 체결 확인(5분마다) · 들고 있으면 손절가 / 익절가 넘었는데 안 팔림 / 16시간"""
    now = _now()
    act = active(st)
    if not act:
        return
    px = (price_fn or ct._prices)(sorted({it["market"] for it in act}))
    last = st.get("dayBchk") or ""
    if any(it["state"] == "buy" and px.get(it["market"]) and px[it["market"]] <= it["limit"] * 1.003 for it in act) or \
       any(it["state"] == "buy" and now - _t(it["placed"]) >= timedelta(hours=BUY_H) for it in act):
        if not last or now - _t(last) >= timedelta(minutes=5):
            st["dayBchk"] = f"{now:%Y-%m-%d %H:%M}"
            run(st, now, msgs)          # 지정가 근처일 때만 5분마다 체결 확인 (Fixie 아끼기)
    keep = []
    for it in st.get("dayauto", []):
        p = px.get(it["market"]) if it.get("state") == "hold" else None
        if not p:
            keep.append(it)
            continue
        e = float(it["entry"])
        t0 = (it.get("tps") or [{}])[0]
        if ct.LIVE and t0.get("id") and p >= float(t0["px"]) * 0.997:   # 익절가 근처 → 5분마다 체결 확인
            it["nearTp"] = True
            lc = it.get("tpChk") or ""
            if not lc or now - _t(lc) >= timedelta(minutes=5):
                it["tpChk"] = f"{now:%Y-%m-%d %H:%M}"
                try:
                    o = ct.get_order(t0["id"])
                    if float(o.get("executed_volume") or 0) >= float(it["qty"]) * 0.999:
                        pct = (float(t0["px"]) / e - 1) * 100
                        msgs.append(f"{TAG} · {it['name']}\n🎉 익절 매도 완료 ({ct._num(t0['px'])}원 · {pct:+.2f}%)")
                        _done(st, it, pct)
                        continue
                except Exception as ex:
                    print("단타 익절 확인 실패", type(ex).__name__)
        line, why = float(it["stopPx"]), "손절"
        if now - _t(it["filledAt"]) >= timedelta(hours=HOLD_H):
            line, why = p * 2, f"{HOLD_H}시간 정리"
        if p >= float(it["tgtPx"]) * 1.005 and not (it.get("tps") or [{}])[0].get("id"):
            line, why = p * 2, "익절 (지정가가 없어서 시장가)"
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
            pct = (float(it["tps"][0]["px"]) / e - 1) * 100
            msgs.append(f"{TAG} · {it['name']}\n🎉 익절 지정가가 이미 다 팔려 있었어요 ({pct:+.2f}%)")
            _done(st, it, pct)
        elif done:
            pct = (p / e - 1) * 100
            msgs.append(f"{TAG} · {it['name']}\n{'🔴' if pct < 0 else '💸'} 정리 매도 ({why} · 1분 확인) · 지금 {ct._num(p)}원 = 산 값 대비 {pct:+.2f}%"
                        + (f" · {info}" if ct.LIVE else "\n(연습이라 실제 주문은 안 했어요)"))
            _done(st, it, pct)
        else:
            ct._fail(it, msgs, info)
            keep.append(it)
    st["dayauto"] = keep
