"""한투(모의) 오늘 주문·체결·잔고 확인 → 로그 + 텔레그램 (주문은 안 함)"""
import os
import sys
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests  # noqa: E402
import kis  # noqa: E402

KST = timezone(timedelta(hours=9))
day = os.environ.get("DAY") or datetime.now(KST).strftime("%Y%m%d")
lines = [f"[국장] 🔎 한투 {'모의' if kis.PAPER else '실전'} 확인 · {day[4:6]}/{day[6:]}"]
try:
    tr = kis._tr("TTTC0081R", "VTTC0081R", "TTTC8001R", "VTTC8001R")[0]   # 모의도 새 코드(VTTC0081R) 먼저 — 예전 코드는 주문이 0건으로 나옴
    p = dict(CANO=kis.CANO, ACNT_PRDT_CD=kis.PRDT, INQR_STRT_DT=day, INQR_END_DT=day, SLL_BUY_DVSN_CD="00", INQR_DVSN="00",
             PDNO="", CCLD_DVSN="00", ORD_GNO_BRNO="", ODNO="", INQR_DVSN_3="00", INQR_DVSN_1="",
             CTX_AREA_FK100="", CTX_AREA_NK100="", EXCG_ID_DVSN_CD="KRX")
    j = requests.get(f"{kis.BASE}/uapi/domestic-stock/v1/trading/inquire-daily-ccld", headers=kis._h(tr), params=p, timeout=20).json()
    if j.get("rt_cd") != "0":
        tr = "VTTC8001R" if kis.PAPER else "TTTC8001R"
        j = requests.get(f"{kis.BASE}/uapi/domestic-stock/v1/trading/inquire-daily-ccld", headers=kis._h(tr), params=p, timeout=20).json()
    od = j.get("output1", []) if j.get("rt_cd") == "0" else []
    lines.append(f"📝 오늘 주문 {len(od)}건" + ("" if j.get("rt_cd") == "0" else f" (조회 실패: {j.get('msg1')})"))
    for x in od:
        side = "매도" if x.get("sll_buy_dvsn_cd") == "01" else "매수"
        q, f = int(float(x.get("ord_qty") or 0)), int(float(x.get("tot_ccld_qty") or 0))
        st = "✅ 체결" if f >= q and q else (f"◐ {f}/{q}주 체결" if f else ("✋ 취소" if x.get("cncl_yn") == "Y" else "⏳ 미체결"))
        lines.append(f"· {x.get('ord_tmd', '')[:2]}:{x.get('ord_tmd', '')[2:4]} {side} {x.get('prdt_name')} {q}주 "
                     f"@{int(float(x.get('ord_unpr') or 0)):,} → {st}" + (f" (평균 {int(float(x.get('avg_prvs') or 0)):,})" if f else ""))
except Exception as e:
    lines.append(f"⚠️ 주문 조회 실패: {e}")
time.sleep(0.6)
try:
    held, s = kis.balance()
    lines.append(f"💼 잔고: 총 {s['total']:,}원 · 현금 {s['cash']:,}원 · 주식 {s['stock']:,}원")
    for h in held:
        lines.append(f"· {h['name']} {h['qty']}주 · 평균 {h['avg']:,.0f} → 지금 {h['now']:,.0f} ({h['pct']:+.2f}%)")
    if not held:
        lines.append("· 들고 있는 종목 없음")
except Exception as e:
    lines.append(f"⚠️ 잔고 조회 실패: {e}")
msg = "\n".join(lines)
print(msg)
tok, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
if tok and chat:
    requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", data=dict(chat_id=chat, text=msg), timeout=15)
