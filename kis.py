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


TOKEN_FILE = os.environ.get("KIS_TOKEN_FILE", "").strip()   # 12/22: GitHub 실행 안에서만 — 1분 확인마다 새 토큰을 받지 않게 파일에 잠깐 보관 (한투는 토큰 발급이 1분에 1번)


def _tid():
    import hashlib
    return hashlib.sha256(f"{MODE}:{KEY}".encode()).hexdigest()[:16]


def token():
    if _TOKEN.get("t") and _TOKEN["exp"] > time.time() + 60:
        return _TOKEN["t"]
    if TOKEN_FILE:
        try:
            import json
            with open(TOKEN_FILE, encoding="utf-8") as f:
                j = json.load(f)
            if j.get("id") == _tid() and j.get("exp", 0) > time.time() + 300:
                _TOKEN.update(t=j["t"], exp=j["exp"])
                return _TOKEN["t"]
        except Exception:
            pass
    r = requests.post(f"{BASE}/oauth2/tokenP", timeout=20,
                      json=dict(grant_type="client_credentials", appkey=KEY, appsecret=SECRET))
    j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code != 200 or "access_token" not in j:
        raise RuntimeError(f"토큰 발급 실패 HTTP {r.status_code}: {j.get('error_description') or j.get('msg1') or r.text[:120]}")
    _TOKEN.update(t=j["access_token"], exp=time.time() + int(j.get("expires_in", 80000)))
    if TOKEN_FILE:
        try:
            import json
            fd = os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(dict(id=_tid(), t=_TOKEN["t"], exp=_TOKEN["exp"]), f)
        except Exception:
            pass
    return _TOKEN["t"]


def _h(tr_id):
    return {"content-type": "application/json; charset=utf-8", "authorization": f"Bearer {token()}",
            "appkey": KEY, "appsecret": SECRET, "tr_id": tr_id, "custtype": "P"}


def balance():
    """주식 잔고 조회 → (보유 종목 목록, 요약)"""
    tr = "VTTC8434R" if MODE == "paper" else "TTTC8434R"
    p = dict(CANO=CANO, ACNT_PRDT_CD=PRDT, AFHR_FLPR_YN="N", OFL_YN="", INQR_DVSN="02", UNPR_DVSN="01",
             FUND_STTL_ICLD_YN="N", FNCG_AMT_AUTO_RDPT_YN="N", PRCS_DVSN="00", CTX_AREA_FK100="", CTX_AREA_NK100="")
    # 12/28: 모의 서버가 장 시작 직후 가끔 연결이 안 됨(ConnectTimeout) → 조회만 3번까지 다시 해봄 (주문은 다시 안 보냄)
    for k in range(3):
        try:
            r = requests.get(f"{BASE}/uapi/domestic-stock/v1/trading/inquire-balance", headers=_h(tr), params=p, timeout=(8, 20))
            break
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
            if k == 2:
                raise
            time.sleep(5)
    j = r.json()
    if j.get("rt_cd") != "0":
        raise RuntimeError(f"잔고 조회 실패 ({j.get('msg_cd')}): {j.get('msg1')}")
    out2 = (j.get("output2") or [{}])[0]
    held = [dict(code=x["pdno"], name=x["prdt_name"], qty=int(x["hldg_qty"]), avg=float(x["pchs_avg_pric"]),
                 now=float(x["prpr"]), pct=float(x["evlu_pfls_rt"]),
                 sell=int(float(x.get("ord_psbl_qty", x["hldg_qty"]) or 0)))       # 12/22: 지금 팔 수 있는 수량 (익절 주문에 묶인 건 빠짐)
            for x in j.get("output1", []) if int(x.get("hldg_qty", 0)) > 0]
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


def fills(start, end):
    """체결 내역(최근 3개월) → [dict(date, time, side, code, name, qty, price)]"""
    out, fk, nk, cont = [], "", "", ""
    trs = _tr("TTTC0081R", "VTTC0081R", "TTTC8001R", "VTTC8001R")
    tr = trs[0]
    for _ in range(20):
        time.sleep(0.6)
        h = _h(tr)
        if cont:
            h["tr_cont"] = "N"
        p = dict(CANO=CANO, ACNT_PRDT_CD=PRDT, INQR_STRT_DT=start, INQR_END_DT=end, SLL_BUY_DVSN_CD="00", INQR_DVSN="00",
                 PDNO="", CCLD_DVSN="01", ORD_GNO_BRNO="", ODNO="", INQR_DVSN_3="00", INQR_DVSN_1="",
                 CTX_AREA_FK100=fk, CTX_AREA_NK100=nk, EXCG_ID_DVSN_CD="KRX")
        r = requests.get(f"{BASE}/uapi/domestic-stock/v1/trading/inquire-daily-ccld", headers=h, params=p, timeout=20)
        j = r.json()
        if j.get("rt_cd") != "0":
            if tr == trs[0] and not out:
                tr = trs[1]
                continue
            raise RuntimeError(f"체결 내역 조회 실패: {j.get('msg1')}")
        for x in j.get("output1", []):
            q = int(float(x.get("tot_ccld_qty") or 0))
            if q > 0:
                out.append(dict(date=x["ord_dt"], time=x.get("ord_tmd", ""), side="sell" if x.get("sll_buy_dvsn_cd") == "01" else "buy",
                                code=x["pdno"], name=x.get("prdt_name", x["pdno"]), qty=q, price=float(x.get("avg_prvs") or 0)))
        fk, nk = j.get("ctx_area_fk100", ""), j.get("ctx_area_nk100", "")
        cont = r.headers.get("tr_cont", "")
        if cont not in ("M", "F") or not nk.strip():
            break
    return out


def realized(days=90, cost=0.25):
    """체결 내역으로 실현 손익 (선입선출, 수수료·세금 왕복 cost% 대략) → [dict(date, name, code, won, pct)]"""
    from datetime import datetime, timedelta
    end = datetime.now() + timedelta(hours=9)
    fs = fills((end - timedelta(days=days)).strftime("%Y%m%d"), end.strftime("%Y%m%d"))
    fs.sort(key=lambda x: (x["date"], x["time"]))
    lots, res = {}, []
    for f in fs:
        if f["side"] == "buy":
            lots.setdefault(f["code"], []).append([f["qty"], f["price"]])
            continue
        q, cost_sum = f["qty"], 0.0
        while q > 0 and lots.get(f["code"]):
            lot = lots[f["code"]][0]
            t = min(q, lot[0])
            cost_sum += t * lot[1]
            lot[0] -= t
            q -= t
            if lot[0] == 0:
                lots[f["code"]].pop(0)
        sold = f["qty"] - q
        if sold <= 0 or cost_sum <= 0:
            continue
        won = sold * f["price"] - cost_sum - (sold * f["price"]) * cost / 100
        d = f["date"]
        res.append(dict(date=f"{d[:4]}-{d[4:6]}-{d[6:]}", name=f["name"], code=f["code"], won=round(won), pct=round(won / cost_sum * 100, 2)))
    return res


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

