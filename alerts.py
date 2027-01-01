"""텔레그램 신호 알림 — GitHub Actions가 매시 정각 직후에 실행

- 단타·급등주: 방금 마감된 1시간봉 기준 신호를 스캐너와 똑같은 규칙으로 찾아서 보냄
- 스윙: 새 일봉이 마감된 뒤 첫 실행에서 신호를 보냄 (같은 신호는 한 번만)
- 비트코인 24시간 -2% 이하로 처음 내려가면 "급등주 정리" 경고를 한 번 보냄
- 보낸 기록은 alerts_state.json (GitHub Actions 캐시)에 남겨서 같은 알림을 두 번 안 보냄

환경 변수: TELEGRAM_TOKEN (필수), TELEGRAM_CHAT_ID (없으면 봇에 말 건 채팅을 찾아서 알려줌)
"""
import json
import os
import sys
import traceback
from datetime import datetime, timedelta

import requests

import daytrade as dt
import coin_trade
import paper
import pump
import swing
import tl_alert
from scanner import KST, UPBIT, EX_NAME

STATE = "alerts_state_upbit.json" if UPBIT else "alerts_state.json"
TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
CHAT = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
APP = os.environ.get("APP_URL") or ("https://upbit-fan-scanner.onrender.com" if UPBIT else "https://bithumb-fan-scanner.onrender.com")
TAG = f"[{EX_NAME}] "


def tg(method, **data):
    r = requests.post(f"https://api.telegram.org/bot{TOKEN}/{method}", data=data, timeout=20)
    return r.json()


# 12/25 엉아: 한 텔레그램에 너무 많이 와서 헷갈림 → 업비트(연습 모드) 알림은 안 보냄 (기록·모의는 계속 쌓임 · 다시 켜려면 UPBIT_TG=1)
MUTE = UPBIT and os.environ.get("UPBIT_TG", "") != "1"


def send(text, chat=None):
    if MUTE:
        print("업비트 알림 안 보냄(꺼 둠):", text.replace("\n", " | ")[:200])
        return {"ok": True, "muted": True}
    out = tg("sendMessage", chat_id=chat or CHAT, text=TAG + text, parse_mode="HTML", disable_web_page_preview="true")
    if not out.get("ok"):
        print("텔레그램 전송 실패:", out)
    return out


def coin(r):
    """코인 이름을 빗썸 거래 화면 링크로"""
    sym = r.get("symbol") or str(r.get("market", "")).replace("KRW-", "")
    url = f"https://upbit.com/exchange?code=CRIX.UPBIT.KRW-{sym}" if UPBIT else f"https://m.bithumb.com/react/trade/order/{sym}-KRW"
    return f'<a href="{url}">{r["name"]}</a>'


def n(v):
    if v is None:
        return "-"
    v = float(v)
    if v >= 100:
        return f"{v:,.0f}"
    if v >= 1:
        return f"{v:,.2f}".rstrip("0").rstrip(".")
    return f"{v:.6g}"


def pct(a, b):
    return f"{(a / b - 1) * 100:+.1f}%"


def load():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def restore(st):
    """12/22 빗썸 실전: 기록(캐시)이 없어지거나 예전 것이 불러와지면, 봇이 들고 있는 코인을 잊어서 손절을 못 함
    → 매시간 잠가서 저장해 둔 live-data 백업이 더 새것이면 자동매매 목록만 그걸로 되돌림"""
    if UPBIT or not coin_trade.LIVE:
        return []
    try:
        import live_record
        import tempfile
        bk = (live_record.load_prev(live_record.password(), tempfile.mkdtemp()) or {}).get("bot") or {}
    except Exception as e:
        print("백업 확인 실패", type(e).__name__)
        return []
    if bk.get("savedAt", "") > st.get("savedAt", ""):
        auto, gone = [], 0
        for it in bk.get("auto", []):
            # 12/22: 백업 뒤에 이미 정리한 자리일 수 있음 → 익절 주문이 이미 끝났거나(팔림) 취소돼 있으면(봇이 정리하며 취소) 되살리지 않음
            # (안 그러면 엉아가 따로 가진 같은 코인을 봇 것으로 알고 팔 수 있음)
            ids = [t["id"] for t in it.get("tps", []) if t.get("id")]
            if it.get("state") == "hold" and ids:
                try:
                    if all(coin_trade.get_order(i).get("state") != "wait" for i in ids):
                        gone += 1
                        continue
                except Exception:
                    pass
            auto.append(it)
        st["auto"] = auto
        if "tlauto" in bk:                   # 12/26 추세선 실전 목록도 같이 (이미 익절·취소된 것은 빼고)
            tla = []
            for it in bk.get("tlauto", []):
                ids = [t["id"] for t in it.get("tps", []) if t.get("id")]
                if it.get("state") == "hold" and ids:
                    try:
                        if all(coin_trade.get_order(i).get("state") != "wait" for i in ids):
                            gone += 1
                            continue
                    except Exception:
                        pass
                tla.append(it)
            st["tlauto"] = tla
        if "dayauto" in bk:                  # 12/27 단타 실전 목록도 (이미 익절·취소된 것은 빼고)
            dla = []
            for it in bk.get("dayauto", []):
                ids = [t["id"] for t in it.get("tps", []) if t.get("id")]
                if it.get("state") == "hold" and ids:
                    try:
                        if all(coin_trade.get_order(i).get("state") != "wait" for i in ids):
                            gone += 1
                            continue
                    except Exception:
                        pass
                dla.append(it)
            st["dayauto"] = dla
        if "swauto" in bk:                   # 12/28 스윙 실전 목록도 (익절 주문이 없으니 그대로)
            st["swauto"] = bk.get("swauto", [])
        for k in ("halt", "haltBase"):        # 1/1 안전장치 상태도 (멈춘 게 풀려 버리지 않게)
            if bk.get(k):
                st[k] = bk[k]
            if bk.get("swrec"):
                st["swrec"] = bk["swrec"]
        if "mine" in bk:                     # 12/26 내 코인 지키미 목록도 (목표가 주문이 이미 끝났거나 취소됐으면 뺌)
            mn = []
            for it in bk.get("mine", []):
                try:
                    if coin_trade.get_order(it["tps"][0]["id"]).get("state") != "wait":
                        gone += 1
                        continue
                except Exception:
                    pass
                mn.append(it)
            st["mine"] = mn
        st["seenBuy"] = sorted(set(st.get("seenBuy") or []) | set(bk.get("seenBuy") or []))
        st["keyOk"] = True
        return [f"🛟 빗썸 자동매매 기록을 백업({bk['savedAt']})으로 되돌렸어요 · 지켜보는 코인·주문 {len(auto)}개"
                + (f" (이미 정리된 {gone}개는 뺐어요)" if gone else "") + "\n(저장 기록이 예전 것으로 불러와져서 바로잡았어요)"]
    return []


def save(st):
    st["savedAt"] = datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S")
    sent = st.get("sent", {})
    if len(sent) > 400:   # 오래된 기록 정리
        st["sent"] = dict(sorted(sent.items(), key=lambda kv: kv[1])[-300:])
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)


def once(st, key):
    sent = st.setdefault("sent", {})
    if key in sent:
        return False
    sent[key] = datetime.now(KST).strftime("%Y-%m-%d %H:%M")
    return True


def find_chat():
    """TELEGRAM_CHAT_ID가 없을 때: 봇에게 말을 건 채팅을 찾아서 그 채팅에 ID를 알려줌"""
    got = tg("getUpdates")
    if not got.get("ok"):
        print("텔레그램 응답 오류:", got.get("error_code"), got.get("description"),
              "→ 토큰이 틀렸거나 바뀌기 전 토큰이에요. GitHub Secrets의 TELEGRAM_TOKEN을 새 토큰으로 다시 저장해 주세요.")
        return
    me = tg("getMe").get("result", {})
    print("연결된 봇:", "@" + str(me.get("username")))
    ups = got.get("result", [])
    chats = [u.get("message", {}).get("chat", {}).get("id") for u in ups if u.get("message")]
    chats = [c for c in chats if c]
    if not chats:
        print("봇에게 먼저 아무 메시지나 보내주세요 (예: 안녕). 그다음 다시 실행하면 채팅 ID를 알려줘요.")
        return
    cid = chats[-1]
    send(f"✅ 연결됐어요!\n\n채팅 ID: <code>{cid}</code>\n\n이 숫자를 GitHub Secrets에 <b>TELEGRAM_CHAT_ID</b> 이름으로 저장하면 알림이 시작돼요.", chat=cid)
    print("채팅 ID:", cid)


# ───────────── 단타 ─────────────
def day_alerts(st, now):
    pre = []
    try:                                       # 12/27: ⚡ 단타 실전 — 산 주문 체결·익절 확인 (매시간, 주말·밤에도)
        import day_trade
        day_trade.run(st, now, pre)
    except Exception as e:
        pre.append(f"⚠️ ⚡ 단타 자동매매 확인 오류: {e}")
    if now.isoweekday() >= 6 or not (6 <= now.hour < dt.DEFAULTS["hourTo"] + 1):   # 12/28 빗썸: 밤 11시 전 알림까지 (업비트는 저녁 7시 전)
        return pre
    res = dt.scan({})
    p = res.get("params") or {}
    rr, buf, tb = p.get("rr", 1.5), p.get("limitBuffer", 0.5), p.get("triggerBars", 2)
    wait = p.get("limitWait", 3)
    msgs = []
    for r in res.get("rows", []):
        if not (r.get("status") and not r.get("momo") and r.get("stop") and r.get("signalTime")):
            continue
        # 12/25: 고가 돌파 전(⏳ 애매해요)엔 안 보냄 — 마감된 봉이 신호봉 고가를 넘었을 때(스캐너 ✅와 같은 기준)만 보냄
        n_ = r.get("barsAfter") or 0
        hi = r.get("highAfter")
        if hi is None or hi <= r["entry"] or n_ > tb + wait:
            continue
        # 12/25 오후: 고가를 꼬리로만 찔렀다가 다시 아래로 마감했으면(가짜 돌파) 안 보냄 — 스캐너도 같은 기준
        if r.get("close") is not None and r["close"] < r["entry"]:
            continue
        if not once(st, f"dayGo|{r['market']}|{r['signalTime']}"):
            continue
        trig = r["entry"]
        lim = trig * (1 + buf / 100)
        stop = r["stop"]
        tgt = lim + (lim - stop) * rr
        now_p = r.get("close")
        where = (f"· 지금가 {n(now_p)}원 — 지정가보다 위라 내려와야 체결돼요\n" if now_p and now_p > lim
                 else f"· 지금가 {n(now_p)}원\n" if now_p else "")
        msgs.append(
            f"✅ <b>단타 매수 자리 · {coin(r)}</b> ({r['symbol']}) — {r['status']}\n"
            f"신호봉 {str(r['signalTime'])[5:16].replace('T', ' ')} · 고가 <b>{n(trig)}</b>원 돌파 확인\n"
            f"· 진입가 <b>{n(lim)}</b>원 이하 (지정가)\n"
            + where +
            f"· 손절가 {n(stop)}원 ({pct(stop, lim)})\n"
            f"· 익절가 {n(tgt)}원 ({pct(tgt, lim)})\n"
            f"비트 1시간 EMA20 대비 {res.get('btcGap', 0) or 0:+.1f}%")
        try:                                   # 12/27: ⚡ 단타 실전 매수 (같은 신호 · 한 번 10만 · 원화 있는 만큼)
            import day_trade
            day_trade.on_entry(st, r, lim, stop, tgt, now, msgs)
        except Exception as e:
            msgs.append(f"⚠️ ⚡ 단타 자동매수 오류: {e}")
    return pre + msgs


# ───────────── 급등주 ─────────────
def pump_alerts(st, now):
    msgs = []
    res = pump.live({})
    b24 = res.get("btc24")
    # 비트코인 급락 경고 (처음 -2% 아래로 내려갈 때 한 번)
    bad = b24 is not None and b24 <= -2
    if bad and not st.get("btcBad"):
        msgs.append(f"🚨 <b>비트코인 24시간 {b24:+.1f}%</b> (−2% 이하)\n급등주로 산 코인이 있으면 지금 정리하세요. 급등주 신규 매수도 쉬어요.")
    if not bad and st.get("btcBad"):
        msgs.append(f"✅ 비트코인 24시간 {b24:+.1f}% — −2% 위로 회복했어요. 급등주 매수 다시 가능해요.")
    st["btcBad"] = bad
    # 12/23: 하루 기록 (검사 횟수·쉰 이유·아깝게 빠진 코인) → 밤 23시에 하루 요약 알림 (봇이 살아서 찾고 있는지 보이게)
    day = now.strftime("%Y-%m-%d")
    D = st.get("pday") or {}
    if D.get("date") != day:
        D = dict(date=day, scans=0, btcOff=0, sig=0, near={})
    rows = res.get("rows", [])
    if res.get("mkt"):
        print("시장 분위기:", {k: res["mkt"].get(k) for k in ("alt7", "hot7", "btc50", "n")}, "→", res["mkt"].get("block") or "괜찮음")
    print(f"급등주 검사: 코인 {len(rows)}개 · 조건 맞음 {sum(1 for r in rows if r.get('core'))}개"
          f" (경고로 빠짐 {sum(1 for r in rows if r.get('core') and r.get('warn'))}) · 비트 24시간 {b24}")
    in_hours = now.isoweekday() < 6 and 6 <= now.hour < 23 and not (UPBIT and 12 <= now.hour < 15)
    if in_hours:
        D["scans"] += 1
        D["btcOff"] += 1 if bad else 0
        mk_ = res.get("mkt") or {}
        if mk_.get("block"):
            D["mktOff"] = D.get("mktOff", 0) + 1
            D["mktWhy"] = mk_["block"][0][:60]
        for r in rows:
            if r.get("core") and r.get("warn"):
                D["near"][r.get("symbol") or r["market"]] = str(r.get("warn"))[:40]
    if res.get("pool"):
        D["pool"] = res["pool"].get("buyable")
        D["nFail"] = D.get("nFail", 0) + (res["pool"].get("nFail") or 0)
    st["pday"] = D
    # 12/21 빗썸은 낮 12~15시도 삼 (편향 뺀 백테에서 그 시간 신호가 좋았음) · 업비트는 그대로 12~15시 쉼
    rest = UPBIT and 12 <= now.hour < 15
    if bad or now.isoweekday() >= 6 or not (6 <= now.hour < 23) or rest:
        return msgs
    top = [r for r in res.get("rows", []) if r.get("core") and not r.get("warn")]
    top.sort(key=lambda r: -(r.get("volRatio") or 0))
    for r in top[:res.get("params", {}).get("maxShow", 5)]:
        if not once(st, f"pump|{r['market']}|{now.strftime('%Y-%m-%d')}"):   # 같은 코인은 하루 한 번만
            continue
        buf = res.get("buf", 0.5)
        buy = r["close"] * (1 + buf / 100)
        # 12/19 텔레그램 모의매매: 알림 보낸 후보를 규칙대로 따라가며 체결·🔒/✂️·매도 때 알려줌
        big = res.get("bigRsi") and (r.get("rsi") or 0) >= res["bigRsi"]
        lk = res.get("lock") or [None, None]
        pp = dict(
            id=f"{r['market']}|{r['time']}", kind="pump", market=r["market"], name=r.get("name"), symbol=r.get("symbol"),
            signalTime=r["time"], limit=buy, amount=(1000000 if big else 500000) if UPBIT else 1500000,
            wait=res.get("wait", 3), stopPct=5, tgtPct=res.get("tgt", 15), halfPct=res.get("half"), lockAt=lk[0], lockPct=lk[1],
            chkH=12, chkPct=3, maxH=72)
        bear = (res.get("bear") or {}) if (res.get("bear") or {}).get("on") else None
        if bear:     # 12/31 🐻 비트 50일선 아래(하락장): 반만 사고 -3%에 나머지 반 · 평균 -5% 손절 · +5%→+2% 지키기
            pp.update(split=bear["split"], lockAt=bear["lock"][0], lockPct=bear["lock"][1], bear=True)
        st.setdefault("ppaper", []).append(pp)
        AUTO_NEW.append((r, buy, bool(big), pp))
        st["pday"]["sig"] = st["pday"].get("sig", 0) + 1
        msgs.append(
            f"🚀 <b>급등주 후보 · {coin(r)}</b> ({r['symbol']})"
            + (f" · {r['recent']['hours']}시간 전 신호" if r.get("recent") else "") + "\n"
            f"· 진입가 <b>{n(buy)}</b>원 이하 (지정가 = 종가 {buf:+g}%, {res.get("wait", 3)}시간 유지)\n"
            + (f"· 금액 <b>{'100만 원 (RSI 70↑ 강한 신호)' if (r.get('rsi') or 0) >= res['bigRsi'] else '50만 원'}</b>\n" if res.get("bigRsi") else "")
            + f"· 손절가 {n((buy + buy * (1 - bear['split'] / 100)) / 2 * 0.95) if bear else n(buy * 0.95)}원 ({'두 번 산 평균 -5%' if bear else '-5%'}) · 익절가 {n(buy * (1 + res.get("tgt", 15) / 100))}원 (+{res.get("tgt", 15)}%)\n"
            + (f"· ✂️ <b>+{res['half']}% {n(buy * (1 + res['half'] / 100))}원에서 절반 팔기</b> → 나머지는 산 가격 아래로 오면 정리\n" if res.get("half") else "")
            + (f"· 🔒 <b>+{res['lock'][0]}% {n(buy * (1 + res['lock'][0] / 100))}원 넘으면</b> 그 뒤엔 {n(buy * (1 + res['lock'][1] / 100))}원(+{res['lock'][1]}%) 아래로 오면 정리\n" if res.get("lock") and not bear else "")
            + (f"· 🐻 <b>하락장 모드</b> (비트 50일선 {res['mkt']['btc50']:+.1f}%): <b>반만</b> 사고 {n(buy * (1 - bear['split'] / 100))}원(-{bear['split']}%)에 나머지 반 · 손절은 평균 -5% · "
               f"🔒 +{bear['lock'][0]}% 넘으면 +{bear['lock'][1]}% 지키기 · 손절 뒤 재매수 안 함\n" if bear else "")
            + f"· 12시간 안에 {n(buy * 1.03)}원(+3%) 못 넘으면 정리 · 3일 지나면 정리\n"
            f"거래대금 7일 평균의 {r.get('volRatio') or 0:.1f}배 · RSI {r.get('rsi') or 0:.0f} · 비트 24시간 {b24 or 0:+.1f}%")
    return msgs


# ───────────── 급등주 모의매매 따라가기 ─────────────
PRES = {}      # 이번 시간 모의 계산 결과 (자동매매가 같이 씀)
AUTO_NEW = []  # 이번 시간 새 급등주 후보 (자동매매 매수용)


def auto_alerts(st, now):
    """빗썸·업비트 급등주 자동매매 (연습/실전) — 체결·익절·정리 확인, 그다음 새 후보 매수"""
    msgs = []
    if st.get("btcBad"):                       # 12/25: 비트코인 24시간 -2%↓면 ♻️ 재매수 기다리는 주문 취소 (백테스트와 같게)
        coin_trade.cancel_rebuys(st, msgs, "비트코인 24시간 -2% 아래")
    coin_trade.run(st, now, PRES, msgs)
    for r, buy, big, pp in AUTO_NEW:
        coin_trade.on_signal(st, r, buy, now, msgs, big, pp)
    AUTO_NEW.clear()
    return msgs

DONE_ICON = {"익절": "🎉", "+3% 지키기": "🔒", "손절": "🔴", "손절필요(비트코인 급락)": "🚨", "지표 발표 전 정리": "📅",
             "힘없어 정리": "😐", "3일 정리": "⏰"}


def ppaper_alerts(st, now):
    """알림 보낸 급등주 후보를 모의로 따라가며: 체결 · 🔒 +7% 넘음(빗썸) · ✂️ +10% 절반(업비트) · 매도 결과"""
    msgs, keep = [], []
    PRES.clear()
    lst = st.get("ppaper", [])
    if not lst:
        return msgs
    res = {x["id"]: x for x in paper.check(lst).get("results", [])}
    PRES.update(res)
    w = lambda v: ("+" if v >= 0 else "") + f"{round(v):,}원"
    for t in lst:
        u = res.get(t["id"]) or {}
        s = u.get("status", "")
        nm = f"{t.get('name') or t['market']} ({t.get('symbol') or ''})"
        if t.get("re"):
            nm = "♻️ 재매수 · " + nm
        if t.get("re") and s == "주문 대기" and st.get("btcBad"):   # 재매수 기다리는 중 비트코인 급락(-2%↓)이면 취소
            msgs.append(f"🧪 모의 · {nm}\n✋ 비트코인 24시간 -2% 아래라 재매수 취소했어요")
            continue
        if s in ("주문 대기", "", "오류", "신호봉을 못 찾음"):
            keep.append(t)
            continue
        if s in ("미체결 취소", "기간 지남(20일↑)"):
            if s == "미체결 취소":
                msgs.append(f"🧪 모의 · {nm}\n✋ {t.get('wait', 3) - (1 if t.get('re') else 0)}시간 안에 지정가 {n(t['limit'])}원까지 안 내려와서 취소됐어요")
            continue
        if not t.get("filled"):
            t["filled"] = True
            msgs.append(f"🧪 모의 · {nm}\n✅ 체결 {n(u.get('fill', t['limit']))}원 · {round(t['amount'] / 10000)}만 원어치")
        if s == "보유중":
            if u.get("locked") and not t.get("lockSent"):
                t["lockSent"] = True
                msgs.append(f"🧪 모의 · {nm}\n🔒 +{t['lockAt']}% 넘었어요 (지금 {n(u.get('last', 0))}원 · 평가 {w(u.get('won', 0))})\n"
                            f"→ 이제 {n(u['fill'] * (1 + (t.get('lockPct') or 3) / 100))}원(+{t.get('lockPct') or 3}%) 아래로 오면 정리해요")
            if u.get("halfDone") and not t.get("halfSent"):
                t["halfSent"] = True
                msgs.append(f"🧪 모의 · {nm}\n✂️ +{t['halfPct']}% {n(u.get('halfExit', 0))}원에서 절반 팔았어요\n"
                            f"→ 나머지는 {n(u['fill'])}원(산 가격) 아래로 오면 정리, +{t.get('tgtPct', 15)}%면 익절")
            keep.append(t)
            continue
        base = s.split("(+")[0] if "절반 익절" in s else s
        ic = DONE_ICON.get(base, "🏁")
        msgs.append(f"🧪 모의 · {nm}\n{ic} 매도 완료 — {s}\n"
                    f"산 값 {n(u.get('fill', 0))}원 → 판 값 {n(u.get('exit', 0))}원 · <b>{u.get('pct', 0):+.2f}% ({w(u.get('won', 0))})</b>")
        # 12/21 빗썸 시험 (기록만): -5% 손절된 코인이 6시간 안에 산 값 -10%까지 더 빠지면 모의로 다시 사 봄
        # 백테스트 1년: 95번 +256만 → 99번 +282만 (재매수 4번뿐이라 몇 주 모의로 확인)
        if not UPBIT and t.get("kind") == "pump" and not t.get("re") and base == "손절" and u.get("fill") and u.get("exitTime") and not st.get("btcBad"):
            fill = float(u["fill"])
            st0 = (datetime.fromisoformat(str(u["exitTime"])[:19]) - timedelta(hours=1)).isoformat()   # 손절한 그 시간봉부터 지켜봄
            rp = dict(t, id=t["id"] + "|re", re=True, signalTime=st0, limit=fill * 0.90, wait=7,
                      filled=False, lockSent=False, halfSent=False)
            keep.append(rp)
            # 12/25 저녁: 4년 백테스트에서도 좋아서 실전도 같은 자리에 지정가 (봇이 실제로 손절한 코인만 · coin_trade.on_signal이 확인)
            AUTO_NEW.append((dict(market=t["market"], name=t.get("name"), symbol=t.get("symbol"), time=st0), fill * 0.90, False, rp))
            msgs.append(f"🧪 모의 · ♻️ 재매수 후보 · {nm}\n👀 6시간 안에 <b>{n(fill * 0.90)}원</b>(처음 산 값 -10%)까지 더 빠지면 다시 사요\n"
                        f"(실전 자동매매도 손절됐으면 같은 자리에 지정가를 걸어요 · 다시 사면 손절 -5% · 🔒 +7%→+3% · 익절 +15% 그대로)")
    st["ppaper"] = keep
    return msgs


# ───────────── 스윙 ─────────────
def swing_alerts(st, now):
    pre = []
    try:                                       # 12/28: 📈 스윙 실전 — 산 주문 체결 확인 · 기한 지나면 취소 (매시간)
        import swing_trade
        swing_trade.run(st, now, pre)
    except Exception as e:
        pre.append(f"⚠️ 📈 스윙 자동매매 확인 오류: {e}")
    return pre + _swing_alerts(st, now)


def _swing_alerts(st, now):
    res = swing.live(swing.live_params({}))
    key = f"swingday|{res.get('lastClosed')}"
    first = once(st, key)          # 새 일봉 마감 뒤 첫 실행
    msgs = []
    if not res.get("btcOk"):
        if first:
            print(f"스윙: 비트코인 50일선 대비 {res.get('btcGap')} · 20일선 대비 {res.get('btc20')} → 쉬는 날")
        return msgs
    for r in res.get("rows", []):
        if not r.get("ok") or not once(st, f"swing|{r['market']}|{r['signalTime']}"):
            continue
        msgs.append(
            f"📈 <b>스윙 신호 · {coin(r)}</b> ({r['symbol']}) — 신호일 {r['signalTime']}\n"
            f"· 진입가 <b>{n(r['limit'])}</b>원 이하 (지정가, {'오늘·내일' if r['daysLeft'] == 2 else '오늘까지'})\n"
            f"· 손절가 {n(r['stop'])}원 ({pct(r['stop'], r['limit'])})\n"
            + f"· 익절가 없음 — 산 뒤 {n(r['limit'] * (1 + swing.RULE['be'] / 100))}원(+{swing.RULE['be']:g}%) 넘으면 손절선을 산 가격으로, 최고가 -15% 또는 20일째 정리\n"
            + (f"· 업비트 확인 규칙: {r.get('crossTime')} 20일선 회복 → 다음 날 더 올라 마감 확인됨\n" if swing.RULE.get("confirm") else "")
            + f"거래량 {r['volRatio']:.1f}배 · 20일선 {r['gap20']:+.1f}% · 7일 {r['chg7']:+.1f}%\n"
            + ("🤖 자동매매가 지정가로 사요 (아래 메시지 확인)" if not UPBIT else "산 뒤 스캐너 스윙 탭에서 <b>✅ 실제로 샀어요</b>를 눌러 두세요 (정리 알림)"))
        if not UPBIT:
            try:
                import swing_trade
                swing_trade.on_signal(st, r, now, msgs)
            except Exception as e:
                msgs.append(f"⚠️ 📈 스윙 자동매매 주문 오류: {e}")
    return msgs


# ───────────── 📐 추세선 돌파 (12/24 · 알림 + 모의만) ─────────────
def tl_alerts(st, now):
    msgs = []
    try:
        import tl_trade
        tl_trade.run(st, now, msgs)          # 12/26: 추세선 실전 — 산 주문 체결·익절 확인 (매시간)
    except Exception as e:
        msgs.append(f"⚠️ 📐 추세선 자동매매 확인 오류: {e}")
    try:
        tl_alert.live(st, msgs, link=lambda m, name: coin({"market": m, "name": name}))
    except Exception:
        D = st.get("tlday") or {}
        if D.get("date") == now.strftime("%Y-%m-%d"):
            D["fail"] = D.get("fail", 0) + 1
        raise
    return msgs


def tl_day(st, day):
    if UPBIT:
        return ""                                       # 12/25: 추세선은 빗썸만
    T = st.get("tlday") or {}
    if T.get("date") != day:
        return "\n\n📐 추세선(알림 시험): 오늘 검사 기록 없음 ⚠️"
    tl = st.get("tl") or {}
    rec = [r for r in tl.get("rec", []) if r.get("tj", "")[:10] >= "2026-12-25"]
    tot = sum(r["pct"] for r in rec)
    return (f"\n\n📐 추세선(모의 시험): 4시간봉 검사 {T['scans']}번 (코인 {T.get('coins', '-')}개) · 돌파 감시 시작 {T['watch']}개"
            + (f" (가짜 돌파·기간 끝 {T['cancel']}개)" if T.get("cancel") else "") + f" · 진입 신호 <b>{T['sig']}개</b>"
            + (f" · 비트 4시간 50EMA 아래라 돌파 안 본 봉 {T['btcOff']}번" if T.get("btcOff") else "")
            + (f"\n· ⚠️ 시세 못 받은 경우 {T['fail']}번" if T.get("fail") else " · 오류 없음")
            + f"\n· 지금 감시 중 {len(tl.get('watch', []))}개 · 모의 보유 {len(tl.get('pos', []))}/8칸"
            + (f"\n· 모의 결과 누적 {len(rec)}번 · 승 {sum(r['pct'] > 0 for r in rec)} · 합 {tot:+.1f}% (한 번 100만이면 {tot * 1e4:+,.0f}원)" if rec else ""))


def main():
    if not TOKEN:
        print("TELEGRAM_TOKEN이 없어요. GitHub Secrets에 저장해 주세요.")
        sys.exit(1)
    if not CHAT:
        find_chat()
        return
    now = datetime.now(KST).replace(tzinfo=None)
    st = load()
    test = os.environ.get("ALERT_TEST") == "1"
    msgs, errs = restore(st), []
    if not UPBIT and coin_trade.LIVE and st.get("recRun") != os.environ.get("GITHUB_RUN_ID", ""):
        try:              # 12/22: 실행이 새로 시작될 때 한 번 — 기록에 없는 봇 매수 주문 찾아서 정리
            coin_trade.reconcile(st, msgs)
            st["recRun"] = os.environ.get("GITHUB_RUN_ID", "")
        except Exception as e:
            print("주문 맞추기 실패", type(e).__name__)
    try:                  # 12/26: 내 코인 지키미 (정각에도 한 번)
        import mine
        mine.commands(st, msgs)
        mine.guard(st, msgs)
    except Exception as e:
        traceback.print_exc()
        errs.append(f"지키미: {str(e)[:80]}")
    # 12/28 엉아: 같은 시각에 신호가 겹치면 스윙 → 급등주 → 단타 → 추세선 순서로 주문 (스윙 20만 · 급등주 15만 · 단타 10만 · 추세선 5만)
    for name, fn in (("스윙", swing_alerts), ("급등주 모의", ppaper_alerts), ("급등주", pump_alerts), ("자동매매", auto_alerts), ("단타", day_alerts), ("추세선", tl_alerts)):
        try:
            msgs += fn(st, now)
        except Exception as e:
            traceback.print_exc()
            errs.append(f"{name}: {str(e)[:80]}")
        save(st)      # 12/22: 단계마다 저장 (뒤 단계에서 멈춰도 방금 낸 주문 기록은 남게)
    # 12/24: 하루 한 번(아침 5시대) 거래소 키 확인 — 키 만료(업비트 1년)·IP 등록 풀림·Fixie 문제를 주문 나가기 전에 미리 알림
    if coin_trade.KEY and coin_trade.SECRET and now.hour == 5 and st.get("keyDay") != now.strftime("%Y-%m-%d"):
        st["keyDay"] = now.strftime("%Y-%m-%d")
        try:
            coin_trade.krw()
            st.pop("keyBad", None)
        except Exception as e:
            st["keyBad"] = str(e)[:120]
            msgs.append(f"🔑⚠️ <b>{'업비트' if UPBIT else '빗썸'} API 키 확인 실패</b>\n{str(e)[:150]}\n"
                        "키가 만료됐거나(업비트는 1년마다), 거래소 IP 등록이 풀렸거나, 고정 IP(Fixie) 문제일 수 있어요. 이대로면 자동매매 주문이 안 나가요")
    D = st.get("pday") or {}
    if now.isoweekday() < 6 and now.hour == 23 and D.get("date") == now.strftime("%Y-%m-%d") and st.get("daySum") != D["date"]:
        st["daySum"] = D["date"]
        held = [it for it in st.get("auto", []) if it.get("state") in ("buy", "hold")]
        near = list(D.get("near", {}).items())[:3]
        msgs.append(f"🌙 <b>{'업비트' if UPBIT else '빗썸'} 급등주 오늘 요약</b> ({D['date'][5:]})\n"
                    f"· 검사 {D['scans']}번 (매시 3분) · 신호 <b>{D.get('sig', 0)}개</b>"
                    + (f" · 비트코인 -2%↓라 쉰 시간 {D['btcOff']}번" if D.get("btcOff") else "")
                    + (f" · 시장 분위기로 쉰 시간 {D['mktOff']}번 ({D.get('mktWhy', '')})" if D.get("mktOff") else "") + "\n"
                    + (f"· 살 수 있는 코인(거래대금 {pump.LIVE_MINVAL24 / 1e8:.0f}억↑) {D['pool']}개" + (" (평소보다 적음 → 신호 드묾)" if D["pool"] < 30 else "") + "\n" if D.get("pool") is not None else "")
                    + (f"· ⚠️ 시세를 못 받은 경우 {D['nFail']}번 (다음 검색 때 다시 봄)\n" if D.get("nFail") else "· 오류 없음\n")
                    + (f"· 조건은 맞았는데 경고로 뺀 코인: " + ", ".join(f"{k}({v})" for k, v in near) + "\n" if near else "")
                    + f"· 자동매매 {'실전' if coin_trade.LIVE else '연습'} · 지금 들고 있거나 주문 중 {len(held)}개"
                    + (f" · 고정 IP 이번 달 {coin_trade.fx_count()}번 (500번까지)" if coin_trade.PX else "")
                    + "\n봇은 계속 찾고 있어요 · 내일 6시부터 다시 사요"
                    + tl_day(st, D["date"]))
    n = coin_trade.fx_count()
    mon = now.strftime("%Y-%m")
    for lim, ic in ((350, "⚠️"), (450, "🚨")):
        if n >= lim and st.get(f"fx{lim}") != mon:
            st[f"fx{lim}"] = mon
            msgs.append(f"{ic} 고정 IP(Fixie) 이번 달 {n}번 사용 (무료 500번) — 다 쓰면 {('업비트' if UPBIT else '빗썸')} 주문이 막혀요. "
                        "Fixie 사이트에서 사용량을 확인하거나 유료로 올리는 걸 생각해 주세요")
    save(st)
    for m in msgs:
        send(m + f"\n\n<a href=\"{APP}\">스캐너 열기</a>")
    if test:
        send(f"🔔 알림 테스트 ({now:%m-%d %H:%M})\n새 신호 {len(msgs)}개를 보냈어요."
             + ("\n⚠️ 오류: " + " / ".join(errs) if errs else "\n검색 모두 정상이에요."))
    print(f"{now:%Y-%m-%d %H:%M} 신호 {len(msgs)}개 전송, 오류 {len(errs)}개")


if __name__ == "__main__":
    main()
