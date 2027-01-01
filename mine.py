"""내 코인 지키미 (12/26) — 엉아가 직접 산 코인을 봇이 손절·익절·본전 올리기로 대신 관리 (빗썸만)

텔레그램 봇에게 이렇게 보내면 돼요 (1분~10분 안에 답이 와요):
  관리 ME 46 60          → 내용을 먼저 보여 줌 → "확인"을 보내야 실제로 시작 (목표가에 지정가 매도를 걸어 둠) · "취소"면 안 함
  관리 ME 46 60 본전 55   → 55에 닿으면 손절선을 평단으로 올림 (안 쓰면 평단과 목표의 가운데에서 올림)
  관리 ME 46 60 본전 끔   → 본전 올리기 안 씀
  관리 ME 46 60 바로      → 확인 없이 바로 시작 (손절·목표가 주문 바로 걸기)
  관리 ME 46 60 반 53     → 12/29: 53에 절반 팔고(지정가) → 팔리면 나머지는 손절선을 평단으로 올려 본전 지키며 60까지
  목록                    → 관리 중인 코인 보기
  해제 ME                 → 관리 그만 (목표가 매도 주문만 취소, 코인은 그대로)

규칙
  · 수량 = 등록할 때 빗썸에 있는 그 코인 전부 (주문에 묶이지 않은 것) · 평단 = 빗썸 평균 매수가
  · 손절: 1분마다 공개 시세로 확인 → 손절선 이하면 목표가 주문 취소 → 시장가 매도 → 팔렸는지 확인
  · 본전: 본전 가격에 한 번이라도 닿으면 손절선을 평단(+0.3%, 수수료)으로 올림 (내려가지 않음)
  · 목표: 지정가 매도가 거래소에 걸려 있어서 봇이 멈춰도 팔림 · 목표가 근처면 5분마다 체결 확인
  · 봇 자동매매가 들고 있는 코인과 같은 코인은 등록 안 함 (수량이 섞이지 않게)
  · 거래소 요청(Fixie)은 등록·해제·팔 때·목표가 근처 체결 확인 때만 씀 (평소 시세 확인은 공개 시세)
"""
import os
import re
import time
from datetime import datetime, timedelta

import alerts
import coin_trade as ct

FEE_PAD = 0.003
# 스위치: GitHub Secrets에 MINE_ON = 1 이 있을 때만 켜짐. 없거나 다른 값이면 명령도 안 읽고 아무것도 안 함
ON = os.environ.get("MINE_ON", "").strip() == "1"


def _now():
    return datetime.now(ct.KST).replace(tzinfo=None)


def _n(v):
    return alerts.n(v)


def _pct(a, b):
    return f"{(a / b - 1) * 100:+.1f}%" if b else "-"


def _line(m):
    be = ("끔" if m.get("beOff") else ("✅ 올림 (손절=평단)" if m.get("beDone") else f"{_n(m['be'])} 닿으면 평단으로"))
    if m.get("half"):
        be = ("✅ 절반 팔림 → 나머지 손절=평단" if m.get("halfDone") else f"{_n(m['half'])}에 절반 팔면 나머지는 평단으로")
    return (f"<b>{m['name']}</b> ({m['market'][4:]}) · {ct._num(m['qty'])}개 · 평단 {_n(m['avg'])}\n"
            f"  손절 {_n(m['stop'])} ({_pct(m['stop'], m['avg'])}) · 목표 {_n(m['target'])} ({_pct(m['target'], m['avg'])}) · 본전 {be}")


def _names():
    try:
        import scanner
        return dict(scanner.krw_markets())
    except Exception:
        return {}


# ───────────── 텔레그램 명령 읽기 ─────────────
def commands(st, msgs):
    """getUpdates를 '확인'(offset) 없이 읽고, 처리한 메시지 번호는 기록에 남겨 같은 명령을 두 번 하지 않게"""
    if not ON or ct.UP or not alerts.TOKEN or not alerts.CHAT:
        return
    got = alerts.tg("getUpdates", timeout=0, allowed_updates='["message"]')
    if not got.get("ok"):
        return
    seen = st.setdefault("mineSeen", 0)
    cutoff = time.time() - 1800      # 30분 넘은 명령은 무시 (오래된 걸 갑자기 실행하지 않게)
    for u in got.get("result", []):
        uid = u.get("update_id", 0)
        msg = u.get("message") or {}
        if uid <= seen or str((msg.get("chat") or {}).get("id")) != alerts.CHAT:
            continue
        st["mineSeen"] = seen = uid
        if msg.get("date", 0) < cutoff:
            continue
        txt = (msg.get("text") or "").strip()
        try:
            out = handle(st, txt)
        except Exception as e:
            out = f"⚠️ 명령 처리 중 오류: {str(e)[:150]}"
        if out:
            msgs.append(out)


def handle(st, txt):
    t = txt.replace("/", " ").strip()
    if t in ("재개", "자동매매 재개"):       # 1/1 안전장치 풀기 — 그 뒤 손익·연속 손해는 지금부터 다시 셈
        h = st.pop("halt", None)
        if not h:
            return "🤖 자동매매는 멈춰 있지 않아요 (지금도 사고 있어요)"
        st["haltBase"] = dict(after=h.get("last", ""), total=h.get("total", 0), at=time.strftime("%Y-%m-%d %H:%M"))
        return f"▶️ <b>자동매매 다시 시작</b>\n멈췄던 이유: {h.get('why')}\n이제부터 연속 손해·손익은 지금 기준으로 다시 세요"
    if t in ("멈춤", "자동매매 멈춤"):
        if st.get("halt"):
            return "🛑 이미 멈춰 있어요. 다시 하려면 <code>재개</code>"
        st["halt"] = dict(at=time.strftime("%Y-%m-%d %H:%M"), why="엉아가 직접 멈춤", last=(st.get("haltBase") or {}).get("after", ""),
                          total=(st.get("haltBase") or {}).get("total", 0))
        return "🛑 <b>자동매매 새 매수 멈춤</b> (들고 있는 건 그대로 관리) · 다시 하려면 <code>재개</code>"
    if t in ("상태", "자동매매 상태"):
        h = st.get("halt")
        return f"🛑 멈춤 중 · 이유: {h.get('why')} ({h.get('at')}) · 다시 하려면 <code>재개</code>" if h else "▶️ 자동매매 사는 중이에요"
    if re.fullmatch(r"(목록|관리목록|내코인)", t):
        mine = st.get("mine", [])
        return ("🛡️ <b>내 코인 지키미 · 관리 중</b>\n" + "\n".join(_line(m) for m in mine)) if mine else \
            "🛡️ 관리 중인 코인이 없어요\n등록: <code>관리 ME 46 60</code> (손절 46 · 목표 60)"
    m = re.fullmatch(r"해제\s+([A-Za-z0-9]+)", t)
    if m:
        return release(st, m.group(1).upper())
    if t in ("확인", "확인함"):
        pd = st.pop("minePending", None)
        if not pd:
            return "🛡️ 확인할 등록이 없어요. 먼저 <code>관리 ME 46 60</code>처럼 보내 주세요"
        if time.time() - pd["at"] > 1200:
            return f"🛡️ {pd['sym']} 등록 확인 시간(20분)이 지났어요. 다시 <code>관리 …</code>부터 보내 주세요"
        return register(st, pd["sym"], pd["stop"], pd["target"], pd["be"], pd["beOff"], half=pd.get("half"))
    if t in ("취소", "등록취소"):
        pd = st.pop("minePending", None)
        return f"🛡️ {pd['sym']} 등록을 취소했어요 (주문 안 걸었어요)" if pd else "🛡️ 취소할 등록이 없어요"
    m = re.fullmatch(r"관리\s+([A-Za-z0-9]+)\s+([\d.,]+)\s+([\d.,]+)(?:\s+반\s*([\d.,]+))?(?:\s+본전\s*(끔|[\d.,]+))?(\s+바로)?", t)
    if m:
        f = lambda s: float(s.replace(",", ""))
        be = m.group(5)
        sym, stop, target = m.group(1).upper(), f(m.group(2)), f(m.group(3))
        half = f(m.group(4)) if m.group(4) else None
        bep, off = (None if be in (None, "끔") else f(be)), be == "끔"
        if m.group(6):                      # 끝에 '바로'를 붙이면 확인 없이 바로 시작
            return register(st, sym, stop, target, bep, off, half=half)
        out = register(st, sym, stop, target, bep, off, dry=True, half=half)
        if out.startswith("🛡️ <b>등록 확인"):
            st["minePending"] = dict(sym=sym, stop=stop, target=target, be=bep, beOff=off, half=half, at=time.time())
        return out
    if t.startswith(("관리", "해제")):
        return ("🛡️ 명령 모양이 달라요. 이렇게 보내 주세요\n"
                "<code>관리 ME 46 60</code> → 손절 46 · 목표 60\n<code>관리 ME 46 60 본전 55</code>\n"
                "<code>관리 ME 46 60 반 53</code> → 53에 절반 팔고 나머지는 본전 지키며 60까지\n"
                "<code>목록</code> · <code>해제 ME</code>")
    return None


# ───────────── 등록 · 해제 ─────────────
def register(st, sym, stop, target, be=None, be_off=False, dry=False, half=None):
    market = "KRW-" + sym
    mine = st.setdefault("mine", [])
    if any(x["market"] == market for x in mine):
        return f"🛡️ {sym}는 이미 관리 중이에요. 바꾸려면 먼저 <code>해제 {sym}</code> 하고 다시 등록해 주세요"
    if any(it.get("market") == market and it.get("state") in ("hold", "buy") for it in st.get("auto", []) + st.get("tlauto", []) + st.get("dayauto", []) + st.get("swauto", [])):
        return f"🛡️ {sym}는 봇 자동매매가 들고 있는 코인이라 등록 안 해요 (수량이 섞이지 않게)"
    price = ct._prices([market]).get(market)
    if not price:
        return f"🛡️ {ct.NAME}에서 {sym} 시세를 못 찾았어요 (영문 이름 확인)"
    if not (stop < price < target):
        return (f"🛡️ 가격 순서가 안 맞아요: 손절 {_n(stop)} &lt; 지금가 {_n(price)} &lt; 목표 {_n(target)} 이어야 해요"
                + ("\n지금가가 이미 손절선 아래예요 — 앱에서 직접 판단해 주세요" if price <= stop else ""))
    name = _names().get(market, sym)
    if not ct.LIVE:
        return f"🛡️ 자동매매가 연습 모드라 실제 주문은 못 걸어요 ({sym} 등록 안 함)"
    acc = ct.accounts().get(sym) or {}
    qty = float(acc.get("balance") or 0)                    # 주문에 묶이지 않은 수량
    avg = float(acc.get("avg_buy_price") or 0) or price
    if qty * price < 5000:
        locked = float(acc.get("locked") or 0)
        return (f"🛡️ {sym} 팔 수 있는 수량이 없어요 (보유 {ct._num(qty)}개"
                + (f", 주문에 묶인 {ct._num(locked)}개 — 앱에서 기존 매도 주문을 취소하고 다시 등록해 주세요" if locked else "") + ")")
    qty = int(qty * 1e8) / 1e8
    if half is not None:                  # 12/29: 절반 익절 뒤 본전 — 본전 올리기는 '절반 팔림'으로 대신함
        if not (price < half < target):
            return f"🛡️ 절반 팔 가격은 지금가 {_n(price)}보다 높고 목표 {_n(target)}보다 낮아야 해요"
        hq = int(qty / 2 * 1e8) / 1e8
        if hq * half < 5500 or (qty - hq) * target < 5500:
            return f"🛡️ 절반씩 나누면 최소 주문(5천 원)보다 작아져요 (보유 약 {qty * price:,.0f}원)"
        be, be_off = None, True
    be_px = None if be_off else (be or (avg + (target - avg) / 2 if target > avg else None))
    if dry:
        prev = dict(market=market, name=name, qty=qty, avg=avg, stop=stop, target=target, be=be_px, beOff=be_off or be_px is None, half=half)
        plan = (f"<b>{_n(half)}에 {ct._num(hq)}개(절반)</b> · <b>{_n(target)}에 나머지 {ct._num(qty - hq)}개</b> 지정가 매도를 걸고, 절반이 팔리면 나머지 손절선을 평단으로 올려요"
                if half else f"목표가 {_n(target)}에 <b>{ct._num(qty)}개 전부</b> 지정가 매도를 걸고")
        return ("🛡️ <b>등록 확인</b> — 아직 주문 안 걸었어요\n" + _line(prev) + f"\n지금가 {_n(price)} · 금액 약 {qty * price:,.0f}원\n"
                f"이대로면 {plan}, 손절선 아래로 가면 시장가로 팔아요\n"
                "👉 맞으면 <code>확인</code>, 아니면 <code>취소</code> (20분 안에)" + f"\n다음부터 확인 없이 하려면 끝에 <code>바로</code>: <code>관리 {sym} {_n(stop)} {_n(target)}{(" 반 " + _n(half)) if half else ""} 바로</code>")
    tps, hpx = [], None
    ts = int(time.time())                 # 12/29: 주문 이름이 겹치면 빗썸이 거절함(해제 뒤 다시 등록할 때) → 시각을 붙여 매번 다르게
    if half:
        oh, hpx = ct.limit_order(market, "ask", half, hq, f"mineh-{sym}-{ts}")
        tps.append(dict(id=ct._oid(oh), half=True))
    try:
        o, tp = ct.limit_order(market, "ask", target, qty - hq if half else qty, f"mine-{sym}-{ts}")
    except Exception:
        if half:                          # 목표가 주문이 실패하면 절반 주문도 취소 (주문이 혼자 남지 않게)
            try:
                ct.cancel(tps[0]["id"])
            except Exception:
                pass
        raise
    tps.append(dict(id=ct._oid(o)))
    item = dict(market=market, name=name, qty=qty, avg=avg, stop=stop, stop0=stop, target=tp, be=be_px, beOff=be_off or be_px is None,
                tps=tps, entry=avg, added=f"{_now():%Y-%m-%d %H:%M}", half=hpx)
    mine.append(item)
    return ("🛡️ <b>관리 시작</b>\n" + _line(item) + f"\n지금가 {_n(price)} · "
            + (f"{_n(hpx)}에 절반 · {_n(tp)}에 나머지 지정가 매도 걸었어요\n" if half else f"목표가 {_n(tp)}에 지정가 매도 걸었어요\n")
            + "손절선 아래로 내려가면 1분 안에 시장가로 팔아요")


def release(st, sym):
    market = "KRW-" + sym
    mine = st.get("mine", [])
    it = next((x for x in mine if x["market"] == market), None)
    if not it:
        return f"🛡️ {sym}는 관리 중이 아니에요"
    note = ""
    for t in it.get("tps", []):
        try:
            o = ct.get_order(t["id"])
            if o.get("state") == "wait":
                ct.cancel(t["id"])
                note = "목표가 매도 주문 취소했어요"
            elif o.get("state") == "done":
                note = "목표가 매도는 이미 체결돼 있었어요"
        except Exception as e:
            note = f"목표가 주문 확인 실패({str(e)[:60]}) — 앱 미체결 주문을 확인해 주세요"
    st["mine"] = [x for x in mine if x is not it]
    return f"🛡️ {it['name']} 관리 해제 · {note} · 코인은 그대로 있어요"


# ───────────── 1분마다 지키기 ─────────────
def guard(st, msgs, price_fn=None):
    mine = st.get("mine", [])
    if not ON or not mine:
        return
    now = _now()
    px = (price_fn or ct._prices)(sorted({m["market"] for m in mine}))
    keep = []
    for it in mine:
        p = px.get(it["market"])
        if not p:
            keep.append(it)
            continue
        # 본전 올리기 (한 번 올리면 안 내림)
        if not it.get("beOff") and not it.get("beDone") and it.get("be") and p >= it["be"]:
            it["beDone"] = True
            new = max(it["stop"], it["avg"] * (1 + FEE_PAD))
            if new < p:
                it["stop"] = new
                msgs.append(f"🛡️ {it['name']} {_n(it['be'])} 닿음 → 손절선을 평단 {_n(new)}으로 올렸어요 (이제 최소 본전)")
        # 12/29 절반 가격 근처: 5분마다 체결 확인 → 팔렸으면 나머지 손절선을 평단으로
        if it.get("half") and not it.get("halfDone") and p >= it["half"] * 0.995:
            last = it.get("hchk") or ""
            if not last or now - datetime.strptime(last, "%Y-%m-%d %H:%M") >= timedelta(minutes=5):
                it["hchk"] = f"{now:%Y-%m-%d %H:%M}"
                try:
                    o = ct.get_order(it["tps"][0]["id"])
                    if o.get("state") == "done":
                        it["halfDone"] = it["beDone"] = True
                        new = max(it["stop"], it["avg"] * (1 + FEE_PAD))
                        if new < p:
                            it["stop"] = new
                        msgs.append(f"💰 {it['name']} 절반 {_n(it['half'])}에 팔렸어요 ({_pct(it['half'], it['avg'])}) → 나머지 손절선을 평단 {_n(it['stop'])}으로 올렸어요 (목표 {_n(it['target'])})")
                except Exception as e:
                    print("절반 체결 확인 실패", type(e).__name__)
        # 목표가 근처: 5분마다 체결 확인
        if p >= it["target"] * 0.995:
            last = it.get("tchk") or ""
            if not last or now - datetime.strptime(last, "%Y-%m-%d %H:%M") >= timedelta(minutes=5):
                it["tchk"] = f"{now:%Y-%m-%d %H:%M}"
                try:
                    o = ct.get_order(it["tps"][-1]["id"])
                    if o.get("state") == "done":
                        msgs.append(f"🎉 {it['name']} 목표가 {_n(it['target'])} 매도 완료 ({_pct(it['target'], it['avg'])}) · 관리 끝")
                        continue
                except Exception as e:
                    print("목표 체결 확인 실패", type(e).__name__)
        # 손절 (또는 지난번에 다 못 판 경우 계속)
        if p <= it["stop"] or it.get("closing"):
            try:
                done, q, info = ct.close_pos(it, p)
            except Exception as e:
                done, q, info = False, 0, str(e)[:120]
            if not done:
                ct._fail(it, msgs, info)
                keep.append(it)
                continue
            if q == 0 and "이미 취소" in info:
                msgs.append(f"🛡️ {it['name']} 목표가 매도 주문이 앱에서 취소돼 있어서 관리를 끝냈어요 (팔지 않음) · 코인 확인해 주세요")
                continue
            why = ("절반 판 뒤 본전 지키기" if it.get("halfDone") else "본전 지키기") if it.get("beDone") and it["stop"] > it["stop0"] else "손절"
            msgs.append(f"{'🔒' if why == '본전 지키기' else '🔴'} {it['name']} {why} 매도 · 지금가 {_n(p)} ({_pct(p, it['avg'])}) · {info} · 관리 끝")
            continue
        keep.append(it)
    st["mine"] = keep
