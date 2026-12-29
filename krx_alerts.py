"""국장 스윙 텔레그램 알림 — GitHub Actions가 매시 3분에 실행 (코인 알림과 같은 이어 달리기 안에서)

- 15시대(장 마감 27분 전): 오늘 정리할 종목(동시호가에 팔기) + 들고 가는 종목 + 내일 지정가 주문
- 8시대(장 시작 전): 나스닥 조건이 있는 전략이 있을 때만 간밤 나스닥 확인 (지금 쓰는 📈+🚀에는 없음)
- 같은 날 같은 알림은 한 번만 (alerts_state_krx.json)
"""
import html
import json
import os
import sys
import traceback
from datetime import datetime

import requests

import krx

STATE = "alerts_state_krx.json"
TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
CHAT = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
APP = os.environ.get("KRX_APP_URL") or "https://krx-swing-scanner.onrender.com"
TAG = "[국장] "


def send(text):
    r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", timeout=20,
                      data=dict(chat_id=CHAT, text=TAG + text, parse_mode="HTML", disable_web_page_preview="true")).json()
    if not r.get("ok") and "parse entities" in str(r.get("description", "")):
        # 12/28: 오류 내용에 '<'가 들어 있으면 텔레그램이 거절함 → 꾸밈 없이 글자 그대로 다시 보냄 (오류 알림이 사라지지 않게)
        import re
        plain = re.sub(r"</?(b|i|u|s|a)( [^>]*)?>", "", TAG + text)
        r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", timeout=20,
                          data=dict(chat_id=CHAT, text=plain, disable_web_page_preview="true")).json()
    if not r.get("ok"):
        print("텔레그램 전송 실패:", r)


def load():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save(st):
    st["savedAt"] = datetime.now(krx.KST).strftime("%Y-%m-%d %H:%M:%S")
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)


def w(v):
    return f"{round(v):,}"


def sw(v):
    return f"{'+' if v >= 0 else ''}{round(v):,}"


def sg(v):
    return f"{'+' if v >= 0 else ''}{v:.1f}%"


def ic(x):
    return "🚀" if x.get("kind") == "P" else "📈"


def stock(x):
    return f'<a href="https://m.stock.naver.com/domestic/stock/{x["code"]}/total">{x["name"]}</a>'


PAPER_MSG_OFF = os.environ.get("KRX_PAPER_MSG", "0") != "1"   # 12/24: 📊 모의 장부 알림 끔 (켜려면 KRX_PAPER_MSG=1)


def evening(st, now):
    r = krx.live()
    if r["today"] != f"{now:%Y-%m-%d}":
        print("오늘은 장이 안 열렸어요", r["today"])
        return None
    k = r["kospi"]
    head = (f"📊 <b>{r['today'][5:]} 국장 스윙</b> ({now:%H:%M} 기준)\n"
            f"코스피 {'50일선 위 → 정상 금액' if k['up'] else '50일선 아래 → 금액 절반'}"
            + (f" · 간밤 나스닥 {sg(r['nasdaq']['chg'])}" if r.get("nasdaq") else ""))
    if r["fomcNext"]:
        head += f"\n⚠️ 내일({r['next']})은 FOMC 날이라 새로 안 사요"
    msgs, orders = [head], {}
    if PAPER_MSG_OFF:
        # 12/24 엉아 결정: 📊 스캐너 모의 장부(가상 매매) 알림은 끄고, 매매·손익은 🤖 한투 모의투자 알림 하나로만
        s = r["strategies"][0]
        nd = r["next"]
        sig = s.get("all") or s["orders"]
        m = [f"📝 <b>{nd[5:]} 후보 (전략 신호 {len(sig)}개)</b> — 실제 주문·금액은 아래 🤖 한투 알림에서"] if sig else [f"📝 {nd[5:]} 후보: 신호 없음 (조건 맞는 종목이 없어요 · 오류 아님)"]
        m += [f"• {ic(x)} {stock(x)} 지정가 <b>{w(x['limit'])}원</b> · 손절 {w(x['stop'])}" + (f" · 익절 {w(x['tpPrice'])}" if x.get("tpPrice") else "") for x in sig[:8]]
        msgs.append("\n".join(m))
        st["orders"] = dict(date=r["next"], fomc=r["fomcNext"], by={s["name"]: dict(nqSkip=s["nqSkip"], names=[x["name"] for x in sig])})
        send("\n\n".join(msgs) + f"\n\n<a href=\"{APP}\">국장 스캐너 열기</a>")
        return r
    # 12/17: 알림이 너무 길어서 📈+🚀(추천)만 자세히 보내고, 📈 비교용은 모의 성적 한 줄만
    for si, s in enumerate(r["strategies"]):
        pp = s["paper"]
        perf = f"{sw(pp['equity'] - pp['capital'])}원 ({sg((pp['equity'] / pp['capital'] - 1) * 100)}) · 끝난 매매 {pp['trades']}번 성공 {pp['wins']}번"
        if si > 0:
            msgs.append(f"<i>참고 · {s['name']} 모의: {perf}</i>")
            continue
        m = [f"💰 모의매매 {pp['start']}~: <b>{perf}</b>"]
        tpS = [x for x in s["sold"] if x["why"].startswith("익절")]
        clS = [x for x in s["sold"] if not x["why"].startswith("익절")]
        if tpS:
            m.append("\n🎯 <b>오늘 익절됨</b> (+3% 지정가 매도)")
            m += [f"• {ic(x)} {stock(x)} {sg(x['pct'])}" for x in tpS]
        if clS:
            m.append("\n🔴 <b>오늘 15:20~15:30에 팔기</b>")
            m += [f"• {ic(x)} {stock(x)} {sg(x['pct'])} ({x['why']})" for x in clS]
        if s["open"]:
            m.append("\n🟢 <b>들고 가요</b>")
            m += [f"• {ic(x)} {stock(x)} {sg(x['pct'])}" + (" → <b>내일 종가 정리</b>" if x["left"] <= 1 else "") for x in s["open"]]
        if not r["fomcNext"]:
            if s["orders"]:
                m.append(f"\n📝 <b>내일 살 것</b> (지정가)")
                m += [f"• {ic(x)} {stock(x)} <b>{w(x['limit'])}원</b> · 손절 {w(x['stop'])}"
                      + (f" · 익절 {w(x['tpPrice'])}" if x.get("tpPrice") else "") for x in s["orders"]]
                if s["nqSkip"]:
                    m.append("※ 간밤 나스닥 -2% 넘게 빠지면 아침 8시에 취소 알림")
            else:
                m.append("\n📝 내일 살 것: " + ("자리 다 참" if not s["free"] else "없음"))
        orders[s["name"]] = dict(nqSkip=s["nqSkip"], names=[x["name"] for x in s["orders"]])
        msgs.append("\n".join(m))
    st["orders"] = dict(date=r["next"], fomc=r["fomcNext"], by=orders)
    send("\n\n".join(msgs) + f"\n\n<a href=\"{APP}\">국장 스캐너 열기</a>")
    return r


def morning(st, now):
    od = st.get("orders") or {}
    if od.get("date") != f"{now:%Y-%m-%d}":
        print("오늘 걸 주문 기록이 없어요")
        return
    names = [n for v in od["by"].values() for n in v["names"]]
    if od.get("fomc") or not names or not any(v["nqSkip"] for v in od["by"].values()):
        return
    errs = []
    _, _, _, nq = krx._market(60, errs)
    chg = nq["chg"] if nq else None
    lines = [f"🌅 <b>{now:%m-%d} 국장 주문 확인</b>",
             f"간밤 나스닥 {sg(chg) if chg is not None else '확인 못 함'}" + (f" ({nq['date']})" if nq else "")]
    for name, v in od["by"].items():
        if not v["names"]:
            continue
        if v["nqSkip"] and chg is not None and chg <= -2:
            lines.append(f"\n<b>{name}</b>\n❌ 나스닥 급락이라 오늘 주문 <b>취소</b>: {', '.join(v['names'])}")
        else:
            lines.append(f"\n<b>{name}</b>\n✅ 어제 알려준 지정가 그대로 걸어요: {', '.join(v['names'])}")
    send("\n".join(lines))


def main():
    if not (TOKEN and CHAT):
        print("TELEGRAM_TOKEN / TELEGRAM_CHAT_ID가 없어요")
        sys.exit(1)
    now = datetime.now(krx.KST).replace(tzinfo=None)
    st = load()
    try:                      # 12/22: 기록이 예전 것으로 불러와졌으면 잠금 백업으로 되살림 (들고 있는 종목·손절선 잊지 않게)
        import kis_backup
        m = kis_backup.restore(st)
        if m:
            send(m)
    except Exception as e:
        print("한투 백업 확인 실패", type(e).__name__)
    test = os.environ.get("ALERT_TEST") == "1"
    key = None
    r = None
    try:
        if krx.is_trading_day(now) and now.hour == 15 and now.minute < 25 and st.get("evening") != f"{now:%Y-%m-%d}":
            r = evening(st, now)
            st["evening"] = key = f"{now:%Y-%m-%d}"
        elif krx.is_trading_day(now) and now.hour == 8 and st.get("morning") != f"{now:%Y-%m-%d}":
            morning(st, now)
            st["morning"] = key = f"{now:%Y-%m-%d}"
        elif test:
            send(f"🔔 국장 알림 테스트 ({now:%m-%d %H:%M})\n평일 8시대에 주문 확인, 15시대에 정리·내일 주문 알림이 와요.")
    except Exception as e:
        traceback.print_exc()
        send(f"⚠️ 국장 알림 오류: {str(e)[:120]}")
    # 12/22: 8시대 — 한투 '오늘 살 계획'이 기록에 없으면(기록 꼬임) 장 열기 전에 어제 종가로 다시 정함 → 9시에 꼭 주문 나가게
    # 12/24: 장 열기 전(8시대) 한투 연결 확인 — 키 만료(1년)·토큰 문제를 9시 주문 전에 미리 알림
    if krx.is_trading_day(now) and now.hour == 8 and st.get("kisAM") != f"{now:%Y-%m-%d}":
        st["kisAM"] = f"{now:%Y-%m-%d}"
        try:
            import kis
            if kis.KEY and kis.SECRET:
                kis.balance()
        except Exception as e:
            send(f"🔑⚠️ <b>한투 연결 확인 실패</b> (장 열기 전 점검)\n{str(e)[:150]}\n키가 만료됐거나(1년마다) 토큰 문제일 수 있어요. 이대로면 9시 주문이 안 나가요")
    if krx.is_trading_day(now) and now.hour == 8 and st.get("planAM") != f"{now:%Y-%m-%d}":
        try:
            import kis_trade
            K = st.get("kis") or {}
            if kis_trade.kis.KEY and (K.get("plan") or {}).get("date") != f"{now:%Y-%m-%d}":
                r0 = krx.live()
                if r0.get("next") == f"{now:%Y-%m-%d}":
                    msg = kis_trade.plan(st, r0, now)
                    st["planAM"] = f"{now:%Y-%m-%d}"
                    send(f"🤖 <b>한투 자동매매</b>\n🔁 오늘 살 계획 기록이 없어서 어제 종가로 다시 정했어요 ({krx.OPEN_HOUR.get(f'{now:%Y-%m-%d}', 9)}시에 주문)\n" + msg)
            else:
                st["planAM"] = f"{now:%Y-%m-%d}"
        except Exception as e:
            traceback.print_exc()
            send(f"⚠️ 한투 오늘 계획 다시 정하기 실패: {str(e)[:120]} → 9시에 계획이 없으면 알림이 와요")
        save(st)
    if krx.is_trading_day(now) and 9 <= now.hour <= 15:
        try:
            import kis_trade
            kis_trade.run(st, now, r)
        except Exception as e:
            traceback.print_exc()
            send(f"⚠️ 한투 자동매매 오류: {html.escape(str(e)[:120])}")
        save(st)              # 12/22: 주문 낸 기록은 바로 저장 (뒤에서 멈춰도 남게)
    # 12/22: 16시대 — 장 마감 종가로 한투 내일 계획 다시 정하기 (백테스트·📊 모의처럼 종가 기준 지정가) · 하루 한 번
    if krx.is_trading_day(now) and now.hour == 16 and st.get("replan") != f"{now:%Y-%m-%d}":
        st["replan"] = f"{now:%Y-%m-%d}"
        try:
            import kis_trade
            if str((st.get("kis") or {}).get("last", "")).startswith(f"{now:%Y-%m-%d}"):   # 오늘 장이 열렸던 날만
                r2 = krx.live()
                if r2.get("today") == f"{now:%Y-%m-%d}":
                    kis_trade.replan(st, now, r2)
        except Exception as e:
            traceback.print_exc()
            send(f"⚠️ 한투 종가 계획 다시 정하기 실패 (15시 계획 그대로 씀): {str(e)[:120]}")
    save(st)
    try:
        import kis_backup
        kis_backup.push(st)
        save(st)
    except Exception as e:
        print("한투 백업 건너뜀", type(e).__name__)
    print(f"{now:%Y-%m-%d %H:%M} 국장 알림 {'보냄 ' + key if key else '없음'}")


if __name__ == "__main__":
    main()
