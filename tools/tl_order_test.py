"""12/26 📐 추세선 실전 자동매매 흐름 실제 시험 (소액 · 직접 누를 때만) — 결과는 텔레그램으로
tl_trade 그대로: ① 진입 매수(지금가 +0.5% 지정가) → ② 체결 확인 + 익절 +10% 지정가 걸기 → ③ 손절처럼 정리(익절 취소 → 시장가 매도 → 팔렸는지 확인)"""
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests  # noqa: E402
import coin_trade as ct  # noqa: E402

ct.LIVE = bool(ct.KEY and ct.SECRET)
import tl_trade as tt  # noqa: E402

tt.AMT = max(5500.0, float(os.environ.get("AMOUNT") or 6000))
tt.ON = True
mk = os.environ.get("MARKET", "KRW-DOGE").strip().upper()
out, msgs = [f"📐 추세선 자동매매 흐름 시험 · {mk} · {tt.AMT:,.0f}원"], []
st = {"auto": []}
now = datetime.now(ct.KST).replace(tzinfo=None)
try:
    p = ct._prices([mk])[mk]
    k0 = ct.krw()
    out.append(f"지금 가격 {p:,.6g}원 · 원화 {k0:,.0f}원")
    tt.on_entry(st, mk, mk, p, now, msgs, "TEST")
    out.append("① 진입 매수: " + (msgs[-1].split("\n")[1] if msgs else "메시지 없음"))
    it = (st.get("tlauto") or [None])[0]
    if not it:
        raise RuntimeError("매수 주문이 안 들어감")
    for _ in range(10):
        time.sleep(2)
        tt.run(st, now, msgs)
        if st["tlauto"] and st["tlauto"][0]["state"] == "hold":
            break
    it = st["tlauto"][0]
    out.append(f"② 체결·익절: 상태 {it['state']} · 산 값 {it.get('entry')} · 익절 주문 {it.get('tps')}")
    if it["state"] != "hold":
        tt.run(st, now.replace(year=now.year + 1), msgs)       # 4시간 지난 것처럼 → 남은 주문 취소
        raise RuntimeError("4초×10번 안에 안 사져서 취소함")
    o = ct.get_order(it["tps"][0]["id"])
    out.append(f"   거래소 익절 주문 상태: {o.get('state')} · 가격 {o.get('price')}")
    done, q, info = ct.close_pos(it, ct._prices([mk])[mk])
    out.append(f"③ 정리(손절처럼): {'✅' if done else '❌'} {info}")
    time.sleep(2)
    out.append(f"원화 {ct.krw():,.0f}원 (시험 비용 약 {k0 - ct.krw():,.0f}원)")
except Exception as e:
    out.append(f"❌ 오류: {e}")
out += ["", "— 봇 메시지 —"] + msgs
txt = "\n".join(out)
print(txt)
tok, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
if tok and chat:
    requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", data=dict(chat_id=chat, text=txt[:3900]), timeout=10)
