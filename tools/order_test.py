"""자동매매 주문 흐름 실제 시험 (소액) — 결과는 텔레그램으로"""
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests  # noqa: E402
import coin_trade as b  # noqa: E402

mk = os.environ.get("MARKET", "KRW-XRP").strip().upper()
amt = max(5000.0, float(os.environ.get("AMOUNT") or 6000))
coin = mk.split("-")[1]
out, ok = [], True


def step(name, fn):
    global ok
    try:
        r = fn()
        out.append(f"✅ {name}" + (f" · {r}" if r else ""))
        return True
    except Exception as e:
        ok = False
        out.append(f"❌ {name} · {e}")
        return False


def price():
    u = ("https://api.upbit.com/v1/ticker" if b.UP else "https://api.bithumb.com/v1/ticker")
    return float(requests.get(u, params=dict(markets=mk), timeout=10).json()[0]["trade_price"])


S = {}
p = price()
out.append(f"지금 가격 {p:,.6g}원 · 원화 {b.krw():,.0f}원")


def t1():
    px = b.down(p * 0.7)
    o, p2 = b.limit_order(mk, "bid", px, math.floor(amt / px * 1e8) / 1e8, f"t1-{int(time.time())}")
    S["o1"] = b._oid(o)
    return f"{p2:,.6g}원 (호가 단위 OK)"


def t1c():
    time.sleep(1)
    st = b.get_order(S["o1"]).get("state")
    b.cancel(S["o1"])
    time.sleep(1)
    return f"조회 상태 {st} → 취소 후 {b.get_order(S['o1']).get('state')}"


def t2():
    before = float((b.accounts().get(coin) or {}).get("balance") or 0)
    o = b.order(mk, "bid", "price", price=int(amt), cid=f"t2-{int(time.time())}")
    time.sleep(3)
    d = b.get_order(b._oid(o))
    after = float((b.accounts().get(coin) or {}).get("balance") or 0)
    S["q"] = math.floor((after - before) * 1e8) / 1e8
    return f"{S['q']}개 · 상태 {d.get('state')} · 체결 수량 {d.get('executed_volume')}"


def t3():
    o, p2 = b.limit_order(mk, "ask", b.down(p * 1.5), S["q"], f"t3-{int(time.time())}")
    time.sleep(1)
    b.cancel(b._oid(o))
    time.sleep(1)
    return f"{p2:,.6g}원 → 취소 {b.get_order(b._oid(o)).get('state')}"


def t4():
    o = b.order(mk, "ask", "market", volume=S["q"], cid=f"t4-{int(time.time())}")
    time.sleep(3)
    d = b.get_order(b._oid(o))
    return f"상태 {d.get('state')} · 판 수량 {d.get('executed_volume')}"


step("1) 지정가 매수 (-30%, 안 사질 가격)", t1) and step("   조회·취소", t1c)
if step("2) 시장가 매수", t2) and S.get("q", 0) > 0:
    step("3) 익절 지정가 매도 (+50%) → 취소", t3)
    step("4) 시장가 매도 (산 수량만)", t4)
out.append(f"끝 원화 {b.krw():,.0f}원")
txt = f"[{b.NAME}] 🧪 주문 흐름 시험 · {mk}\n" + "\n".join(out) + ("\n\n🎉 전부 정상 — 자동매매 주문 문제없어요" if ok else "\n\n⚠️ 실패한 단계가 있어요 (거래소 앱에서 남은 주문·코인 확인)")
print(txt)
tok, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
if tok and chat:
    requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", data=dict(chat_id=chat, text=txt), timeout=10)
