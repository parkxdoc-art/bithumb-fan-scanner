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


if __name__ == "__main__":
    ok, msg = check()
    print(msg)
    tg, chat = os.environ.get("TELEGRAM_TOKEN", "").strip(), os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if tg and chat:
        requests.post(f"https://api.telegram.org/bot{tg}/sendMessage", timeout=20,
                      data=dict(chat_id=chat, text="[한투 연결 확인]\n" + msg))
    sys.exit(0 if ok else 1)
