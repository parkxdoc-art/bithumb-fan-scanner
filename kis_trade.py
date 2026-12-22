"""한투 모의투자 자동매매 (테스트 규칙) — krx_alerts.py가 평일 9~15시 매시 3분에 부름

테스트 규칙: 📈+🚀 추천 전략의 내일 주문을 종목당 KIS_AMOUNT(기본 100만 원)어치(지정가로 나눈 주 수), 동시에 KIS_SLOTS(기본 4)종목까지 (12/17: 1주씩 → 100만 원씩)
- 9시대: 어제 정한 종목 지정가 매수 (그날 하루만 유효) + 🚀 들고 있는 종목은 익절가 지정가 매도 다시 걸기
- 매시간: 새로 체결된 종목 등록(🚀는 익절 매도 걸기) · 손절가 아래면 시장가 매도 · 팔린 종목 정리 보고
- 15시대: 2일 RSI 70↑ 또는 5일째 → 조건부지정가 매도(장중 안 팔리면 종가 동시호가에 팔림) · 내일 살 종목 정하기
"""
import os
import traceback
from datetime import timedelta, datetime

import kis
import krx

AMT = float(os.environ.get("KIS_AMOUNT") or 200000)      # 종목당 금액 (12/19: 모의도 실전 계획처럼 20만 원)
SLOTS = int(os.environ.get("KIS_SLOTS") or 5)       # 12/19: 실전 계획(100만 원 ÷ 5칸)과 똑같이 5자리
SL = {"E": 12, "P": 10}
TP = {"E": 3, "P": 3}      # 12/17 최종본: 둘 다 익절 +3%


def _w(v):
    return f"{round(v):,}"


def _qty(limit, amt=None):
    return int((amt or AMT) // limit) if limit > 0 else 0


# 12/18 실전(KIS_MODE=real)은 계좌 돈으로 금액 자동 계산: 300만 원 미만 5칸 · 이상 10칸 (KIS_AMOUNT를 넣으면 그 금액으로 고정)
AUTO = kis.MODE == "real" and not os.environ.get("KIS_AMOUNT")
BIG = 3000000


def _sizing(r):
    """(종목당 금액, 칸 수, 설명) — 코스피 50일선 아래면 금액 절반 (백테스트와 같음)"""
    if not AUTO:
        return AMT, SLOTS, ""
    total = kis.balance()[1]["total"]
    slots = 5 if total < BIG else 10
    half = not (r.get("kospi") or {}).get("up", True)
    amt = total / slots * (0.5 if half else 1)
    return amt, slots, f"계좌 {_w(total)}원 ÷ {slots}칸" + (" × 절반(코스피 50일선 아래)" if half else "")


def _ic(k):
    return "🚀" if k == "P" else "📈"


def plan(st, r, now):
    """15시: 내일 살 종목 정하기 (추천 전략의 주문 목록에서)"""
    S = st.setdefault("kis", {})
    pos = S.get("pos", {})
    s = r["strategies"][0]
    try:
        amt, slots, how = _sizing(r)
    except Exception as e:                # 잔고를 못 읽으면 실전에서 엉뚱한 금액으로 사지 않게 내일은 안 삼
        S["plan"] = dict(date=r["next"], list=[])
        return f"⚠️ 계좌 잔고를 못 읽어서 내일은 안 사요 ({e})"
    if AUTO:
        cand = [x for x in s["orders"] + s.get("spare", []) if _qty(x["limit"], amt) >= 1 and x["code"] not in pos]
        free = max(slots - len(pos), 0)
    else:
        # 12/21 모의: 📊 국장 스윙 모의(100만 원 · 5칸)가 내일 사는 종목·금액 그대로 → 📊 모의와 🤖 한투 모의를 똑같이 비교
        cand = [dict(x, amt=x.get("amount") or amt) for x in s["orders"] if x["code"] not in pos]
        cand = [x for x in cand if _qty(x["limit"], x["amt"]) >= 1]
        free = len(cand)
    pick = [] if r["fomcNext"] else cand[:free]
    S["plan"] = dict(date=r["next"], list=[dict(code=x["code"], name=x["name"], kind=x["kind"], limit=x["limit"], lb=x.get("lb"), amt=x.get("amt") or amt) for x in pick])
    if r["fomcNext"]:
        return "📝 내일은 FOMC 날이라 안 사요"
    if not pick:
        return f"📝 내일 살 종목 없어요 ({'자리 꽉 참' if not free else '신호 없음'})"
    return (f"📝 <b>내일 9시 자동 주문 (" + (f"종목당 {_w(amt)}원어치{' · ' + how if how else ''}" if AUTO else "📊 국장 스윙 모의와 같은 종목·금액") + ")</b>\n"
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
    if p.get("date") != today or S.get("bought") == today:
        return
    S["bought"] = today
    S["pending"] = {}
    free = None if AUTO else max(SLOTS - len(S.get("pos", {})), 0)   # 12/19: 예전 계획(10자리)이 남아 있어도 지금 자리 수만큼만
    picks = []
    for x in p.get("list", []):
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
    for x, q in picks:
        try:
            o = kis.order("buy", x["code"], q, x["limit"], "00")
            S["pending"][x["code"]] = dict(x, qty=q, **o)
            out.append(f"🛒 {_ic(x['kind'])} {x['name']} {q}주 × 지정가 {_w(x['limit'])}원 주문 (약 {_w(q * x['limit'])}원)"
                       + (f" · 남은 돈으로 +{x['extra']}주" if x.get("extra") else ""))
        except Exception as e:
            out.append(f"⚠️ {x['name']} 매수 주문 실패: {e}")


def _tp(code, p, today, out):
    if p["kind"] not in TP or (p.get("tpOrd") or {}).get("date") == today or p.get("selling"):
        return
    try:
        o = kis.order("sell", code, p["qty"], p["tp"], "00")
        p["tpOrd"] = dict(o, date=today)
        out.append(f"🎯 {p['name']} 익절 지정가 매도 {_w(p['tp'])}원 걸어둠")
    except Exception as e:
        out.append(f"⚠️ {p['name']} 익절 주문 실패: {e}")


def _sell(code, p, today, why, out, close=False):
    if (p.get("tpOrd") or {}).get("date") == today:
        kis.cancel(p["tpOrd"])
    try:
        if close:
            try:
                lim = krx.floor_tick(p.get("now", p["entry"]) * 1.1)
                kis.order("sell", code, p["qty"], lim, "02")      # 장중엔 안 팔리고 종가 동시호가에 시장가로
                how = "종가에 팔림(조건부지정가)"
            except Exception:
                kis.order("sell", code, p["qty"], 0, "01")
                how = "시장가"
        else:
            kis.order("sell", code, p["qty"], 0, "01")
            how = "시장가"
        p["selling"] = why
        out.append(f"🔴 {_ic(p['kind'])} {p['name']} 매도 주문 ({why} · {how})")
    except Exception as e:
        out.append(f"⚠️ {p['name']} 매도 주문 실패: {e}")


def run(st, now, r=None):
    """평일 9~15시 매시간. r = 15시에 krx.live() 결과(있으면 내일 계획까지)"""
    if not (kis.KEY and kis.SECRET and len(kis.CANO) == 8):
        return
    S = st.setdefault("kis", {})
    hourkey = f"{now:%Y-%m-%d %H}"
    today = f"{now:%Y-%m-%d}"
    # 12/22: 아침 매수는 9:03 · 9:33 · 10:03 세 번 시도 (앞에서 못 걸었을 때만 · 한 번 걸면 S["bought"]로 다시 안 삼)
    buy_try = (now.hour == 9 or (now.hour == 10 and now.minute < 30)) and S.get("bought") != today
    if S.get("last") == hourkey and not buy_try:
        return
    out = []
    try:
        idx = krx.fetch_days("KOSPI", 3)
        if not idx or f"{idx[-1]['t']:%Y-%m-%d}" != today:
            print(f"한투 {now:%H:%M}: 오늘은 장이 안 열렸어요 ({'코스피 일봉 못 받음' if not idx else '마지막 일봉 ' + format(idx[-1]['t'], '%Y-%m-%d')})", flush=True)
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
        held, summ = kis.balance()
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
                pos[code] = dict(name=x["name"], kind=k, entry=h["avg"], qty=h["qty"], buy=today,
                                 stop=krx.floor_tick(h["avg"] * (1 - SL[k] / 100)),
                                 tp=krx.floor_tick(h["avg"] * (1 + TP[k] / 100)) if k in TP else None)
                out.append(f"✅ {_ic(k)} {x['name']} {h['qty']}주 {_w(h['avg'])}원 체결 · 손절 {_w(pos[code]['stop'])}"
                           + (f" · 익절 {_w(pos[code]['tp'])}" if k in TP else ""))
        # 팔린 종목 정리
        for code in list(pos):
            if code not in hmap:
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
                continue
            if h["now"] <= p["stop"]:
                _sell(code, p, today, "손절", out)
                continue
            _tp(code, p, today, out)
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
            if r:
                out.append(plan(st, r, now))
            held_txt = "\n".join(f"• {_ic(p['kind'])} {p['name']} {(p.get('now', p['entry']) / p['entry'] - 1) * 100:+.1f}%" for p in pos.values() if not p.get("selling"))
            out.append(f"💼 예수금 {_w(summ['cash'])}원 · 들고 가요 {len([p for p in pos.values() if not p.get('selling')])}종목" + (f"\n{held_txt}" if held_txt else ""))
    except Exception as e:
        traceback.print_exc()
        out.append(f"⚠️ 자동매매 오류: {str(e)[:150]}")
    if out:
        print(f"[한투 보고 {now:%m-%d %H:%M}]\n" + "\n".join(out), flush=True)   # 텔레그램과 같은 내용을 GitHub 실행 기록에도 남김
        from krx_alerts import send
        send("🤖 <b>한투 모의 자동매매</b> " + f"({now:%m-%d %H:%M})\n" + "\n".join(out))
