"""📈 스윙 실전 자동매매 (12/28 시작 · 빗썸만) — 단타 자동매매(day_trade)와 같은 방식, 거래소 함수는 coin_trade 그대로

규칙 (스윙 최종본 ⭐ 승률형 · 텔레그램 "📈 스윙 신호"와 같은 신호, 일봉 마감 뒤 하루 한 번)
- 신호가 뜨면 진입가(신호일 종가 +1%) 이하 지정가로 사기 · 신호일 다음 2일(오늘·내일) 안에 안 사지면 취소
- 익절 지정가는 안 걸어요 (익절가 없음 — 끝까지 들고 가는 전략)
- 1분 확인(guard.py)에서 정리선 아래로 오면 정리:
  · 손절선 = 최근 10일 최저가 -1% (신호에 나온 값)
  · 산 뒤 +8% 넘으면 손절선을 산 값(+0.3%, 수수료)으로 올림 (본절)
  · 산 뒤 최고가에서 -15% 내려오면 정리
  · 20일째 되면 정리
- 한 번 BITHUMB_SWING_AMOUNT원 (기본 20만) · 원화가 있는 만큼 (단타·추세선·급등주와 같은 돈 · 승률 순서로 맨 먼저 삼)
- 다른 봇이 들고 있는 코인, 엉아가 가진 코인은 안 삼
- 끄려면 GitHub Secrets에 BITHUMB_SWING_LIVE=0
"""
import math
import os
import time
from datetime import datetime, timedelta

import coin_trade as ct

AMT = float(os.environ.get("BITHUMB_SWING_AMOUNT") or 200000)    # 12/28: 20만 (합친 백테스트 60만 통장 +38.9만 → +47.4만)
MAXN = int(os.environ.get("BITHUMB_SWING_MAX") or 99)
HOLD_D = 20
BE = 8.0          # +8% 넘으면 본절
TRAIL = 15.0      # 최고가 -15%
ON = not ct.UP and os.environ.get("BITHUMB_SWING_LIVE", "1") != "0"
SWAP = os.environ.get("BITHUMB_SWING_SWAP", "1") != "0"   # 1/2 엉아: 스윙 왔는데 원화 모자라면 봇이 산 단타·추세선·급등주를 팔고 스윙 사기
#   (100만 통장 1년 시험 +52.5만 → +58.5만 · 60만 +44.0 → +46.4 · 최대 손실 그대로) · 엉아가 가진 코인은 봇 목록에 없어서 절대 안 건드림
TAG = "🤖📈 빗썸 스윙 자동" + ("" if ct.LIVE else "(연습)")
KEY = "swauto"


def _now():
    return datetime.now(ct.KST).replace(tzinfo=None)


def _t(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M")


def active(st):
    return [it for it in st.get(KEY, []) if it.get("state") in ("buy", "hold")]


def _busy(st, m):
    for key in ("auto", "tlauto", "dayauto", KEY):
        if any(x.get("market") == m and x.get("state") in ("buy", "hold") for x in st.get(key, [])):
            return key
    if any(x.get("market") == m for x in st.get("mine", [])):
        return "mine"
    return None


NAMES = dict(auto="급등주 자동매매", tlauto="추세선 자동매매", dayauto="단타 자동매매", swauto="스윙 자동매매", mine="지키미")


def on_signal(st, r, now, msgs):
    """📈 스윙 신호 → 진입가 이하 지정가 매수 (오늘·내일까지)"""
    if st.get("halt"):            # 1/1 안전장치 작동 중 → 새로 안 삼 (들고 있는 건 그대로 관리)
        return
    if not ON:
        return
    m, name = r["market"], r.get("name") or r["market"]
    a = st.setdefault(KEY, [])
    aid = f"{m}|{r['signalTime']}"
    if any(x["id"] == aid for x in a):
        return
    if len(active(st)) >= MAXN:
        msgs.append(f"{TAG} · {name}\n⏸️ 이미 {MAXN}개 들고 있어서 이번 신호는 안 사요")
        return
    b = _busy(st, m)
    if b:
        msgs.append(f"{TAG} · {name}\n⏭️ {NAMES[b]}가 같은 코인을 관리 중이라 안 사요")
        return
    px = ct.down(float(r["limit"]))
    stop = float(r["stop"])
    if stop >= px:
        msgs.append(f"{TAG} · {name}\n⏭️ 손절선이 진입가보다 높아서 안 사요 (오류 아님)")
        return
    vol = math.floor(AMT / px * 1e8) / 1e8
    days = int(r.get("daysLeft") or 2)
    until = (now + timedelta(days=days)).replace(hour=9, minute=0) if days else now + timedelta(hours=3)
    it = dict(id=aid, market=m, name=name, limit=px, vol=vol, amt=round(px * vol), placed=f"{now:%Y-%m-%d %H:%M}",
              until=f"{until:%Y-%m-%d %H:%M}", state="buy", stopPx=stop, tps=[])
    if ct.LIVE:
        try:
            acc = ct.accounts()
            coin = m.split("-")[1]
            have = float((acc.get(coin) or {}).get("balance") or 0) + float((acc.get(coin) or {}).get("locked") or 0)
            if have * px >= 5000:
                msgs.append(f"{TAG} · {name}\n⏭️ 엉아가 이미 가진 코인이라 안 사요 (봇 것과 섞이지 않게)")
                return
            k = float((acc.get("KRW") or {}).get("balance") or 0)
            if k < px * vol * 1.001 and SWAP:
                k = _free_cash(st, px * vol * 1.002 - k, name, msgs) or k
            if k < px * vol * 1.001:
                msgs.append(f"{TAG} · {name}\n⚠️ 원화가 모자라서 못 샀어요 (필요 {ct._w(px * vol)}원 · 있음 {ct._w(k)}원) — 오류 아님, 돈이 다 쓰인 상태")
                return
            o, px2 = ct.limit_order(m, "bid", px, vol, f"sw-{int(time.time())}")
            it.update(buyId=ct._oid(o), limit=px2)
            st.setdefault("seenBuy", []).append(it["buyId"])
        except Exception as e:
            msgs.append(f"{TAG} · {name}\n⚠️ 매수 주문 실패: {e}")
            return
    a.append(it)
    msgs.append(f"{TAG} · {name}\n🛒 스윙 매수 주문 {ct._num(vol)}개 × {ct._num(it['limit'])}원 이하 (약 {ct._w(it['limit'] * vol)}원 · {until:%m/%d %H시}까지)\n"
                f"· 사지면 손절 {ct._num(stop)}원 · +{BE:g}% 넘으면 본절 · 최고가 -{TRAIL:g}% 또는 {HOLD_D}일째 정리 (익절가 없음 · 1분마다 확인)"
                + ("" if ct.LIVE else "\n(연습이라 실제 주문은 안 했어요)"))


def _free_cash(st, need, sw_name, msgs):
    """1/2 엉아: 스윙 살 돈이 모자랄 때 — 봇이 들고 있는(다 사진) 단타 → 추세선 → 급등주를 손실 큰 것부터 시장가로 팔아 원화 만들기.
    봇 목록(dayauto · tlauto · auto)에 있는 것만 팔아서 엉아 코인은 안 건드림. 돌려줌: 판 뒤 원화 잔고 (못 만들면 None)"""
    import day_trade as dtr
    import tl_trade as tlr
    box = [("dayauto", "단타", dtr), ("tlauto", "추세선", tlr), ("auto", "급등주", None)]
    cands = []
    for key, nm, mod in box:
        for it in st.get(key, []):
            if it.get("state") == "hold" and not it.get("closing") and it.get("entry") and it.get("qty"):
                cands.append((key, nm, mod, it))
    if not cands:
        return None
    try:
        px = ct._prices(sorted({c[3]["market"] for c in cands}))
    except Exception as e:
        msgs.append(f"{TAG} · {sw_name}\n⚠️ 바꿔 타기용 시세를 못 받아서 안 팔았어요: {str(e)[:60]}")
        return None
    order = {"단타": 0, "추세선": 1, "급등주": 2}
    cands.sort(key=lambda c: (order[c[1]], (px.get(c[3]["market"]) or 0) / float(c[3]["entry"])))
    got = 0.0
    for key, nm, mod, it in cands:
        if got >= need:
            break
        p = px.get(it["market"])
        if not p:
            continue
        try:
            done, q, info = ct.close_pos(it, p, p * 2, "스윙 바꿔 타기")
        except Exception as ex:
            done, q, info = False, 0, str(ex)[:100]
        if not done:
            msgs.append(f"{TAG} · {sw_name}\n⚠️ 바꿔 타기로 {nm} {it['name']} 팔기 실패 — 그대로 둬요: {info}")
            continue
        pct = (p / float(it["entry"]) - 1) * 100
        st[key] = [x for x in st.get(key, []) if x is not it]
        if mod is not None:
            mod._done(st, it, pct)
        got += p * float(it["qty"])
        msgs.append(f"{TAG} · {sw_name}\n🔄 스윙 사려고 {nm} {it['name']} 정리 · 지금 {ct._num(p)}원 = 산 값 대비 {pct:+.2f}% ({info})")
    if got <= 0:
        return None
    time.sleep(2)
    try:
        return float((ct.accounts().get("KRW") or {}).get("balance") or 0)
    except Exception:
        return None


def run(st, now, msgs):
    """매시간 + 1분 확인에서: 산다고 건 주문 체결 확인 / 기한 지나면 남은 주문 취소"""
    keep = []
    for it in st.get(KEY, []):
        try:
            if it["state"] == "buy":
                old = now >= _t(it["until"])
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
                        msgs.append(f"{TAG} · {it['name']}\n✋ 기한 안에 안 사져서 매수 주문 취소했어요 (가격이 진입가 위에 있었어요)")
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
                    keep.append(it)
                    continue
                it.update(state="hold", qty=filled, entry=avg, peak=avg, filledAt=f"{now:%Y-%m-%d %H:%M}")
                if it["stopPx"] >= avg:
                    it["stopPx"] = avg * 0.9
                msgs.append(f"{TAG} · {it['name']}\n✅ 매수 체결 {ct._num(filled)}개 × {ct._num(avg)}원\n"
                            f"· 손절 {ct._num(it['stopPx'])}원 ({(it['stopPx'] / avg - 1) * 100:+.1f}%) · {ct._num(avg * (1 + BE / 100))}원(+{BE:g}%) 넘으면 본절 · "
                            f"최고가 -{TRAIL:g}% 또는 {HOLD_D}일째 정리 (익절가 없음)")
            keep.append(it)
        except Exception as e:
            msgs.append(f"{TAG} · {it.get('name')}\n⚠️ 처리 중 오류: {e}")
            keep.append(it)
    st[KEY] = keep


def _done(st, it, pct):
    r = st.setdefault("swrec", [])
    r.append(dict(m=it["market"], name=it["name"], entry=it.get("entry"), pct=round(float(pct), 2),
                  won=round(float(it.get("qty") or 0) * float(it.get("entry") or 0) * float(pct) / 100), at=f"{_now():%Y-%m-%d %H:%M}"))
    st["swrec"] = r[-300:]


def line_of(it):
    """지금 정리선과 이유 (손절 · 본절 · 최고가 -15% 중 가장 높은 것)"""
    e, pk = float(it["entry"]), float(it.get("peak") or it["entry"])
    cands = [(float(it["stopPx"]), "손절"), (pk * (1 - TRAIL / 100), f"최고가 -{TRAIL:g}%")]
    if pk >= e * (1 + BE / 100):
        cands.append((e * 1.003, "본절"))
    return max(cands)


def guard(st, msgs, price_fn=None):
    """1분마다: 살 주문 체결 확인(진입가 근처일 때 5분마다) · 들고 있으면 최고가 갱신 → 정리선 / 20일"""
    now = _now()
    act = active(st)
    if not act:
        return
    px = (price_fn or ct._prices)(sorted({it["market"] for it in act}))
    last = st.get("swBchk") or ""
    if any(it["state"] == "buy" and px.get(it["market"]) and px[it["market"]] <= it["limit"] * 1.003 for it in act) or \
       any(it["state"] == "buy" and now >= _t(it["until"]) for it in act):
        if not last or now - _t(last) >= timedelta(minutes=5):
            st["swBchk"] = f"{now:%Y-%m-%d %H:%M}"
            run(st, now, msgs)
    keep = []
    for it in st.get(KEY, []):
        p = px.get(it["market"]) if it.get("state") == "hold" else None
        if not p:
            keep.append(it)
            continue
        e = float(it["entry"])
        if p > float(it.get("peak") or e):
            it["peak"] = p
            if p >= e * (1 + BE / 100) and not it.get("beSent"):
                it["beSent"] = True
                msgs.append(f"{TAG} · {it['name']}\n🔒 +{BE:g}% 넘었어요 ({ct._num(p)}원) → 이제 산 값 아래로 오면 본전에 정리해요")
        line, why = line_of(it)
        if now - _t(it["filledAt"]) >= timedelta(days=HOLD_D):
            line, why = p * 2, f"{HOLD_D}일째 정리"
        if ct.LIVE and why in ("본절", f"최고가 -{TRAIL:g}%") and not it.get("closing"):   # 12/29: 선 1% 위까지 오면 선 가격에 지정가 · 그 아래면 바로 시장가
            r, avg = ct._lock_floor(it, p, e, now, msgs, lp=line, trig=line * 1.01, tag=TAG, label=why)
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
        if done:
            pct = (p / e - 1) * 100
            msgs.append(f"{TAG} · {it['name']}\n{'🔴' if pct < 0 else '💸'} 정리 매도 ({why} · 1분 확인) · 지금 {ct._num(p)}원 = 산 값 대비 {pct:+.2f}%"
                        + (f" · {info}" if ct.LIVE and info else "" if ct.LIVE else "\n(연습이라 실제 주문은 안 했어요)"))
            _done(st, it, pct)
        else:
            ct._fail(it, msgs, info)
            keep.append(it)
    st[KEY] = keep
