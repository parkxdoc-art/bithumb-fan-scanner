"""한투 모의투자 자동매매 (테스트 규칙) — krx_alerts.py가 평일 9~15시 매시 3분에 부름

테스트 규칙: 📈+🚀 추천 전략의 내일 주문을 종목당 KIS_AMOUNT(기본 100만 원)어치(지정가로 나눈 주 수), 동시에 KIS_SLOTS(기본 4)종목까지 (12/17: 1주씩 → 100만 원씩)
- 9시대: 어제 정한 종목 지정가 매수 (그날 하루만 유효) + 🚀 들고 있는 종목은 익절가 지정가 매도 다시 걸기
- 매시간: 새로 체결된 종목 등록(🚀는 익절 매도 걸기) · 손절가 아래면 시장가 매도 · 팔린 종목 정리 보고
- 15시대: 2일 RSI 70↑ 또는 5일째 → 조건부지정가 매도(장중 안 팔리면 종가 동시호가에 팔림) · 내일 살 종목 정하기
"""
import html
import os
import time
import traceback
from datetime import timedelta, datetime

import kis
import krx

AMT = float(os.environ.get("KIS_AMOUNT") or 200000)      # 종목당 금액 (12/19: 모의도 실전 계획처럼 20만 원)
SLOTS = int(os.environ.get("KIS_SLOTS") or 10)      # 12/24: 편향 뺀 8년 백테스트로 처음부터 10칸 (100만 원 ÷ 10칸 · 1,000만 원이 돼도 10칸)
SL = {"E": 12, "P": 10}
TP = {"E": 3, "P": 3}      # 12/17 최종본: 둘 다 익절 +3%
NEAR, RESUME = 1.0, 2.0    # 12/22: 손절선 +1% 안으로 오면 익절 주문을 미리 취소(주식을 풀어둠) · 손절선 +2% 위로 다시 올라가면 익절 주문 다시 걸기


def _w(v):
    return f"{round(v):,}"


def _qty(limit, amt=None):
    return int((amt or AMT) // limit) if limit > 0 else 0


# 12/18 실전(KIS_MODE=real)은 계좌 돈으로 금액 자동 계산: 300만 원 미만 5칸 · 이상 10칸 (KIS_AMOUNT를 넣으면 그 금액으로 고정)
AUTO = kis.MODE == "real" and not os.environ.get("KIS_AMOUNT")
BIG = 3000000
# 12/24 모의를 실전처럼: 모의 계좌(1천만 원) 안에서 '100만 원으로 시작한 계좌'처럼 금액을 계산 (실전 1/4 시작과 똑같은 방식)
SIM = kis.PAPER and os.environ.get("KIS_SIM", "1") != "0"
SIM_CAP = float(os.environ.get("KIS_SIM_CAPITAL") or 1000000)


def sim_total(S, total):
    """실전처럼 운용 중인 가상 계좌 평가금 = 100만 원 + (모의 계좌 평가금 - 시작할 때 평가금)"""
    if "simBase" not in S:
        from datetime import datetime as _d, timezone as _z, timedelta as _t
        S["simBase"], S["simStart"] = total, _d.now(_z(_t(hours=9))).strftime("%m/%d")
    return SIM_CAP + (total - S["simBase"])


def _sizing(r, S=None):
    """(종목당 금액, 칸 수, 설명) — 코스피 50일선 아래면 금액 절반 (백테스트와 같음)"""
    if not (AUTO or SIM):
        return AMT, SLOTS, ""
    total = kis.balance()[1]["total"]
    if SIM and not AUTO:
        total = sim_total(S if S is not None else {}, total)
    slots = SLOTS            # 12/24 엉아 결정: 계좌 크기와 상관없이 10칸 (5칸보다 수익↑ · 최대 하락 -37% → -16%)
    half = not (r.get("kospi") or {}).get("up", True)
    amt = total / slots * (0.5 if half else 1)
    return amt, slots, f"{'실전처럼 운용 중인 계좌' if (SIM and not AUTO) else '계좌'} {_w(total)}원 ÷ {slots}칸" + (" × 절반(코스피 50일선 아래)" if half else "")


def _held_n(pos):
    """자리 수 셀 때: 오늘 종가에 팔리는 중(selling)인 종목은 빼고 셈"""
    return len([p for p in pos.values() if not p.get("selling") and not p.get("test")])   # 12/24: 🧪 흐름 시험 1주는 자리 수에서 뺌


def _ic(k):
    return "🚀" if k == "P" else "📈"


def plan(st, r, now):
    """15시: 내일 살 종목 정하기 (추천 전략의 주문 목록에서)"""
    S = st.setdefault("kis", {})
    pos = S.get("pos", {})
    s = r["strategies"][0]
    try:
        amt, slots, how = _sizing(r, S)
    except Exception as e:                # 잔고를 못 읽으면 실전에서 엉뚱한 금액으로 사지 않게 내일은 안 삼
        S["plan"] = dict(date=r["next"], list=[])
        return f"⚠️ 계좌 잔고를 못 읽어서 내일은 안 사요 ({e})"
    if AUTO or SIM:
        src = s.get("all") or (s["orders"] + s.get("spare", []))      # 12/24: 전체 신호에서 (📊 장부와 상관없이)
        cand = [x for x in src if _qty(x["limit"], amt) >= 1 and x["code"] not in pos]
        free = max(slots - _held_n(pos), 0)
    else:
        # 12/21 모의: 📊 국장 스윙 모의(100만 원 · 5칸)가 내일 사는 종목·금액 그대로 → 📊 모의와 🤖 한투 모의를 똑같이 비교
        # 12/22: 📊 모의 자리가 차서 못 사는 예비 종목(spare)도 후보로 → 🤖 한투 빈자리(5칸 - 들고 가는 종목)만큼 채움
        cand = [dict(x, amt=x.get("amount") or amt) for x in s["orders"] + s.get("spare", []) if x["code"] not in pos]
        cand = [x for x in cand if _qty(x["limit"], x["amt"]) >= 1]
        free = max(slots - _held_n(pos), 0)
    pick = [] if r["fomcNext"] else cand[:free]
    S["plan"] = dict(date=r["next"], list=[dict(code=x["code"], name=x["name"], kind=x["kind"], limit=x["limit"], lb=x.get("lb"), amt=x.get("amt") or amt) for x in pick])
    # 12/24: 다음 거래일이 휴장 뒤면 '내일' 대신 날짜로 · 늦게 여는 날(1/4)은 10시
    from datetime import datetime as _d
    nd = _d.strptime(r["next"], "%Y-%m-%d")
    td = _d.strptime(str(r.get("today") or r["next"])[:10], "%Y-%m-%d")
    day = "내일" if (nd - td).days == 1 else f"{nd:%m/%d}({'월화수목금토일'[nd.weekday()]})"
    oh = krx.OPEN_HOUR.get(r["next"], 9)
    if r["fomcNext"]:
        return f"📝 {day}은 FOMC 날이라 안 사요"
    if not pick:
        return f"📝 {day} 살 종목 없어요 ({'자리 꽉 참' if not free else '신호 없음'})"
    return (f"📝 <b>{day} {oh}시 자동 주문 (" + (f"종목당 {_w(amt)}원어치{' · ' + how if how else ''}" if (AUTO or SIM) else "📊 국장 스윙 모의 종목·금액 + 빈자리는 예비 종목") + ")</b>\n"
            + "\n".join(f"• {_ic(x['kind'])} {x['name']} {_qty(x['limit'], x.get('amt') or amt)}주 × 지정가 {_w(x['limit'])}원" for x in pick))


def _buy(S, today, out):
    p = S.get("plan") or {}
    try:                                # 직접 넣은 계획(kis_plan.json)에 force가 있으면 자동 계획보다 우선
        import json
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "kis_plan.json"), encoding="utf-8") as f:
            q = json.load(f)
        if q.get("date") == today and q.get("force"):
            p = S["plan"] = q
    except Exception:
        pass
    if p.get("date") != today:          # 자동 계획이 없으면 저장소의 kis_plan.json(직접 넣은 계획)을 씀
        try:
            import json
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "kis_plan.json"), encoding="utf-8") as f:
                q = json.load(f)
            if q.get("date") == today:
                p = S["plan"] = q
        except Exception:
            pass
    if p.get("date") and p["date"] < today and S.get("bought") != today:
        # 12/24: 계획 날짜가 휴장일이었으면(예전 계산) 그 계획은 오늘(다음 거래일) 것 — 사이에 거래일이 없을 때만
        from datetime import datetime as _d, timedelta as _t
        d0, d1 = _d.strptime(p["date"], "%Y-%m-%d"), _d.strptime(today, "%Y-%m-%d")
        if all(not krx.is_trading_day(d0 + _t(days=i)) for i in range((d1 - d0).days)):
            p["date"] = today
    if p.get("date") != today and S.get("bought") != today and S.get("planMiss") != today:
        # 12/22: 어제 15시에 정한 계획 기록이 없어지면(기록 불러오기 꼬임) 아무 말 없이 안 샀음 → 알림
        S["planMiss"] = today
        out.append(f"⚠️ 오늘 살 계획 기록이 없어서 아침 매수를 못 했어요 (마지막 계획 날짜: {p.get('date') or '없음'}) — 📊 모의와 다를 수 있어요")
    if p.get("date") != today or S.get("bought") == today:
        return
    S["bought"] = today
    S["pending"] = {}
    free = None if AUTO else max(SLOTS - _held_n(S.get("pos", {})), 0)   # 12/19: 예전 계획(10자리)이 남아 있어도 지금 자리 수만큼만
    picks = []
    mine = set()
    if not kis.PAPER:                   # 12/22 실전: 엉아가 이미 가진 종목은 봇이 안 삼 (봇 주식과 섞여서 손절 때 엉아 주식까지 팔지 않게)
        try:
            mine = {h["code"] for h in kis.balance()[0]} - set(S.get("pos", {}))
        except Exception:
            pass
    for x in p.get("list", []):
        if x["code"] in mine:
            out.append(f"⏭️ {x['name']} 엉아가 이미 가진 종목이라 자동매매는 안 사요")
            continue
        if free is not None:
            if free <= 0:
                out.append(f"⏸️ {x['name']} 자리({SLOTS}칸)가 다 차서 안 사요")
                continue
            free -= 1
        if not AUTO and not x.get("amt"):
            x = dict(x, amt=AMT)        # 모의: 금액이 없는 예전 계획만 20만 원으로
        if x.get("kind") == "P" and x.get("lb") is None and not p.get("force"):   # 12/18 전에 -2%로 짠 계획 → -1%로 고쳐서 주문
            x = dict(x, limit=krx.floor_tick(x["limit"] / 0.98 * 0.99))
        q = _qty(x["limit"], x.get("amt"))
        if q < 1:
            out.append(f"⚠️ {x['name']} 1주 값이 {_w(x.get('amt') or AMT)}원보다 비싸서 안 사요")
            continue
        picks.append([x, q])
    # 12/19: 1주 단위라 남는 돈을 모아서, 오늘 사는 종목 중 1주 더 살 수 있는 곳에 보태기 (싼 종목부터 · 오늘 쓸 돈 합계는 안 넘김)
    left = sum((x.get("amt") or AMT) - q * x["limit"] for x, q in picks)
    while picks:
        can = [pq for pq in picks if pq[0]["limit"] <= left]
        if not can:
            break
        pq = min(can, key=lambda z: (z[1] * z[0]["limit"] + z[0]["limit"]) / (z[0].get("amt") or AMT))   # 금액 대비 덜 산 종목부터
        pq[1] += 1
        pq[0] = dict(pq[0], extra=pq[0].get("extra", 0) + 1)
        left -= pq[0]["limit"]
    S["retry"] = []
    for x, q in picks:
        _place(S, x, q, out)
    # _flow_test(S, out)   # 12/24: 1주 시험 대신 '실전처럼 100만 원 운용'으로 (엉아 결정)


FLOW_CODE, FLOW_NAME = "003490", "대한항공"     # 12/24 모의 흐름 시험용 (거래 많고 1주 3만 원 안팎)


def _flow_test(S, out):
    """12/24 모의에서만: 전략 매수가 잘 안 사져서 '체결 → 익절 주문 → 1분 손절 확인 → 15시 정리' 흐름을 시험할 기회가 없음
    → 시험용으로 1주를 시장가로 사서 같은 규칙(📈: 익절 +3% · 손절 -12% · 반등·5일째 정리)으로 관리. 실전에선 안 함.
    (끄려면 GitHub 변수 KIS_FLOW_TEST=0)"""
    if not kis.PAPER or os.environ.get("KIS_FLOW_TEST") == "0":
        return
    pos = S.get("pos", {})
    if any(p.get("test") for p in pos.values()) or FLOW_CODE in pos or FLOW_CODE in (S.get("pending") or {}):
        return
    try:
        o = kis.order("buy", FLOW_CODE, 1, 0, "01")
        S.setdefault("pending", {})[FLOW_CODE] = dict(code=FLOW_CODE, name=FLOW_NAME, kind="E", qty=1, test=True, **o)
        out.append(f"🧪 흐름 시험: {FLOW_NAME} 1주 시장가 매수 (모의에서만 · 체결→익절 주문→손절 확인→15시 정리가 실제로 도는지 보는 용도 · 📊 모의와는 별개)")
    except Exception as e:
        out.append(f"🧪 흐름 시험 매수 실패: {str(e)[:100]}")


def _place(S, x, q, out, again=False):
    """매수 지정가 주문 1개 — 실패하면 S['retry']에 남겨서 1분마다(장중) 다시 시도 (12/22: 한 번 실패로 그날 못 사는 일 없게)"""
    try:
        o = kis.order("buy", x["code"], q, x["limit"], "00")
        S.setdefault("pending", {})[x["code"]] = dict(x, qty=q, **o)
        out.append(f"🛒 {_ic(x['kind'])} {x['name']} {q}주 × 지정가 {_w(x['limit'])}원 주문 (약 {_w(q * x['limit'])}원)"
                   + (f" · 남은 돈으로 +{x['extra']}주" if x.get("extra") else "") + (" · 다시 시도해서 성공" if again else ""))
        return True
    except Exception as e:
        r = next((z for z in S.setdefault("retry", []) if z["x"]["code"] == x["code"]), None)
        if r is None:
            S["retry"].append(dict(x=x, q=q, n=1))
            out.append(f"⚠️ {x['name']} 매수 주문 실패: {str(e)[:100]} → 1분마다 다시 시도해요")
        else:
            r["n"] += 1
            if r["n"] in (5, 30):
                out.append(f"🚨 {x['name']} 매수 주문이 {r['n']}번째 실패: {str(e)[:100]} (계속 다시 시도)")
        return False


def _retry(S, out):
    """실패한 매수 주문 다시 (장중 15:15 전까지)"""
    left = []
    for r in S.get("retry") or []:
        if r["x"]["code"] in (S.get("pending") or {}) or r["x"]["code"] in S.get("pos", {}):
            continue
        if not _place(S, r["x"], r["q"], out, again=True):
            left.append(r)
    S["retry"] = [r for r in S.get("retry") or [] if r in left]


NO_TP = False      # 12/24: 장 마감 뒤(16시 최종 확인)엔 익절 주문을 안 냄 → 다음 날 아침에 걸림


def _tp(code, p, today, out):
    if p["kind"] not in TP or p.get("selling") or NO_TP:
        return
    o0 = p.get("tpOrd") or {}
    if o0.get("date") == today and not o0.get("cancelled"):
        if p["qty"] <= o0.get("qty", p["qty"]):
            return
        kis.cancel(o0)                  # 12/22: 매수가 나눠 체결돼 수량이 늘었음 → 익절 주문을 전체 수량으로 다시
        time.sleep(1)
    try:
        o = kis.order("sell", code, p["qty"], p["tp"], "00")
        p["tpOrd"] = dict(o, date=today, qty=p["qty"])
        p.pop("tpErr", None)
        out.append(f"🎯 {p['name']} {p['qty']}주 익절 지정가 매도 {_w(p['tp'])}원 걸어둠")
    except Exception as e:
        if p.get("tpErr") != today:     # 1분마다 다시 시도하되 알림은 하루 한 번
            out.append(f"⚠️ {p['name']} 익절 주문 실패 (1분마다 다시 시도): {e}")
        p["tpErr"] = today


def _sell(code, p, today, why, out, close=False):
    """12/22 정리 매도 안전장치 (코인 손절에서 타이밍 놓친 일 막기):
    ① 걸려 있는 익절 주문 취소 → ② 잔고에서 '지금 팔 수 있는 수량'이 풀릴 때까지 확인(최대 6초, 그 사이 익절로 다 팔렸으면 끝)
    → ③ 풀린 수량만 매도(나머지는 1분 뒤 다시) → 실패하면 가격과 상관없이 1분마다 다시 시도 + 알림(처음·3번째·30번마다)"""
    o0 = p.get("tpOrd") or {}
    if o0.get("date") == today and not o0.get("cancelled"):
        try:
            kis.cancel(o0)              # 이미 체결됐거나 만료면 False — 어느 쪽이든 아래에서 잔고로 확인
        except Exception:
            pass
        o0["cancelled"] = True
    h = None
    try:
        for i in range(7):
            held, _ = kis.balance()
            h = next((x for x in held if x["code"] == code), None)
            if not h or h.get("sell", h["qty"]) >= h["qty"]:
                break
            time.sleep(1)
    except Exception as e:
        return _sell_fail(code, p, today, why, out, f"잔고 확인 실패: {e}")
    if not h:                           # 취소하는 사이 익절 지정가로 다 팔림
        p["selling"] = "익절"
        p.pop("closing", None)
        out.append(f"🎯 {_ic(p['kind'])} {p['name']} 정리하려는 사이 익절 지정가로 다 팔렸어요")
        return
    q = int(h.get("sell", h["qty"]))
    if q < 1:
        return _sell_fail(code, p, today, why, out, f"팔 수 있는 수량이 0주예요 (보유 {h['qty']}주, 주문에 묶여 있음)")
    try:
        if close:
            try:
                lim = krx.floor_tick((h.get("now") or p.get("now") or p["entry"]) * 1.1)
                kis.order("sell", code, q, lim, "02")      # 장중엔 안 팔리고 종가 동시호가에 시장가로
                how = "종가에 팔림(조건부지정가)"
            except Exception:
                kis.order("sell", code, q, 0, "01")
                how = "시장가"
        else:
            kis.order("sell", code, q, 0, "01")
            how = "시장가"
    except Exception as e:
        return _sell_fail(code, p, today, why, out, str(e)[:120])
    p["selling"] = why
    p["sellMkt"] = time.time() if how == "시장가" else None
    p.pop("closing", None)
    p.pop("sellFail", None)
    out.append(f"🔴 {_ic(p['kind'])} {p['name']} {q}주 매도 주문 ({why} · {how})"
               + (f" · 나머지 {h['qty'] - q}주는 풀리면 1분 뒤 다시" if q < h["qty"] else ""))


def _tp_hold(code, p, today, out):
    """12/22: 손절선 가까이 오면 익절 주문을 미리 취소하고 주식이 다 풀렸는지 확인 → 손절선에 닿는 순간 바로 시장가로 팔 수 있게"""
    o0 = p.get("tpOrd") or {}
    if o0.get("date") == today and not o0.get("cancelled"):
        try:
            kis.cancel(o0)
        except Exception:
            pass
        o0["cancelled"] = True
    p["tpHold"] = True
    h = None
    try:
        for i in range(7):
            held, _ = kis.balance()
            h = next((x for x in held if x["code"] == code), None)
            if not h or h.get("sell", h["qty"]) >= h["qty"]:
                break
            time.sleep(1)
    except Exception as e:
        out.append(f"🛡️ {p['name']} 손절선 가까이 와서 익절 주문을 취소했어요 (잔고 확인은 다음에: {str(e)[:60]})")
        return
    if not h:
        p["selling"] = "익절"
        out.append(f"🎯 {_ic(p['kind'])} {p['name']} 익절 주문을 취소하려는 사이 다 팔렸어요")
        return
    p["qty"] = h["qty"]
    free = h.get("sell", h["qty"])
    out.append(f"🛡️ {_ic(p['kind'])} {p['name']} 손절선({_w(p['stop'])}원) 가까이 와서 익절 주문을 미리 취소했어요"
               + (f" · {h['qty']}주 바로 팔 수 있음" if free >= h["qty"] else f" · {free}/{h['qty']}주만 풀림 (나머지 확인 중)")
               + f" → 손절선 닿으면 바로 시장가 · {_w(p['stop'] * (1 + RESUME / 100))}원 위로 올라가면 익절 다시 걸어요")


def _sell_fail(code, p, today, why, out, info):
    """정리 매도 실패: 가격과 상관없이 1분마다 다시 시도 · 알림은 처음·3번째·이후 30번마다"""
    p["closing"] = why
    p["sellFail"] = int(p.get("sellFail") or 0) + 1
    n = p["sellFail"]
    if n == 1:
        out.append(f"⚠️ {p['name']} {why} 매도가 안 됐어요: {info} → 1분마다 다시 시도해요")
    elif n == 3 or n % 30 == 0:
        out.append(f"🚨 {p['name']} {why} 매도가 {n}번째 안 되고 있어요: {info}\n"
                   "👉 한투 앱에서 이 종목 미체결 주문을 취소하고 직접 시장가로 팔아 주세요 (팔면 봇이 알아서 정리해요)")


def _sync(S, now, today, out, held, summ):
    """계좌 잔고와 기록 맞추기: 새 체결 등록 → 팔린 종목 정리 → 손절 확인 → 익절 주문 (매시간 + 정각 사이 1분 확인에서 같이 씀)"""
    pos = S.setdefault("pos", {})
    hmap = {h["code"]: h for h in held}
    # 12/21: 기록(알림 상태)이 예전 걸로 돌아가서 산 종목을 잊는 일이 있었음 → 모의 계좌는 계좌에 있는데 기록에 없는 종목을
    #        최근 계획(planned)에서 찾아 다시 등록 (실전은 엉아 종목일 수 있어서 계획에 있던 종목만)
    planned = S.setdefault("planned", {})
    for x in (S.get("plan") or {}).get("list", []):
        planned[x["code"]] = dict(name=x["name"], kind=x.get("kind", "E"), date=(S.get("plan") or {}).get("date"))
    for code in [c for c in list(planned) if planned[c].get("date") and planned[c]["date"] < f"{now - timedelta(days=14):%Y-%m-%d}"]:
        planned.pop(code, None)
    for code, h in hmap.items():
        if code in pos or code in (S.get("pending") or {}):
            continue
        pl = planned.get(code)
        if not pl and not kis.PAPER:
            continue
        k = (pl or {}).get("kind", "E")
        pos[code] = dict(name=h["name"], kind=k, entry=h["avg"], qty=h["qty"], buy=(pl or {}).get("date") or today,
                         stop=krx.floor_tick(h["avg"] * (1 - SL[k] / 100)),
                         tp=krx.floor_tick(h["avg"] * (1 + TP[k] / 100)) if k in TP else None)
        out.append(f"🔁 {_ic(k)} {h['name']} {h['qty']}주 — 계좌엔 있는데 기록에 없어서 다시 등록 · 손절 {_w(pos[code]['stop'])}"
                   + (f" · 익절 {_w(pos[code]['tp'])}" if k in TP else ""))
    # 새로 체결된 종목 등록
    for code, x in (S.get("pending") or {}).items():
        if code in hmap and code not in pos:
            h = hmap[code]
            k = x["kind"]
            pos[code] = dict(name=x["name"], kind=k, entry=h["avg"], qty=h["qty"], buy=today, test=bool(x.get("test")),
                             stop=krx.floor_tick(h["avg"] * (1 - SL[k] / 100)),
                             tp=krx.floor_tick(h["avg"] * (1 + TP[k] / 100)) if k in TP else None)
            out.append(f"✅ {'🧪 ' if x.get('test') else ''}{_ic(k)} {x['name']} {h['qty']}주 {_w(h['avg'])}원 체결 · 손절 {_w(pos[code]['stop'])}"
                       + (f" · 익절 {_w(pos[code]['tp'])}" if k in TP else ""))
    # 팔린 종목 정리 (잔고 조회가 비어서 왔는데 주식 평가금은 있으면 잘못 온 걸로 보고 이번엔 건너뜀)
    for code in list(pos) if (held or not summ.get("stock")) else []:
        if code in hmap:
            pos[code].pop("miss", None)
        if code not in hmap:
            # 12/22: 잔고 조회가 한 번 잘못 와서 종목이 빠져 보이면 손절 감시를 놓침 → 팔려고 한 종목이 아니면 2번 연속 안 보일 때만 정리
            if not pos[code].get("selling") and not pos[code].get("closing"):
                pos[code]["miss"] = int(pos[code].get("miss") or 0) + 1
                if pos[code]["miss"] < 2:
                    continue
            p = pos.pop(code)
            why = p.get("selling") or ("익절" if (p.get("tpOrd") or {}).get("date") else "정리")
            ref = p["tp"] if why == "익절" and p.get("tp") else p.get("now", p["entry"])
            pct = (ref / p["entry"] - 1) * 100
            out.append(f"💰 {_ic(p['kind'])} {p['name']} 팔림 · {why} · 약 {'+' if pct >= 0 else ''}{pct:.1f}%")
            S.setdefault("hist", []).append(dict(code=code, name=p["name"], kind=p["kind"], buy=p["buy"], sell=today, why=why, pct=round(pct, 2)))
            S["hist"] = S["hist"][-200:]
    # 들고 있는 종목: 지금 가격, 익절 주문, 손절
    for code, p in pos.items():
        h = hmap.get(code)
        if not h:
            continue
        p["now"], p["qty"] = h["now"], h["qty"]
        if p.get("selling"):
            # 12/22: 시장가로 팔았는데 2분 지나도 남아 있으면(묶여 있던 나머지 등) 다시 정리
            if p.get("sellMkt") and time.time() - p["sellMkt"] > 120:
                why = p.pop("selling")
                p["sellMkt"] = None
                _sell(code, p, today, f"{why} 남은 수량", out)
            continue
        if p.get("closing") or h["now"] <= p["stop"]:     # 손절선에 닿으면 바로 (실패했던 정리는 가격과 상관없이 다시)
            _sell(code, p, today, p.get("closing") or "손절", out)
            continue
        if h["now"] <= p["stop"] * (1 + NEAR / 100):      # 12/22: 손절선 가까이 → 익절 주문 미리 취소
            if not p.get("tpHold"):
                _tp_hold(code, p, today, out)
            continue
        if p.get("tpHold"):
            if h["now"] < p["stop"] * (1 + RESUME / 100):  # 사이 구간: 그대로 (왔다 갔다 하며 주문 넣고 빼지 않게)
                continue
            p.pop("tpHold", None)
            out.append(f"↩️ {p['name']} 손절선에서 다시 멀어져서 익절 주문을 다시 걸어요")
        _tp(code, p, today, out)


def run(st, now, r=None):
    """평일 9~15시 매시간. r = 15시에 krx.live() 결과(있으면 내일 계획까지)"""
    if not (kis.KEY and kis.SECRET and len(kis.CANO) == 8):
        return
    S = st.setdefault("kis", {})
    hourkey = f"{now:%Y-%m-%d %H}"
    today = f"{now:%Y-%m-%d}"
    # 12/22: 아침 매수는 9:03 · 9:33 · 10:03 세 번 시도 (앞에서 못 걸었을 때만 · 한 번 걸면 S["bought"]로 다시 안 삼)
    oh = krx.OPEN_HOUR.get(today, 9)        # 12/24: 1/4 같은 늦게 여는 날은 10시부터
    if now.hour < oh:
        return
    buy_try = (now.hour == oh or (now.hour == oh + 1 and now.minute < 30)) and S.get("bought") != today
    if S.get("last") == hourkey and not buy_try:
        return
    out = []
    try:
        idx = krx.fetch_days("KOSPI", 3)
        if not idx or f"{idx[-1]['t']:%Y-%m-%d}" != today:
            why = '코스피 일봉 못 받음' if not idx else '마지막 일봉 ' + format(idx[-1]['t'], '%Y-%m-%d')
            print(f"한투 {now:%H:%M}: 오늘은 장이 안 열렸어요 ({why})", flush=True)
            # 12/22: 오늘 살 계획이 있는데 장 열림 확인이 안 되면 텔레그램으로 알림 (휴장일엔 계획 날짜가 달라서 안 옴)
            if buy_try and (S.get("plan") or {}).get("date") == today and (S.get("plan") or {}).get("list"):
                last = now.hour == oh + 1
                _report([(f"❌ {oh + 1}시 3분까지도 장 열림 확인이 안 돼서 오늘 아침 매수는 못 걸었어요"
                          if last else f"⚠️ {now:%H:%M} 장 열림 확인이 안 돼서 매수를 아직 못 걸었어요 → {'9시 33분' if (oh == 9 and now.minute < 30) else f'{oh + 1}시 3분'}에 다시 시도")
                         + f" ({why})"], now)
            return                      # 12/22: '이번 시간 끝'으로 표시하지 않음 → 다음 시도(9:33·10:03·다음 정각)에 다시 확인
        S["last"] = hourkey
        pos = S.setdefault("pos", {})
        # 12/17 최종본(익절 +3%)으로 바뀌기 전에 산 종목도 익절가를 +3%로 맞춤 (걸린 익절 주문은 취소 후 다시)
        for code, p in pos.items():
            if p.get("kind") in TP and p.get("entry") and not p.get("selling"):
                want = krx.floor_tick(p["entry"] * (1 + TP[p["kind"]] / 100))
                if p.get("tp") != want:
                    if (p.get("tpOrd") or {}).get("date") == today:
                        try:
                            kis.cancel(p["tpOrd"])
                        except Exception:
                            pass
                    p["tp"], p["tpOrd"] = want, None
                    out.append(f"🔁 {p['name']} 익절가를 +3%({_w(want)}원)로 바꿈")
        if buy_try:
            _buy(S, today, out)
        if S.get("bought") == today and S.get("retry") and (now.hour, now.minute) < (15, 15):
            _retry(S, out)
        held, summ = kis.balance()
        _sync(S, now, today, out, held, summ)
        # 15시: 반등·5일째 정리 + 내일 계획
        if now.hour == 15:
            for code, p in pos.items():
                if p.get("selling"):
                    continue
                cs = krx.fetch_days(code, 30)
                cl = [c["c"] for c in cs]
                r2 = krx.rsi(cl, 2)[-1] if len(cl) > 5 else None
                days = sum(1 for c in cs if f"{c['t']:%Y-%m-%d}" >= p["buy"])
                if r2 is not None and r2 > 70:
                    _sell(code, p, today, f"반등(2일 RSI {r2:.0f})", out, close=True)
                elif days >= 5:
                    _sell(code, p, today, f"{days}일째", out, close=True)
            # 12/24: 오늘 아침 주문 결과 한눈에 (안 사졌으면 '가격이 안 내려와서'인지 보이게)
            if S.get("bought") == today:
                pend = S.get("pending") or {}
                got = [p["name"] for c, p in pos.items() if p.get("buy") == today]
                miss = [p.get("name", c) for c, p in pend.items() if c not in pos]
                fail = [z["x"]["name"] for z in S.get("retry") or []]
                out.append(f"📋 오늘 아침 주문 {len(got) + len(miss) + len(fail)}개 → 체결 {len(got)}개" + (f" ({', '.join(got)})" if got else "")
                           + (f" · 안 사짐 {len(miss)}개 ({', '.join(miss)}) — 지정가까지 안 내려와서 15:30에 자동 취소" if miss else "")
                           + (f" · ⚠️ 주문 자체가 실패 {len(fail)}개 ({', '.join(fail)})" if fail else ""))
            elif (S.get("plan") or {}).get("date") == today and (S["plan"].get("list")):
                out.append("⚠️ 오늘 살 계획이 있었는데 아침 주문을 못 넣었어요 (위 알림 확인)")
            if r:
                out.append(plan(st, r, now))
            held_txt = "\n".join(f"• {_ic(p['kind'])} {p['name']} {(p.get('now', p['entry']) / p['entry'] - 1) * 100:+.1f}%" for p in pos.values() if not p.get("selling"))
            if SIM and not AUTO and summ.get("total"):
                vt = sim_total(S, summ["total"])
                out.append(f"🧮 실전처럼 100만 원 운용 ({S.get('simStart') or '12/24'}~): 지금 {_w(vt)}원 · <b>{vt - SIM_CAP:+,.0f}원 ({(vt / SIM_CAP - 1) * 100:+.2f}%)</b>")
            out.append(f"💼 예수금 {_w(summ['cash'])}원 · 들고 가요 {len([p for p in pos.values() if not p.get('selling')])}종목" + (f"\n{held_txt}" if held_txt else ""))
    except Exception as e:
        traceback.print_exc()
        out.append(f"⚠️ 자동매매 오류: {html.escape(str(e)[:150])}")
    _report(out, now)


def _report(out, now):
    if not out:
        return
    print(f"[한투 보고 {now:%m-%d %H:%M}]\n" + "\n".join(out), flush=True)   # 텔레그램과 같은 내용을 GitHub 실행 기록에도 남김
    from krx_alerts import send
    send(f"🤖 <b>한투 {'모의' if kis.PAPER else '실전'} 자동매매</b> " + f"({now:%m-%d %H:%M})\n" + "\n".join(out))


def guard(st, now):
    """12/22: 정각 사이 1분 확인 (평일 9:00~15:20, 오늘 장 열림 확인 뒤) — 새 체결 바로 등록 + 익절 +3% 주문 · 손절 감시.
    돌아가는 값 3 = 지켜볼 게 없음(워크플로가 10분 쉬었다 다시 봄)"""
    if not (kis.KEY and kis.SECRET and len(kis.CANO) == 8):
        return 3
    S = st.setdefault("kis", {})
    today = f"{now:%Y-%m-%d}"
    if not krx.is_trading_day(now) or not (9 <= now.hour < 15 or (now.hour == 15 and now.minute < 20)):
        return 3
    if not str(S.get("last", "")).startswith(today):        # 오늘 장 열림 확인(9:03·9:33·10:03 등)이 아직 안 됨
        return 3
    pos = S.get("pos", {})
    waiting = [c for c in (S.get("pending") or {}) if c not in pos] if S.get("bought") == today else []
    if not pos and not waiting and not (S.get("bought") == today and S.get("retry")):
        return 3
    out = []
    try:
        if S.get("bought") == today and S.get("retry") and (now.hour, now.minute) < (15, 15):
            _retry(S, out)
        held, summ = kis.balance()
        _sync(S, now, today, out, held, summ)
        # 12/22: 손절선 1% 안쪽까지 내려온 종목이 있으면 이번 1분 안에서 15초마다 3번 더 확인 (손절 타이밍 덜 놓치게)
        for _ in range(3):
            near = [p for p in S.get("pos", {}).values()
                    if not p.get("selling") and p.get("now") and p.get("stop") and p["now"] <= p["stop"] * (1 + NEAR / 100)]
            if not near:
                break
            time.sleep(15)
            held, summ = kis.balance()
            _sync(S, now, today, out, held, summ)
        S["guardErr"] = 0
    except Exception as e:
        print("한투 1분 확인 실패", type(e).__name__, str(e)[:100], flush=True)
        S["guardErr"] = int(S.get("guardErr") or 0) + 1
        if S["guardErr"] == 10:
            out.append(f"⚠️ 10분째 한투 잔고 확인이 안 돼요 ({type(e).__name__}) · 매시 3분 확인은 계속 돌아요")
    _report(out, now)
    return 0


def replan(st, now, r):
    """12/22: 16시 3분 — 장 마감 종가로 내일 계획을 다시 정함 (백테스트·📊 모의처럼 종가 기준 지정가)"""
    if not (kis.KEY and kis.SECRET and len(kis.CANO) == 8):
        return
    S = st.setdefault("kis", {})
    today = f"{now:%Y-%m-%d}"
    fin = []
    # 12/24: 장 마감 뒤 오늘 아침 주문 최종 결과 — 15:20~15:30 마감 동시호가 체결까지 잔고로 확인하고, 안 사진 건 '안 사졌다'고 분명히
    if S.get("bought") == today and S.get("finDay") != today:
        try:
            global NO_TP
            held, summ = kis.balance()
            NO_TP = True
            try:
                _sync(S, now, today, fin, held, summ)
            finally:
                NO_TP = False
            pos, pend = S.get("pos", {}), S.get("pending") or {}
            got = [p["name"] for c, p in pos.items() if p.get("buy") == today]
            miss = [p.get("name", c) for c, p in pend.items() if c not in pos]
            fin.append(f"🏁 <b>오늘 주문 최종</b>: 체결 {len(got)}개" + (f" ({', '.join(got)})" if got else "")
                       + (f"\n❌ 안 사짐 {len(miss)}개: {', '.join(miss)}\n(장중에 지정가까지 안 내려와서 15:30에 주문이 자동 취소됐어요 · 오류 아님)" if miss else "\n✅ 주문한 건 다 사졌어요"))
            S["finDay"] = today
        except Exception as e:
            fin.append(f"⚠️ 오늘 주문 최종 확인 실패: {str(e)[:100]}")
    before = sorted((x["code"], x["limit"]) for x in (S.get("plan") or {}).get("list", [])) if (S.get("plan") or {}).get("date") == r["next"] else None
    msg = plan(st, r, now)
    after = sorted((x["code"], x["limit"]) for x in (S.get("plan") or {}).get("list", []))
    head = "🔁 장 마감 종가로 내일 주문을 다시 정했어요" + (" (15시 계획과 같아요)" if before == after else " (15시 계획에서 바뀜)")
    _report(fin + [head, msg], now)
