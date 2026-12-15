"""한국투자증권 KIS Open API (모의투자) — 연결 확인용 + 앞으로 자동매매에 쓸 기본 함수

환경변수(GitHub Secrets): KIS_APP_KEY, KIS_APP_SECRET, KIS_ACCOUNT(8자리), KIS_HTS_ID, KIS_MODE(paper/real, 기본 paper)
키·토큰·계좌번호는 화면(로그)에 절대 그대로 찍지 않음.
"""
import os
import sys
import time

import requests

MODE = os.environ.get("KIS_MODE", "paper").strip() or "paper"
BASE = {"paper": "https://openapivts.koreainvestment.com:29443",
        "real": "https://openapi.koreainvestment.com:9443"}[MODE]
KEY = os.environ.get("KIS_APP_KEY", "").strip()
SECRET = os.environ.get("KIS_APP_SECRET", "").strip()
ACC = os.environ.get("KIS_ACCOUNT", "").strip().replace("-", "")
CANO, PRDT = (ACC[:8], ACC[8:10] or "01")
_TOKEN = {}


def mask(s):
    s = str(s)
    return s[:2] + "*" * max(len(s) - 4, 0) + s[-2:] if len(s) > 4 else "****"


def token():
    if _TOKEN.get("t") and _TOKEN["exp"] > time.time() + 60:
        return _TOKEN["t"]
    r = requests.post(f"{BASE}/oauth2/tokenP", timeout=20,
                      json=dict(grant_type="client_credentials", appkey=KEY, appsecret=SECRET))
    j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code != 200 or "access_token" not in j:
        raise RuntimeError(f"토큰 발급 실패 HTTP {r.status_code}: {j.get('error_description') or j.get('msg1') or r.text[:120]}")
    _TOKEN.update(t=j["access_token"], exp=time.time() + int(j.get("expires_in", 80000)))
    return _TOKEN["t"]


def _h(tr_id):
    return {"content-type": "application/json; charset=utf-8", "authorization": f"Bearer {token()}",
            "appkey": KEY, "appsecret": SECRET, "tr_id": tr_id, "custtype": "P"}


def balance():
    """주식 잔고 조회 → (보유 종목 목록, 요약)"""
    tr = "VTTC8434R" if MODE == "paper" else "TTTC8434R"
    p = dict(CANO=CANO, ACNT_PRDT_CD=PRDT, AFHR_FLPR_YN="N", OFL_YN="", INQR_DVSN="02", UNPR_DVSN="01",
             FUND_STTL_ICLD_YN="N", FNCG_AMT_AUTO_RDPT_YN="N", PRCS_DVSN="00", CTX_AREA_FK100="", CTX_AREA_NK100="")
    r = requests.get(f"{BASE}/uapi/domestic-stock/v1/trading/inquire-balance", headers=_h(tr), params=p, timeout=20)
    j = r.json()
    if j.get("rt_cd") != "0":
        raise RuntimeError(f"잔고 조회 실패 ({j.get('msg_cd')}): {j.get('msg1')}")
    out2 = (j.get("output2") or [{}])[0]
    held = [dict(code=x["pdno"], name=x["prdt_name"], qty=int(x["hldg_qty"]), avg=float(x["pchs_avg_pric"]),
                 now=float(x["prpr"]), pct=float(x["evlu_pfls_rt"])) for x in j.get("output1", []) if int(x.get("hldg_qty", 0)) > 0]
    summ = dict(cash=int(float(out2.get("dnca_tot_amt", 0))), total=int(float(out2.get("tot_evlu_amt", 0))),
                stock=int(float(out2.get("scts_evlu_amt", 0))))
    return held, summ


PAPER = MODE == "paper"


def _tr(new_real, new_paper, old_real, old_paper):
    return (new_paper, old_paper) if PAPER else (new_real, old_real)


def _post(path, trs, body):
    """주문 계열 POST. 새 거래 코드가 안 되면 예전 코드로 한 번 더"""
    last = None
    for tr in trs:
        time.sleep(0.6)                      # 모의투자는 초당 호출이 적음
        r = requests.post(f"{BASE}{path}", headers=_h(tr), json=body, timeout=20)
        try:
            j = r.json()
        except Exception:
            j = {"rt_cd": "9", "msg1": r.text[:120]}
        if j.get("rt_cd") == "0":
            return j
        last = j
        if "tr_id" not in str(j.get("msg1", "")).lower() and "TR" not in str(j.get("msg_cd", "")):
            break
    raise RuntimeError(f"{(last or {}).get('msg1', '주문 실패')} ({(last or {}).get('msg_cd', '')})".strip())


def order(side, code, qty, price=0, dvsn="00"):
    """side: buy/sell · dvsn 00 지정가, 01 시장가, 02 조건부지정가(장중 안 팔리면 종가 동시호가에 시장가로)"""
    trs = _tr("TTTC0012U", "VTTC0012U", "TTTC0802U", "VTTC0802U") if side == "buy" else _tr("TTTC0011U", "VTTC0011U", "TTTC0801U", "VTTC0801U")
    body = dict(CANO=CANO, ACNT_PRDT_CD=PRDT, PDNO=code, ORD_DVSN=dvsn, ORD_QTY=str(int(qty)),
                ORD_UNPR=str(int(price)) if dvsn in ("00", "02") else "0")
    out = _post("/uapi/domestic-stock/v1/trading/order-cash", trs, body).get("output", {})
    return dict(odno=out.get("ODNO"), org=out.get("KRX_FWDG_ORD_ORGNO"))


def cancel(o, code=""):
    if not o or not o.get("odno"):
        return False
    trs = _tr("TTTC0013U", "VTTC0013U", "TTTC0803U", "VTTC0803U")
    body = dict(CANO=CANO, ACNT_PRDT_CD=PRDT, KRX_FWDG_ORD_ORGNO=o.get("org") or "", ORGN_ODNO=o["odno"], ORD_DVSN="00",
                RVSE_CNCL_DVSN_CD="02", ORD_QTY="0", ORD_UNPR="0", QTY_ALL_ORD_YN="Y")
    try:
        _post("/uapi/domestic-stock/v1/trading/order-rvsecncl", trs, body)
        return True
    except Exception as e:
        print("취소 실패(이미 체결됐거나 만료):", e)
        return False


def price(code):
    time.sleep(0.6)
    r = requests.get(f"{BASE}/uapi/domestic-stock/v1/quotations/inquire-price", headers=_h("FHKST01010100"),
                     params=dict(FID_COND_MRKT_DIV_CODE="J", FID_INPUT_ISCD=code), timeout=20)
    j = r.json()
    if j.get("rt_cd") != "0":
        raise RuntimeError(f"현재가 조회 실패: {j.get('msg1')}")
    return float(j["output"]["stck_prpr"])


def check():
    if not (KEY and SECRET and len(CANO) == 8):
        return False, "GitHub Secrets에 KIS_APP_KEY / KIS_APP_SECRET / KIS_ACCOUNT(8자리)가 다 있는지 확인해주세요"
    lines = [f"모드: {'모의투자' if MODE == 'paper' else '실전'} · 계좌 {mask(CANO)}"]
    try:
        token()
        lines.append("✅ 로그인(토큰 발급) 성공")
    except Exception as e:
        return False, "\n".join(lines + [f"❌ {e}"])
    try:
        held, s = balance()
        lines.append(f"✅ 잔고 조회 성공 · 예수금 {s['cash']:,}원 · 총평가 {s['total']:,}원 · 보유 {len(held)}종목")
        if s["total"] == 0:
            lines.append("(모의투자 1,000만 원은 보통 다음 영업일에 들어와요)")
    except Exception as e:
        return False, "\n".join(lines + [f"❌ {e}", "→ 계좌번호(KIS_ACCOUNT)가 모의투자 계좌가 맞는지 확인해주세요"])
    return True, "\n".join(lines)


def order_test(code="005930"):
    """장중 주문·취소 시험: 현재가보다 20% 낮게 1주 지정가 매수 → 바로 취소 (체결 안 됨)"""
    now = price(code)
    import krx
    lim = krx.floor_tick(now * 0.8)
    lines = [f"현재가 {now:,.0f}원 → 시험 주문가 {lim:,}원 (20% 아래라 체결 안 됨)"]
    o = order("buy", code, 1, lim, "00")
    lines.append(f"✅ 매수 주문 접수 (주문번호 {mask(o.get('odno'))})")
    ok = cancel(o, code)
    lines.append("✅ 주문 취소 성공" if ok else "❌ 주문 취소 실패 — 모의투자 앱에서 미체결 주문을 직접 취소해주세요")
    return ok, "\n".join(lines)


if __name__ == "__main__":
    ok, msg = check()
    if ok and "order" in sys.argv[1:]:
        try:
            ok2, m2 = order_test()
        except Exception as e:
            ok2, m2 = False, f"❌ 주문 시험 실패: {e}"
        ok, msg = ok and ok2, msg + "\n" + m2
    print(msg)
    tg, chat = os.environ.get("TELEGRAM_TOKEN", "").strip(), os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if tg and chat:
        requests.post(f"https://api.telegram.org/bot{tg}/sendMessage", timeout=20,
                      data=dict(chat_id=chat, text="[한투 연결 확인]\n" + msg))
    sys.exit(0 if ok else 1)

