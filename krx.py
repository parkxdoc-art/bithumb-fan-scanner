import os
"""국장(코스피·코스닥) 스윙 백테스트 — 코인 스캐너와 따로 도는 앱

Render 시작 명령: gunicorn -w 1 --threads 4 -b 0.0.0.0:$PORT krx:app
데이터: 네이버 금융 공개 차트(일봉) — 증권사 계좌·앱키 필요 없음
"""
import csv
import io
import re
import threading
import time
from bisect import bisect_left, bisect_right
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import requests
from flask import Flask, Response, jsonify, request

KST = timezone(timedelta(hours=9))
UA = {"User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"}
S = requests.Session()
S.headers.update(UA)

# ── 데이터 ──
CHART = "https://fchart.stock.naver.com/sise.nhn?symbol={}&timeframe=day&count={}&requestType=0"
ITEM = re.compile(r'data="(\d{8})\|([\d.]+)\|([\d.]+)\|([\d.]+)\|([\d.]+)\|(\d+)"')


def fetch_days(code, n=800):
    """일봉 [{t,o,h,l,c,v}] 오래된 것부터. 거래 정지 등으로 값 0인 봉은 뺌"""
    for k in range(3):
        try:
            r = S.get(CHART.format(code, n), timeout=10)
            out = []
            for d, o, h, l, c, v in ITEM.findall(r.text):
                o, h, l, c, v = float(o), float(h), float(l), float(c), float(v)
                if c > 0 and o > 0 and h > 0 and l > 0:
                    out.append(dict(t=datetime.strptime(d, "%Y%m%d"), o=o, h=h, l=l, c=c, v=v))
            return out
        except Exception:
            time.sleep(1 + k)
    return []


US_ERR = {}


def _us_fred(sym, t):
    fid = {"^IXIC": "NASDAQCOM", "^VIX": "VIXCLS"}[sym]
    r = requests.get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={fid}&cosd=2016-01-01", timeout=(5, t),
                     headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36", "Accept": "text/csv,*/*"})
    out = {}
    for line in r.text.splitlines()[1:]:
        x = line.strip().split(",")
        if len(x) == 2 and x[1] not in ("", "."):
            out[datetime.strptime(x[0], "%Y-%m-%d").date()] = float(x[1])
    return out, r.status_code


def _us_yahoo(sym, t):
    r = requests.get(f"https://query2.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(sym)}?range=10y&interval=1d", timeout=(5, t),
                     headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"})
    out = {}
    res = r.json()["chart"]["result"][0]
    for ts, c in zip(res["timestamp"], res["indicators"]["quote"][0]["close"]):
        if c:
            out[datetime.fromtimestamp(ts, timezone.utc).date()] = float(c)
    return out, r.status_code


def _us_naver(sym, t):
    """네이버 해외지수 (나스닥 .IXIC / VIX .VIX)"""
    code = {"^IXIC": ".IXIC", "^VIX": ".VIX"}[sym]
    out, st = {}, 0
    for page in range(1, 25):
        r = S.get(f"https://api.stock.naver.com/index/{code}/price?pageSize=100&page={page}", timeout=(5, t))
        st = r.status_code
        rows = r.json()
        if isinstance(rows, dict):
            rows = rows.get("result") or rows.get("datas") or []
        if not rows:
            break
        for x in rows:
            d = (x.get("localTradedAt") or x.get("localDate") or "")[:10].replace(".", "-")
            c = str(x.get("closePrice") or x.get("closePriceRaw") or "").replace(",", "")
            if len(d) == 10 and c:
                out[datetime.strptime(d.replace("-", ""), "%Y%m%d").date()] = float(c)
        if out and min(out) < datetime(2018, 1, 1).date():
            break
    return out, st


US_CACHE = {}


def _us_stooq(sym, t):
    """stooq 일봉 CSV (Date,Open,High,Low,Close,Volume)"""
    code = {"^IXIC": "^ndq", "^VIX": "^vix"}.get(sym, sym)
    r = S.get(f"https://stooq.com/q/d/l/?s={code}&i=d", timeout=t, headers={"User-Agent": "Mozilla/5.0"})
    out = {}
    for line in r.text.splitlines()[1:]:
        p = line.split(",")
        if len(p) >= 5:
            try:
                out[datetime.strptime(p[0], "%Y-%m-%d").date()] = float(p[4])
            except ValueError:
                pass
    return out, r.status_code


def fetch_us(sym, t=10, hosts=None):
    """미국 지수 일봉 {미국 날짜: 종가}. 네이버 해외지수 → 연준 통계(FRED) → 야후 → stooq. 실패하면 6시간 안에 받아 둔 값을 씀"""
    errs = []
    c = US_CACHE.get(sym)
    for nm, fn in (("네이버", _us_naver), ("FRED", _us_fred), ("야후", _us_yahoo), ("stooq", _us_stooq)):
        try:
            out, st = fn(sym, t)
            if len(out) >= 500:
                US_ERR[sym] = f"{nm}에서 받음"
                US_CACHE[sym] = (time.time(), out)
                return out
            errs.append(f"{nm} {st} {len(out)}일")
        except Exception as e:
            errs.append(f"{nm} {type(e).__name__}")
    if c and time.time() - c[0] < 6 * 3600:
        US_ERR[sym] = "지금은 못 받아서 " + ", ".join(errs) + f" · {int((time.time() - c[0]) / 60)}분 전에 받은 값 사용"
        return c[1]
    US_ERR[sym] = ", ".join(errs)
    return {}


# FOMC 결과 발표일(미국 날짜, 이틀 회의의 둘째 날 + 2020년 긴급 발표). 한국 시장은 다음 날 아침에 반응
FOMC = """2018-12-19 2019-01-30 2019-03-20 2019-05-01 2019-06-19 2019-07-31 2019-09-18 2019-10-30 2019-12-11
2020-01-29 2020-03-03 2020-03-15 2020-04-29 2020-06-10 2020-07-29 2020-09-16 2020-11-05 2020-12-16
2021-01-27 2021-03-17 2021-04-28 2021-06-16 2021-07-28 2021-09-22 2021-11-03 2021-12-15
2022-01-26 2022-03-16 2022-05-04 2022-06-15 2022-07-27 2022-09-21 2022-11-02 2022-12-14
2023-02-01 2023-03-22 2023-05-03 2023-06-14 2023-07-26 2023-09-20 2023-11-01 2023-12-13
2024-01-31 2024-03-20 2024-05-01 2024-06-12 2024-07-31 2024-09-18 2024-11-07 2024-12-18
2025-01-29 2025-03-19 2025-05-07 2025-06-18 2025-07-30 2025-09-17 2025-10-29 2025-12-10
2026-01-28 2026-03-18 2026-04-29 2026-06-17 2026-07-29 2026-09-16 2026-10-28 2026-12-09
2027-01-27 2027-03-17 2027-04-28 2027-06-09 2027-07-28 2027-09-15 2027-11-17""".split()   # 12/24: 2027 추가 (10/27 회의는 결정 없음 · 12월 회의는 11/17로 당겨짐)
FOMC_KR = set()   # 한국에서 피할 날: 발표 당일(발표 전 들고 넘어감) + 다음 날(반응)
for _d in FOMC:
    _t = datetime.strptime(_d, "%Y-%m-%d").date()
    FOMC_KR.update({_t, _t + timedelta(days=1)})


def universe(per_market=150):
    """코스피·코스닥 시가총액 상위 (네이버 모바일 API). [(코드, 이름, 시장)]"""
    out, errs = [], []
    for mk in ("KOSPI", "KOSDAQ"):
        got = []
        for page in range(1, 40):
            if len(got) >= per_market:
                break
            try:
                r = S.get(f"https://m.stock.naver.com/api/stocks/marketValue/{mk}?page={page}&pageSize=100", timeout=10)
                js = r.json()
                rows = js.get("stocks") or js.get("result") or []
            except Exception as e:
                errs.append(f"{mk} {page}쪽: {str(e)[:80]}")
                break
            if not rows:
                break
            for x in rows:
                code = x.get("itemCode") or x.get("reutersCode") or ""
                name = x.get("stockName") or x.get("itemName") or code
                kind = (x.get("stockEndType") or "stock").lower()
                # ETF·ETN·스팩·우선주 빼기
                if not re.fullmatch(r"\d{6}", code) or kind not in ("stock", ""):
                    continue
                if "스팩" in name or name.endswith(("우", "우B", "우C")) or re.search(r"\d+호$", name):
                    continue
                got.append((code, name, mk, len(got)))
        out += got[:per_market]
    return out, errs


DELISTED = {}      # 코드 → 폐지일 (생존자 편향 시험용)


def delisted(since="2018-12-01"):
    """KIND 상장폐지 목록 (코스피·코스닥, 이전상장·스팩 빼고) → [(코드, 이름, 시장, 0)]"""
    out = []
    try:
        import requests
        r = requests.post("https://kind.krx.co.kr/investwarn/delcompany.do",
                   data={"method": "searchDelCompanySub", "currentPageSize": "3000", "pageIndex": "1",
                         "fromDate": since, "toDate": datetime.now(KST).strftime("%Y-%m-%d"), "searchType": "", "marketType": ""},
                   headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
        for m in re.finditer(r"<tr[^>]*>(.*?)</tr>", r.text, re.S):
            row = m.group(1)
            mk = re.search(r"alt='(유가증권|코스피|코스닥|코넥스)[^']*'", row)
            cid = re.search(r"companysummary_open\('(\d{5})'\)", row)
            nm = re.search(r"title='([^']+)'", row)
            dt = re.search(r"(\d{4}-\d{2}-\d{2})", row)
            tds = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
            why = re.sub(r"<.*?>", "", tds[3]).strip() if len(tds) > 3 else ""
            name = nm.group(1) if nm else "?"
            if not (cid and dt and mk) or mk.group(1) == "코넥스" or "상장" in why and "폐지" not in why or "스팩" in name:
                continue
            code = cid.group(1) + "0"
            DELISTED[code] = dt.group(1)
            out.append((code, name + " (폐지)", "KOSDAQ" if mk.group(1) == "코스닥" else "KOSPI", 0))
    except Exception as e:
        print("KIND 실패", e)
    if not out:      # Render에서 KIND가 막힐 때: GitHub에서 받아 둔 목록(delisted.json, 12/17)
        try:
            import json
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "delisted.json"), encoding="utf-8") as f:
                for c, n, m, d in json.load(f):
                    DELISTED[c] = d
                    out.append((c, n, m, 0))
        except Exception as e:
            print("delisted.json 실패", e)
    return out


def sma(a, n):
    out, s = [None] * len(a), 0.0
    for i, x in enumerate(a):
        s += x
        if i >= n:
            s -= a[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def rsi(cl, n=14):
    out = [None] * len(cl)
    if len(cl) <= n:
        return out
    g = sum(max(cl[i] - cl[i - 1], 0) for i in range(1, n + 1)) / n
    l = sum(max(cl[i - 1] - cl[i], 0) for i in range(1, n + 1)) / n
    out[n] = 100 - 100 / (1 + g / l) if l else 100
    for i in range(n + 1, len(cl)):
        d = cl[i] - cl[i - 1]
        g = (g * (n - 1) + max(d, 0)) / n
        l = (l * (n - 1) + max(-d, 0)) / n
        out[i] = 100 - 100 / (1 + g / l) if l else 100
    return out


# ── 전략 (단타성 스윙: 며칠만 들고 빠르게 돌림) ──
ENTRIES = {
    "E": "E. 짧은 눌림: 2일 RSI 10 아래(이틀 새 크게 밀림) + 실험 이름의 추세 조건(60일선/200일선 위)",
    "F": "F. 3일 연속 하락: 3일 연속 종가 하락 + 200일선 위",
}
EXITS = {
    "5": "⑤ 종가가 5일선 위로 마감하면 정리",
    "R": "Ⓡ 2일 RSI가 70 위로 마감하면 정리 (반등 다 먹고 나옴)",
}
DEF = dict(days=2920, amount=500000, capital=5000000, maxPos=10, reinvest=50, minValue=30e8, limitBuf=1.0, lowLook=10, lowBuf=1.0,
           maxStop=12.0, maxHold=5, cost=0.25, cooldown=1)
# o: lb=지정가(종가 대비 %, 음수면 종가보다 싸게), sl=손절%, hold=최대 보유일, r2=2일 RSI 기준, ma=추세선(60/200),
#    rank=같은 날 신호 고르는 순서(val 거래대금 / r2 더 깊게 밀린 순 / rs 60일 강한 순), mkt=코스피 50일선 위만
_B = {"r2": 10, "ma": 200, "lb": -3, "sl": 12, "hold": 5, "rank": "r2", "pos": 10, "half": True}
_B4 = {**_B, "lb": -4}
# half=코스피 50일선 아래면 금액 절반 · nqSkip=간밤 나스닥 -2%↓면 안 삼 · nqLb=그때 지정가를 더 낮게 ·
# vixHalf/vixSkip=VIX가 N 이상이면 금액 절반/안 삼 · fomcSkip=FOMC 발표 당일·다음 날 안 삼
_FIN = {**_B, "fomcSkip": True}
VARIANTS = [
    ("⭐ 📈 최종: 종가 -4% · 익절 +3% · FOMC 쉬기", "E", "R", {**_FIN, "lb": -4, "tp": 3}),
    ("⚖️ 추천(균형): 종가 -3% · FOMC·나스닥 급락 날 쉬기", "E", "R", {**_FIN, "nqSkip": True}),
    ("📈 최고 수익: 종가 -4% · FOMC 쉬기", "E", "R", {**_FIN, "lb": -4}),
    ("🛡️ 최소 손실: 종가 -4% · FOMC·나스닥 급락 날 쉬기", "E", "R", {**_FIN, "lb": -4, "nqSkip": True}),
]
COMMON = ("공통 규칙: 코스피·코스닥 시총 상위 300 · 20일 평균 거래대금 30억↑ · 200일선 위 · 2일 RSI 10 아래(이틀 새 크게 밀림) → 다음 날 종가보다 싸게 지정가 · "
          "깊게 밀린 순서로 10자리 · 코스피 50일선 아래면 금액 절반 · FOMC 발표 당일·다음 날은 안 삼 · "
          "정리: 익절 +3%(⭐ 최종만) / 2일 RSI 70 넘으면 그날 종가 / 5일 지나면 / 산 가격 -12% 손절")


# ── 급등 후 눌림 (실험) ──
# spk=급등 기준(하루 +%), volx=급등날 거래량 배수, win=급등 뒤 며칠 안, pb=급등날 종가에서 몇 % 빠지면, keep=급등날 시가 위에서만
_P = {"pump": True, "spk": 15, "volx": 3, "win": 5, "pb": 10, "keep": True, "r2": None, "ma": None,
      "lb": -2, "sl": 10, "hold": 5, "rank": "val", "pos": 10, "half": True, "fomcSkip": True}
PUMP = [
    ("P1 +15%↑ 급등 → 5일 안에 -10% 눌림 · 시가 지지 · 종가 -2% 지정가 · 반등(RSI2 70) 정리 · 손절 -10% · 5일", "P", "R", _P),
    ("P2 = P1 + 눌림 -15%", "P", "R", {**_P, "pb": 15}),
    ("P3 상한가(+29%↑) → -10% 눌림", "P", "R", {**_P, "spk": 29}),
    ("P4 상한가(+29%↑) → -15% 눌림", "P", "R", {**_P, "spk": 29, "pb": 15}),
    ("P5 = P1 + 익절 +10%", "P", "R", {**_P, "tp": 10}),
    ("P6 = P1 + 최대 7일", "P", "R", {**_P, "hold": 7}),
    ("P7 = P1 + 지정가 종가 그대로", "P", "R", {**_P, "lb": 0}),
    ("P8 = P1 + 급등날 거래량 5배↑", "P", "R", {**_P, "volx": 5}),
    ("P9 = P1 + 200일선 위만", "P", "R", {**_P, "ma": 200}),
    ("P10 = P1 + 시가 지지 없음", "P", "R", {**_P, "keep": False}),
]
_Q = {**_P, "tp": 10, "minV": 10e8, "rank": "first"}
_FE = {**_FIN, "top": 150}                     # 최종 전략은 원래처럼 시장별 시총 상위 150(=300종목) · 거래대금 30억
PUMP2 = [
    ("Q1 급등 눌림 기본: +15% 급등 → -10% 눌림 · 시가 지지 · 익절 +10% (1,000종목 · 거래대금 10억↑)", "P", "R", _Q),
    ("Q2 = Q1 + 급등날 거래량 5배↑", "P", "R", {**_Q, "volx": 5}),
    ("Q3 = Q1 + 익절 +15%", "P", "R", {**_Q, "tp": 15}),
    ("Q4 = Q1 + 눌림 -7%", "P", "R", {**_Q, "pb": 7}),
    ("Q5 = Q1 + 상한가(+29%↑) 급등만", "P", "R", {**_Q, "spk": 29}),
    ("Q6 = Q1 + 지정가 종가 그대로", "P", "R", {**_Q, "lb": 0}),
    ("📈 최고 수익 혼자 (비교용)", "E", "R", {**_FE, "lb": -4}),
    ("⚖️ 추천(균형) 혼자 (비교용)", "E", "R", {**_FE, "nqSkip": True}),
]
COMBOS = {"pump2": [
    ("📈+🚀 최고 수익 + 급등 눌림 Q1 (같은 10자리)", [6, 0], {**_FE, "lb": -4}),
    ("📈+🚀 최고 수익 + 급등 눌림 Q2", [6, 1], {**_FE, "lb": -4}),
    ("⚖️+🚀 추천(균형) + 급등 눌림 Q1", [7, 0], {**_FE, "nqSkip": True}),
    ("⚖️+🚀 추천(균형) + 급등 눌림 Q2", [7, 1], {**_FE, "nqSkip": True}),
]}
# 12/17 익절 시험: 지금 실전(📈 + 🚀 Q2)에 짧은 익절(+3%·+5%)을 붙이면?
_Q2 = {**_Q, "volx": 5}
TPSET = [
    ("📈 지금 규칙 (익절 없음: RSI2 70 / 5일 / -12%)", "E", "R", {**_FE, "lb": -4}),
    ("📈 + 익절 +3%", "E", "R", {**_FE, "lb": -4, "tp": 3}),
    ("📈 + 익절 +5%", "E", "R", {**_FE, "lb": -4, "tp": 5}),
    ("🚀 Q2 지금 규칙 (익절 +10%)", "P", "R", _Q2),
    ("🚀 Q2 + 익절 +3%", "P", "R", {**_Q2, "tp": 3}),
    ("🚀 Q2 + 익절 +5%", "P", "R", {**_Q2, "tp": 5}),
    # 12/17 추가: 다음 날 아침 지정가를 1% 더 낮게(📈 종가 -5% · 🚀 종가 -3%) + 익절 +4%
    ("📈 지정가 1% 더 낮게(-5%) + 익절 +4%", "E", "R", {**_FE, "lb": -5, "tp": 4}),
    ("🚀 Q2 지정가 1% 더 낮게(-3%) + 익절 +4%", "P", "R", {**_Q2, "lb": -3, "tp": 4}),
    ("📈 + 익절 +4% (지정가 그대로)", "E", "R", {**_FE, "lb": -4, "tp": 4}),
    ("🚀 Q2 + 익절 +4% (지정가 그대로)", "P", "R", {**_Q2, "tp": 4}),
    ("📈 지정가 1% 더 낮게(-5%) + 익절 +3%", "E", "R", {**_FE, "lb": -5, "tp": 3}),
    ("🚀 Q2 지정가 1% 더 낮게(-3%) + 익절 +3%", "P", "R", {**_Q2, "lb": -3, "tp": 3}),
]
COMBOS["tp"] = [
    ("📈+🚀 지금 실전 (비교 기준)", [0, 3], {**_FE, "lb": -4}),
    ("📈+🚀 둘 다 익절 +3%", [1, 4], {**_FE, "lb": -4}),
    ("📈+🚀 둘 다 익절 +5%", [2, 5], {**_FE, "lb": -4}),
    ("📈 익절 +3% + 🚀 그대로(+10%)", [1, 3], {**_FE, "lb": -4}),
    ("⭐ 시험: 📈+🚀 지정가 1% 더 낮게 + 익절 +4%", [6, 7], {**_FE, "lb": -5}),
    ("📈+🚀 익절 +4% (지정가 그대로)", [8, 9], {**_FE, "lb": -4}),
    ("📈+🚀 지정가 1% 더 낮게 + 익절 +3%", [10, 11], {**_FE, "lb": -5}),
]
UNI = {"pump2": 500, "tp": 500}
SETS = {"final": None, "pump": PUMP, "pump2": PUMP2, "tp": TPSET}
# 12/17 나스닥 시험: 최종본(둘 다 익절 +3%) + 간밤 나스닥 급락이면 안 사기 / 들고 있으면 시가에 정리
_E3, _P3 = {**_FE, "lb": -4, "tp": 3}, {**_Q2, "tp": 3}
NQSET = [
    ("📈 최종 (익절 +3%)", "E", "R", _E3),
    ("🚀 최종 (익절 +3%)", "P", "R", _P3),
    ("📈 최종 + 나스닥 -2%↓면 시가 정리", "E", "R", {**_E3, "nqExit": 2}),
    ("🚀 최종 + 나스닥 -2%↓면 시가 정리", "P", "R", {**_P3, "nqExit": 2}),
    ("📈 최종 + 나스닥 -1.5%↓면 시가 정리", "E", "R", {**_E3, "nqExit": 1.5}),
    ("🚀 최종 + 나스닥 -1.5%↓면 시가 정리", "P", "R", {**_P3, "nqExit": 1.5}),
]
COMBOS["nq"] = [
    ("⭐ 최종본 그대로 (비교 기준)", [0, 1], {**_FE, "lb": -4}),
    ("최종 + 나스닥 -2%↓ 날 안 사기", [0, 1], {**_FE, "lb": -4, "nqSkip": True}),
    ("최종 + 나스닥 -2%↓면 들고 있는 것 시가 정리", [2, 3], {**_FE, "lb": -4}),
    ("최종 + 나스닥 -2%↓ 안 사기 + 시가 정리", [2, 3], {**_FE, "lb": -4, "nqSkip": True}),
    ("최종 + 나스닥 -1.5%↓ 안 사기", [0, 1], {**_FE, "lb": -4, "nqSkip": True, "nqThr": 1.5}),
    ("최종 + 나스닥 -1.5%↓ 안 사기 + 시가 정리", [4, 5], {**_FE, "lb": -4, "nqSkip": True, "nqThr": 1.5}),
]
UNI["nq"] = 500
SETS["nq"] = NQSET
# 12/17 손절 시험: 최종본(익절 +3%)에서 손절만 짧게 (지금 📈 -12% · 🚀 -10%)
SLSET = [
    ("📈 최종 손절 -12% (지금)", "E", "R", _E3),
    ("🚀 최종 손절 -10% (지금)", "P", "R", _P3),
]
for _s in (8, 6, 4):
    SLSET += [(f"📈 최종 + 손절 -{_s}%", "E", "R", {**_E3, "sl": _s}), (f"🚀 최종 + 손절 -{_s}%", "P", "R", {**_P3, "sl": _s})]
COMBOS["sl"] = [("⭐ 최종본 그대로 (📈 -12% · 🚀 -10%)", [0, 1], {**_FE, "lb": -4})] + \
    [(f"최종 + 둘 다 손절 -{_s}%", [2 + 2 * n, 3 + 2 * n], {**_FE, "lb": -4}) for n, _s in enumerate((8, 6, 4))]
UNI["sl"] = 500
SETS["sl"] = SLSET
# 12/18 나스닥 상승 시험: 간밤 나스닥이 오르면 더 공격적으로 (지정가 덜 낮게 / 금액 키우기 / 절반 규칙 풀기)
NQUPSET = [
    ("📈 최종", "E", "R", _E3), ("🚀 최종", "P", "R", _P3),
    ("📈 최종 + 나스닥 +1%↑면 지정가 1% 덜 낮게", "E", "R", {**_E3, "nqUpLb": (1.0, 1)}),
    ("🚀 최종 + 나스닥 +1%↑면 지정가 1% 덜 낮게", "P", "R", {**_P3, "nqUpLb": (1.0, 1)}),
    ("📈 최종 + 나스닥 +0.5%↑면 지정가 1% 덜 낮게", "E", "R", {**_E3, "nqUpLb": (0.5, 1)}),
    ("🚀 최종 + 나스닥 +0.5%↑면 지정가 1% 덜 낮게", "P", "R", {**_P3, "nqUpLb": (0.5, 1)}),
]
COMBOS["nqup"] = [
    ("⭐ 최종본 그대로 (비교 기준)", [0, 1], {**_FE, "lb": -4}),
    ("나스닥 +1%↑면 지정가 1% 덜 낮게 (더 잘 사지게)", [2, 3], {**_FE, "lb": -4}),
    ("나스닥 +0.5%↑면 지정가 1% 덜 낮게", [4, 5], {**_FE, "lb": -4}),
    ("나스닥 +1%↑면 금액 1.5배", [0, 1], {**_FE, "lb": -4, "nqUp": 1.0, "nqMul": 1.5}),
    ("나스닥 +1%↑면 코스피 약세여도 금액 절반 안 함", [0, 1], {**_FE, "lb": -4, "nqUp": 1.0, "nqNoHalf": True}),
    ("나스닥 +1%↑면 지정가 덜 낮게 + 금액 1.5배", [2, 3], {**_FE, "lb": -4, "nqUp": 1.0, "nqMul": 1.5}),
]
UNI["nqup"] = 500
SETS["nqup"] = NQUPSET
# 12/18 나스닥 크게 오른 날(+2%·+3%)만 공격적으로
NQUP3SET = [
    ("📈 최종", "E", "R", _E3), ("🚀 최종", "P", "R", _P3),
    ("📈 +0.5%↑ 지정가 1% 덜 낮게", "E", "R", {**_E3, "nqUpLb": (0.5, 1)}),
    ("🚀 +0.5%↑ 지정가 1% 덜 낮게", "P", "R", {**_P3, "nqUpLb": (0.5, 1)}),
    ("📈 +2%↑ 지정가 1% 덜 낮게", "E", "R", {**_E3, "nqUpLb": (2.0, 1)}),
    ("🚀 +2%↑ 지정가 1% 덜 낮게", "P", "R", {**_P3, "nqUpLb": (2.0, 1)}),
    ("📈 +3%↑ 지정가 1% 덜 낮게", "E", "R", {**_E3, "nqUpLb": (3.0, 1)}),
    ("🚀 +3%↑ 지정가 1% 덜 낮게", "P", "R", {**_P3, "nqUpLb": (3.0, 1)}),
    ("📈 +3%↑ 지정가 2% 덜 낮게", "E", "R", {**_E3, "nqUpLb": (3.0, 2)}),
    ("🚀 +3%↑ 지정가 2% 덜 낮게", "P", "R", {**_P3, "nqUpLb": (3.0, 2)}),
]
COMBOS["nqup3"] = [
    ("⭐ 최종본 그대로 (비교 기준)", [0, 1], {**_FE, "lb": -4}),
    ("나스닥 +0.5%↑ 지정가 1% 덜 낮게 (어제 1등)", [2, 3], {**_FE, "lb": -4}),
    ("나스닥 +2%↑ 지정가 1% 덜 낮게", [4, 5], {**_FE, "lb": -4}),
    ("나스닥 +3%↑ 지정가 1% 덜 낮게", [6, 7], {**_FE, "lb": -4}),
    ("나스닥 +3%↑ 지정가 2% 덜 낮게", [8, 9], {**_FE, "lb": -4}),
    ("나스닥 +2%↑ 금액 2배", [0, 1], {**_FE, "lb": -4, "nqUp": 2.0, "nqMul": 2, "nqNoHalf": True}),
    ("나스닥 +3%↑ 금액 1.5배", [0, 1], {**_FE, "lb": -4, "nqUp": 3.0, "nqMul": 1.5, "nqNoHalf": True}),
    ("나스닥 +3%↑ 금액 2배", [0, 1], {**_FE, "lb": -4, "nqUp": 3.0, "nqMul": 2, "nqNoHalf": True}),
    ("나스닥 +3%↑ 지정가 2% 덜 낮게 + 금액 2배", [8, 9], {**_FE, "lb": -4, "nqUp": 3.0, "nqMul": 2, "nqNoHalf": True}),
    ("+0.5%↑ 지정가 덜 낮게 + 나스닥 +3%↑ 금액 2배", [2, 3], {**_FE, "lb": -4, "nqUp": 3.0, "nqMul": 2, "nqNoHalf": True}),
]
UNI["nqup3"] = 500
SETS["nqup3"] = NQUP3SET
# 12/18 지정가 깊이 시험: 종가 대비 0% ~ -5% (최종 규칙: 익절 +3%)
LBSET = [("📈 지정가 종가 " + (f"{_l}%" if _l else "그대로"), "E", "R", {**_E3, "lb": _l}) for _l in (0, -1, -2, -3, -4, -5)] + \
        [("🚀 지정가 종가 " + (f"{_l}%" if _l else "그대로"), "P", "R", {**_P3, "lb": _l}) for _l in (0, -1, -2, -3)]
COMBOS["lb"] = [(f"📈 {'종가 그대로' if _l == 0 else f'종가 {_l}%'} + 🚀 -2%" + (" ⭐ 지금 최종" if _l == -4 else ""), [n, 8], {**_FE, "lb": -4})
                for n, _l in enumerate((0, -1, -2, -3, -4, -5))] + \
               [(f"📈 -4% + 🚀 {'종가 그대로' if _l == 0 else f'종가 {_l}%'}", [4, 6 + n], {**_FE, "lb": -4}) for n, _l in enumerate((0, -1)) ] + \
               [("📈 -4% + 🚀 -3%", [4, 9], {**_FE, "lb": -4})]
UNI["lb"] = 500
SETS["lb"] = LBSET
# 12/18 🚀 익절 시험: 지정가 -1% · -2% · 종가 그대로 × 익절 +3% ~ +7%
PTPSET = [("📈 최종 (-4% · 익절 +3%)", "E", "R", _E3)] + \
         [(f"🚀 {'종가 그대로' if _l == 0 else f'종가 {_l}%'} · 익절 +{_t}%", "P", "R", {**_P3, "lb": _l, "tp": _t}) for _l in (-2, -1, 0) for _t in (3, 4, 5, 6, 7)]
COMBOS["ptp"] = [(f"📈 -4% + 🚀 {'종가 그대로' if _l == 0 else f'종가 {_l}%'} · 익절 +{_t}%" + (" ⭐ 지금 최종" if (_l, _t) == (-2, 3) else ""), [0, 1 + n], {**_FE, "lb": -4})
                 for n, (_l, _t) in enumerate((_a, _b) for _a in (-2, -1, 0) for _b in (3, 4, 5, 6, 7))]
UNI["ptp"] = 500
SETS["ptp"] = PTPSET
# 12/18 익절 낮추기 시험: +2% · +2.5% · +3% (최종: 📈 -4% · 🚀 -1%)
TP2SET = [(f"📈 -4% · 익절 +{_t}%", "E", "R", {**_E3, "tp": _t}) for _t in (2, 2.5, 3)] + \
         [(f"🚀 -1% · 익절 +{_t}%", "P", "R", {**_P3, "lb": -1, "tp": _t}) for _t in (2, 2.5, 3)]
COMBOS["tp2"] = [("⭐ 최종 그대로: 둘 다 익절 +3%", [2, 5], {**_FE, "lb": -4}),
                 ("둘 다 익절 +2.5%", [1, 4], {**_FE, "lb": -4}),
                 ("둘 다 익절 +2%", [0, 3], {**_FE, "lb": -4}),
                 ("📈 +2% · 🚀 +3%", [0, 5], {**_FE, "lb": -4}),
                 ("📈 +3% · 🚀 +2%", [2, 3], {**_FE, "lb": -4}),
                 ("📈 +2.5% · 🚀 +3%", [1, 5], {**_FE, "lb": -4})]
UNI["tp2"] = 500
SETS["tp2"] = TP2SET
# 12/18 관리 도구 정리: 최종본 백테스트 (📈 -4% · 🚀 -1% · 둘 다 익절 +3%)
FINSET = [("📈 크게 밀린 종목 (종가 -4% · 익절 +3%)", "E", "R", _E3), ("🚀 급등 후 눌림 (종가 -1% · 익절 +3%)", "P", "R", {**_P3, "lb": -1})]
COMBOS["fin"] = [("⭐ 📈+🚀 최종본", [0, 1], {**_FE, "lb": -4})]
UNI["fin"] = 500
SETS["fin"] = FINSET
# 12/18 실전 100만 원 시드 시험: 몇 칸으로 나눌지 (1주 단위 · 번 돈 전부 다시 굴림)
COMBOS["seed"] = [("기준: 500만 원 · 10칸 · 번 돈 50% 굴림 (지금 백테스트)", [0, 1], {**_FE, "lb": -4})] + \
    [(f"100만 원 · {_n}칸 (한 종목 약 {100 // _n}만 원) · 1주 단위 · 완전 복리", [0, 1], {**_FE, "lb": -4, "pos": _n, "cap": 1e6, "reinv": 100, "intq": True})
     for _n in (10, 7, 5, 4, 3)]
UNI["seed"] = 500
SETS["seed"] = FINSET
# 12/24 시험: 계좌가 1,000만 원이 되면 몇 칸이 좋을까 (1주 단위 · 완전 복리 · 코스피 50일선 아래면 절반)
COMBOS["big"] = [(f"1,000만 원 · {_n}칸 (한 종목 약 {1000 // _n}만 원) · 완전 복리", [0, 1], {**_FE, "lb": -4, "pos": _n, "cap": 1e7, "reinv": 100, "intq": True})
                 for _n in (5, 10, 15, 20, 25)]
UNI["big"] = 500
SETS["big"] = FINSET
# 12/24 시험: 손절 % 바꾸기 (100만 원 · 10칸 · 완전 복리 · 1주 단위)
_SE, _SP = FINSET[0][3], FINSET[1][3]
SETS["slt"] = [(f"📈 손절 -{s}%", "E", "R", {**_SE, "sl": s}) for s in (10, 11, 12, 13)] + [(f"🚀 손절 -{s}%", "P", "R", {**_SP, "sl": s}) for s in (9, 10, 11)]
_SEED = {**_FE, "lb": -4, "pos": 10, "cap": 1e6, "reinv": 100, "intq": True}
COMBOS["slt"] = [("⭐ 지금: 📈 -12% · 🚀 -10%", [2, 5], _SEED), ("📈 -11% · 🚀 -10%", [1, 5], _SEED), ("📈 -10% · 🚀 -10%", [0, 5], _SEED),
                 ("📈 -13% · 🚀 -10%", [3, 5], _SEED), ("📈 -12% · 🚀 -9%", [2, 4], _SEED), ("📈 -12% · 🚀 -11%", [2, 6], _SEED),
                 ("📈 -11% · 🚀 -9%", [1, 4], _SEED)]
UNI["slt"] = 500
PUMP_COMMON = ("급등 후 눌림 공통: 시총 상위 300 · 거래대금 30억↑ · 급등날 거래량 3배↑(P8은 5배) · 급등 하나에 신호 한 번 · 다음 날 지정가 하루만 · "
               "10자리 · 코스피 50일선 아래면 금액 절반 · FOMC 앞뒤 쉬기 · 정리: 2일 RSI 70↑ / 최대 보유일 / 손절")


def _psig(cs, o, I):
    """급등날 뒤 win일 안에, 종가가 급등날 종가보다 pb% 이상 빠졌을 때 (keep이면 급등날 시가 위)"""
    out, va = [], I["va"]
    last = -999
    for i in range(22, len(cs)):
        for j in range(max(21, i - o["win"]), i):
            c0 = cs[j - 1]["c"]
            if c0 <= 0 or (cs[j]["c"] / c0 - 1) * 100 < o["spk"] or not va[j - 1] or cs[j]["v"] < va[j - 1] * o["volx"]:
                continue
            if cs[i]["c"] <= cs[j]["c"] * (1 - o["pb"] / 100) and (not o["keep"] or cs[i]["c"] > cs[j]["o"]) and j > last:
                out.append(i)
                last = j            # 급등 하나에 신호 한 번
                break
    return out


def _signals(cs):
    cl, vo = [x["c"] for x in cs], [x["v"] for x in cs]
    s5, s20, s60, s200, rs, r2 = sma(cl, 5), sma(cl, 20), sma(cl, 60), sma(cl, 200), rsi(cl), rsi(cl, 2)
    val = sma([x["c"] * x["v"] for x in cs], 20)
    sig = {k: set() for k in ENTRIES}
    for i in range(61, len(cs)):
        if r2[i] is not None and r2[i] < 10:
            sig["E"].add(i)
        if s200[i] and cl[i] > s200[i] and cl[i] < cl[i - 1] < cl[i - 2] < cl[i - 3]:
            sig["F"].add(i)
    rs60 = [None if i < 60 else (cl[i] / cl[i - 60] - 1) * 100 for i in range(len(cl))]
    return sig, dict(s5=s5, s20=s20, s60=s60, s200=s200, val=val, rs=rs, r2=r2, rs60=rs60, va=sma(vo, 20))


def _bt_coin(code, name, cs, p, mkt_ok, start, vlist=None, rank=0, mk=""):
    sig, I = _signals(cs)
    out = {}
    vtop = getattr(mkt_ok, "vtop", None)     # 12/21: '그때' 시장별 20일 거래대금 순위로 상위 N 확인 (지금 시총 순위 대신)
    for vi, (vn, ek, xk, o) in enumerate(vlist or VARIANTS):
        trades, free = [], 0
        H = o.get("hold", p["maxHold"])
        if o.get("top") and not vtop and rank >= o["top"]:
            out[vi] = []
            continue
        for i in (_psig(cs, o, I) if ek == "P" else sorted(sig[ek])):
            if i < free or i + 1 >= len(cs) or cs[i]["t"] < start:
                continue
            if (I["val"][i] or 0) < o.get("minV", p["minValue"]):
                continue
            if o.get("top") and vtop and not vtop(mk, cs[i]["t"], I["val"][i] or 0, o["top"]):
                continue
            if o.get("r2") is not None and not (I["r2"][i] is not None and I["r2"][i] < o["r2"]):
                continue
            if o.get("ma"):
                m = I["s60" if o["ma"] == 60 else "s200"][i]
                if not (m and cs[i]["c"] > m):
                    continue
            if o.get("mkt") and not mkt_ok(cs[i]["t"]):
                continue
            k = i + 1
            nqc, vix = mkt_ok.us(cs[k]["t"]) if hasattr(mkt_ok, "us") else (0.0, 0.0)
            lb = o.get("lb", p["limitBuf"])
            if o.get("nqLb") and nqc <= -2:
                lb = o["nqLb"]
            if o.get("nqUpLb") and nqc >= o["nqUpLb"][0]:      # 간밤 나스닥이 올랐으면 지정가를 덜 낮게(더 잘 사지게)
                lb = lb + o["nqUpLb"][1]
            limit = cs[i]["c"] * (1 + lb / 100)
            if cs[k]["l"] > limit:            # 다음 날 지정가 미체결 (갭 상승 후 안 내려옴)
                continue
            entry = min(cs[k]["o"], limit)
            stop = entry * (1 - o["sl"] / 100)
            tp = entry * (1 + o["tp"] / 100) if o.get("tp") else None
            peak, ex, why, j = entry, None, None, k
            for j in range(k, min(len(cs), k + H)):
                b = cs[j]
                if j > k and b["o"] <= stop:                       # 갭 하락으로 손절가 아래 시작
                    ex, why = b["o"], "손절(갭 하락)"
                    break
                if j > k and o.get("nqExit") and hasattr(mkt_ok, "us") and mkt_ok.us(b["t"])[0] <= -o["nqExit"]:
                    ex, why = b["o"], f"나스닥 -{o['nqExit']:g}%↓ 다음 날 시가 정리"
                    break
                if b["l"] <= stop:
                    ex, why = stop, "손절"
                    break
                peak = max(peak, b["h"])
                if code in DELISTED and j > k and b["v"] <= 0:   # 거래정지 → 못 팔고 폐지까지 감
                    ex, why = cs[-1]["c"] * 0.2, "거래정지→상장폐지(-80% 가정)"
                    j = len(cs) - 1
                    break
                if j == k:
                    continue
                if xk == "R" and I["r2"][j] is not None and I["r2"][j] > o.get("x2", 70):
                    ex, why = b["c"], f"RSI2 {o.get('x2', 70)} 넘어 정리"
                    break
                if tp and b["o"] >= tp:
                    ex, why = b["o"], "익절(갭 상승)"
                    break
                if tp and b["h"] >= tp:
                    ex, why = tp, "익절"
                    break
                if xk == "5" and I["s5"][j] and b["c"] > I["s5"][j]:
                    ex, why = b["c"], "5일선 회복 정리"
                    break
            if ex is None:
                if j - k + 1 >= H:
                    ex, why = cs[j]["c"], f"{H}일 지나 정리"
                elif code in DELISTED:
                    ex, why = cs[-1]["c"] * 0.2, "상장폐지(정리매매 -80% 가정)"
                else:
                    ex, why = cs[-1]["c"], "보유 중(기간 끝)"
            pct = (ex / entry - 1) * 100 - p["cost"]
            trades.append(dict(name=name, code=code, mktUp=mkt_ok(cs[i]["t"]), k5=mkt_ok.k5(cs[i]["t"]) if hasattr(mkt_ok, "k5") else 0.0, nq=nqc, vix=vix,
                               fomc=cs[k]["t"].date() in FOMC_KR, sig=cs[i]["t"], buy=cs[k]["t"], sell=cs[j]["t"], entry=entry,
                               exit=ex, stop=stop, why=why, hold=j - k + 1, pct=pct, won=p["amount"] * pct / 100,
                               peak=(peak / entry - 1) * 100, rsi=I["rs"][i], val=(I["val"][i] or 0) / 1e8,
                               kind=ek, tpPrice=tp, score={"val": -(I["val"][i] or 0), "r2": I["r2"][i] or 0, "rs": -(I["rs60"][i] or 0), "first": -1}[o.get("rank", "val")],
                               gross=p["amount"] * (ex / entry - 1)))
            free = j + p["cooldown"]
        out[vi] = trades
    return out


def _portfolio(cands, p, maxPos=None, o=None):
    """돈 한도: 시작 capital원 · 동시에 maxPos종목 · 한 번 = 굴리는 돈 ÷ maxPos
    전체 돈이 최고 기록을 넘을 때만 그 '새로 번 순수익'의 (100-reinvest)%를 따로 빼둠(다시 안 넣음).
    나머지 reinvest%는 굴리는 돈에 남아 복리. 손실은 굴리는 돈에서 빠지고, 다시 최고 기록을 넘기 전까지는 안 빼둠."""
    o = o or {}
    mp = maxPos or p["maxPos"]
    cands = sorted(cands, key=lambda t: (t["buy"], t.get("score", -t["val"])))
    pool, bank, open_, taken = float(p["capital"]), 0.0, [], []
    hw = float(p["capital"])
    skipped = 0

    def settle(o):
        nonlocal pool, bank, hw
        pool += o["won"]
        tot = pool + bank
        if tot > hw:
            put = (tot - hw) * (1 - p["reinvest"] / 100)
            pool -= put
            bank += put
            hw = tot
    today = {}
    for t in cands:
        still = []
        for x in sorted(open_, key=lambda x: x["sell"]):   # 산 날보다 먼저 판 매매는 정리 (같은 날 판 자리는 다음 날부터 씀)
            if x["sell"] < t["buy"]:
                settle(x)
            else:
                still.append(x)
        open_ = still
        down = not t.get("mktUp", True)
        cap = o["posDn"] if (down and o.get("posDn")) else mp
        if len(open_) >= cap or any(x["code"] == t["code"] for x in open_):
            skipped += 1
            continue
        if o.get("k5") is not None and t.get("k5", 0) <= o["k5"]:
            skipped += 1
            continue
        if o.get("perDay") and today.get(t["buy"], 0) >= o["perDay"]:
            skipped += 1
            continue
        if (o.get("nqSkip") and t.get("nq", 0) <= -float(o.get("nqThr", 2))) or (o.get("vixSkip") and t.get("vix", 0) >= o["vixSkip"]) \
                or (o.get("fomcSkip") and t.get("fomc")):
            skipped += 1
            continue
        amt = max(pool, 0) / mp
        nq_up = o.get("nqUp") is not None and t.get("nq", 0) >= o["nqUp"]
        if down and o.get("half") and not (nq_up and o.get("nqNoHalf")):
            amt *= 0.5
        if nq_up and o.get("nqMul"):
            amt *= o["nqMul"]
        if o.get("vixHalf") and t.get("vix", 0) >= o["vixHalf"]:
            amt *= 0.5
        if o.get("brake") and (hw - pool - bank) / hw * 100 >= o["brake"]:
            amt *= 0.5
        today[t["buy"]] = today.get(t["buy"], 0) + 1
        if o.get("intq"):                    # 1주 단위로만 (작은 시드 시험)
            amt = int(amt // t["entry"]) * t["entry"] if t.get("entry") else 0
            if amt <= 0:
                skipped += 1
                o["_noq"] = o.get("_noq", 0) + 1
                continue
        elif amt < 10000:
            skipped += 1
            continue
        x = dict(t, amount=amt, won=amt * t["pct"] / 100, gross=amt * (t["pct"] + p["cost"]) / 100)
        open_.append(x)
        taken.append(x)
    for x in sorted(open_, key=lambda x: x["sell"]):
        settle(x)
    return taken, dict(pool=pool, bank=bank, skipped=skipped)


def _summ(trades, p, start, end):
    trades = sorted(trades, key=lambda t: t["sell"])
    w = [t["won"] for t in trades]
    tot, eq, top, dd, ddp = 0.0, 0.0, 0.0, 0.0, 0.0
    for x in w:
        eq += x
        top = max(top, eq)
        dd = max(dd, top - eq)
        ddp = max(ddp, (top - eq) / (p["capital"] + top))
        tot += x
    wins = [x for x in w if x > 0]
    mid = start + (end - start) / 2
    q = [start + (end - start) * k / 4 for k in range(5)]
    quarters = [sum(t["won"] for t in trades if q[k] <= t["buy"] < q[k + 1]) for k in range(4)]
    loss = -sum(x for x in w if x < 0)
    down = [t for t in trades if not t.get("mktUp")]
    return dict(ddPct=ddp * 100, gross=sum(t.get("gross", 0) for t in trades), downN=len(down), downWon=sum(t["won"] for t in down), trades=len(trades), winRate=len(wins) / len(w) * 100 if w else 0, total=tot, maxDD=dd,
                pf=sum(wins) / loss if loss else None, first=sum(t["won"] for t in trades if t["buy"] < mid),
                second=sum(t["won"] for t in trades if t["buy"] >= mid),
                noTop5=tot - sum(sorted(w, reverse=True)[:5]), quarters=quarters, qStart=[x.strftime("%Y-%m-%d") for x in q[:4]],
                avgHold=sum(t["hold"] for t in trades) / len(trades) if trades else 0,
                exits=" / ".join(f"{k} {v}" for k, v in sorted(_count(t["why"] for t in trades).items())))


def _count(xs):
    d = {}
    for x in xs:
        d[x] = d.get(x, 0) + 1
    return d


JOB = dict(state="idle", msg="", result=None, check=None)


def backtest(p, prog=lambda m: None):
    p0 = p
    VL = SETS.get((p or {}).get("set")) or VARIANTS
    p = {**DEF, **{k: v for k, v in (p or {}).items() if k in DEF}}
    prog("종목 목록 받는 중…")
    hist = bool((p0 or {}).get("hist"))
    # 12/21 hist: 지금 시총 상위로 고르면 '살아남은 종목'만 들어감 → 코스피·코스닥 전 종목 + 상장폐지 종목을 넣고,
    #            📈 '상위 150'은 그날의 20일 평균 거래대금 순위(시장별)로 판단
    uni, errs = universe(3000 if hist else UNI.get((p0 or {}).get("set"), 150))
    if not uni:
        raise RuntimeError("종목 목록을 못 받았어요: " + "; ".join(errs[:2]))
    if (p0 or {}).get("delist"):
        prog("상장폐지 종목 목록 받는 중…")
        have = {u[0] for u in uni}
        dl = [u for u in delisted() if u[0] not in have]
        if not dl:
            errs.append("상장폐지 목록을 못 받았어요 (KIND)")
        uni = uni + dl
    idx = fetch_days("KOSPI", p["days"] + 200)
    if not idx:
        raise RuntimeError("코스피 지수를 못 받았어요")
    ic = [x["c"] for x in idx]
    i50 = sma(ic, 50)
    its = [x["t"] for x in idx]

    def mkt_ok(t):
        k = bisect_right(its, t) - 1
        return k >= 0 and i50[k] is not None and ic[k] > i50[k]

    def k5(t):
        k = bisect_right(its, t) - 1
        return (ic[k] / ic[k - 5] - 1) * 100 if k >= 5 else 0.0
    mkt_ok.k5 = k5
    prog("미국 나스닥·공포지수(VIX) 받는 중…")
    nq, vx = fetch_us("^IXIC"), fetch_us("^VIX")
    nqd, vxd = sorted(nq), sorted(vx)
    if len(nq) < 500:
        errs.append(f"나스닥 데이터를 못 받아서 나스닥 조건은 꺼짐 ({US_ERR.get('^IXIC', '')})")
    if len(vx) < 500:
        errs.append(f"VIX 데이터를 못 받아서 VIX 조건은 꺼짐 ({US_ERR.get('^VIX', '')})")

    def us(t):
        """한국 날짜 t 아침에 알고 있는 마지막 미국장: (나스닥 등락%, VIX)"""
        d = t.date() if hasattr(t, "date") else t
        a = bisect_left(nqd, d) - 1
        b = bisect_left(vxd, d) - 1
        chg = (nq[nqd[a]] / nq[nqd[a - 1]] - 1) * 100 if a >= 1 else 0.0
        return chg, (vx[vxd[b]] if b >= 0 else 0.0)
    mkt_ok.us = us

    end = idx[-1]["t"]
    start = end - timedelta(days=p["days"])
    per = {k: [] for k in range(len(VL))}
    done, used = [0], [0]

    def one(u):
        code, name, mk = u[:3]
        cs = fetch_days(code, p["days"] + 200)
        done[0] += 1
        if done[0] % 20 == 0:
            prog(f"일봉 받는 중… {done[0]}/{len(uni)}")
        if len(cs) < 120:
            return None
        used[0] += 1
        if hist:
            return (u, cs)
        return _bt_coin(code, name, cs, p, mkt_ok, start, VL, u[3] if len(u) > 3 else 0)

    if hist:
        got = []
        with ThreadPoolExecutor(6) as ex:
            got = [r for r in ex.map(one, uni) if r]
        prog("그날그날 거래대금 순위 계산 중…")
        day = {}
        for u, cs in got:
            vals = sma([x["c"] * x["v"] for x in cs], 20)
            for x, v in zip(cs, vals):
                if v:
                    day.setdefault((u[2], x["t"]), []).append(v)
        for kk in day:
            day[kk].sort(reverse=True)

        def vtop(mk, t, v, n):
            lst = day.get((mk, t))
            return not lst or len(lst) < n or v >= lst[n - 1]
        mkt_ok.vtop = vtop
        for u, cs in got:
            r = _bt_coin(u[0], u[1], cs, p, mkt_ok, start, VL, 0, u[2])
            for k, v in r.items():
                per[k] += v
        del got, day
    else:
        with ThreadPoolExecutor(6) as ex:
            for r in ex.map(one, uni):
                if r:
                    for k, v in r.items():
                        per[k] += v
    prog("계산 중…")
    vs, takenAll = [], {}
    for k, (vn, ek, xk, o) in enumerate(VL):
        unl = sum(t["won"] for t in per[k])
        taken, pf = _portfolio(per[k], p, o.get("pos"), o)
        takenAll[k] = taken
        s = _summ(taken, p, start, end)
        s.update(name=vn, entry=ek, exitKey=xk, unlimited=unl, cands=len(per[k]), skipped=pf["skipped"],
                 pool=pf["pool"], bank=pf["bank"], retPct=(pf["pool"] + pf["bank"] - p["capital"]) / p["capital"] * 100)
        vs.append(s)
    for cn, ks, o in COMBOS.get((p0 or {}).get("set"), []):      # 섞기: 여러 실험 신호를 같은 자리에서 같이 굴림
        cands = [t for kk in ks for t in per[kk]]
        pp = dict(p, capital=o.get("cap", p["capital"]), reinvest=o.get("reinv", p["reinvest"]))   # 조합마다 시작 돈·복리 비율 바꾸기
        o = dict(o)
        taken, pf = _portfolio(cands, pp, o.get("pos"), o)
        k = len(vs)
        takenAll[k] = taken
        s = _summ(taken, pp, start, end)
        if o.get("_noq"):
            cn = f"{cn} (1주도 못 사서 건너뜀 {o['_noq']}번)"
        s.update(cap=pp["capital"], name=cn, entry="mix", exitKey="mix", unlimited=sum(t["won"] for t in cands), cands=len(cands), skipped=pf["skipped"],
                 pool=pf["pool"], bank=pf["bank"], retPct=(pf["pool"] + pf["bank"] - pp["capital"]) / pp["capital"] * 100)
        vs.append(s)
    k0 = max(bisect_right(its, start) - 1, 0)
    kospi = dict(start=ic[k0], end=ic[-1], pct=(ic[-1] / ic[k0] - 1) * 100)
    kospi["won"] = p["capital"] * kospi["pct"] / 100
    i200 = sma(ic, 200)

    def run(ma):
        """코스피 지수를 그대로 사고팔기: 전날 종가가 이동평균 위면 들고, 아래면 현금 (바꿀 때마다 비용 0.1%)"""
        eq, top, mdd, inn, sw = 1.0, 1.0, 0.0, None, 0
        for k in range(k0 + 1, len(ic)):
            want = True if ma is None else (ma[k - 1] is not None and ic[k - 1] > ma[k - 1])
            if inn is not None and want != inn:
                eq *= 0.999
                sw += 1
            inn = want
            if want:
                eq *= ic[k] / ic[k - 1]
            top, mdd = max(top, eq), max(mdd, 1 - eq / max(top, eq))
        return dict(pct=(eq - 1) * 100, mdd=mdd * 100, switches=sw)
    bench = [dict(name="코스피 그냥 들고 있기", **run(None)), dict(name="코스피 50일선 위일 때만 들고 있기", **run(i50)),
             dict(name="코스피 200일선 위일 때만 들고 있기", **run(i200))]
    tdays = max(len(ic) - 1 - k0, 1)
    for v in vs:
        v["mddPct"] = v["ddPct"]
        v["perDay"] = v["trades"] / tdays
        v["yearPct"] = (max(1 + v["retPct"] / 100, 0) ** (365 / p["days"]) - 1) * 100
    for b in bench:
        b["yearPct"] = ((1 + b["pct"] / 100) ** (365 / p["days"]) - 1) * 100
    for k, v in enumerate(vs):
        eq, ys, ms = float(v.get("cap", p["capital"])), {}, {}
        for t in sorted(takenAll[k], key=lambda t: t["sell"]):
            y, m = f"{t['sell']:%Y}", f"{t['sell']:%Y-%m}"
            ys.setdefault(y, dict(n=0, win=0, won=0.0, base=eq))
            ms.setdefault(m, dict(n=0, win=0, won=0.0, base=eq))
            for d in (ys[y], ms[m]):
                d["n"] += 1
                d["win"] += t["won"] > 0
                d["won"] += t["won"]
            eq += t["won"]
        for d in list(ys.values()) + list(ms.values()):
            d["pct"] = d["won"] / d["base"] * 100 if d["base"] else 0
            d["winRate"] = d["win"] / d["n"] * 100 if d["n"] else 0
        v["years"], v["months"] = ys, ms
        v["posMonths"] = sum(1 for d in ms.values() if d["won"] > 0)
    ok = [k for k, v in enumerate(vs) if v["perDay"] >= 1 and all(x > 0 for x in v["quarters"]) and v["noTop5"] > 0]
    best = max(ok or range(len(vs)), key=lambda k: (vs[k]["total"] / vs[k]["maxDD"]) if vs[k]["maxDD"] else vs[k]["total"])
    return dict(set=(p0 or {}).get("set", "final"), hist=hist, delist=bool((p0 or {}).get("delist")), delistN=sum(1 for u in uni if u[0] in DELISTED), time=datetime.now(KST).strftime("%Y-%m-%d %H:%M"), params=p, stocks=len(uni), used=used[0],
                start=start.strftime("%Y-%m-%d"), end=end.strftime("%Y-%m-%d"), variants=vs, best=best, passed=ok, kospi=kospi, bench=bench,
                trades=sorted(takenAll[best], key=lambda t: t["buy"]),
                tradesBy=[sorted(takenAll[k], key=lambda t: t["buy"]) for k in range(len(vs))], errs=errs)


# ── 실전: 오늘 신호 + 모의매매 ──
PAPER_START = datetime(2026, 12, 15)      # 모의매매 시작: 이날 뜬 신호부터 (다음 날 매수)
PAPER_CAPITAL = 1000000     # 12/21: 실전 계획(100만 원 · 5칸)과 한투 모의 자동매매와 똑같이 (📊 모의 = 🤖 한투 모의)


def _market(n, errs):
    idx = fetch_days("KOSPI", n)
    if not idx:
        raise RuntimeError("코스피 지수를 못 받았어요")
    ic = [x["c"] for x in idx]
    i50 = sma(ic, 50)
    its = [x["t"] for x in idx]

    def mkt_ok(t):
        k = bisect_right(its, t) - 1
        return k >= 0 and i50[k] is not None and ic[k] > i50[k]

    def k5(t):
        k = bisect_right(its, t) - 1
        return (ic[k] / ic[k - 5] - 1) * 100 if k >= 5 else 0.0
    nq = fetch_us("^IXIC")
    nqd = sorted(nq)
    if len(nq) < 500:
        errs.append(f"나스닥 데이터를 못 받음 ({US_ERR.get('^IXIC', '')})")

    def us(t):
        d = t.date() if hasattr(t, "date") else t
        a = bisect_left(nqd, d) - 1
        chg = (nq[nqd[a]] / nq[nqd[a - 1]] - 1) * 100 if a >= 1 else 0.0
        return chg, 0.0
    mkt_ok.k5, mkt_ok.us = k5, us
    last_nq = None
    if len(nqd) >= 2:
        last_nq = dict(date=str(nqd[-1]), chg=(nq[nqd[-1]] / nq[nqd[-2]] - 1) * 100)
    return idx, i50, mkt_ok, last_nq


def tick(p):
    """국장 호가 단위 (2023년~ 코스피·코스닥 같음)"""
    for lim, t in ((2000, 1), (5000, 5), (20000, 10), (50000, 50), (200000, 100), (500000, 500)):
        if p < lim:
            return t
    return 1000


def floor_tick(p):
    t = tick(p)
    return int(p // t * t)


# 12/24: 증시 휴장일 (주말 말고) — 다음 거래일 계산에 씀 (화면 달력 CALHOL과 같게 유지)
KRX_HOL = {"2026-12-25", "2026-12-31", "2027-01-01", "2027-02-08", "2027-02-09", "2027-03-01", "2027-05-05", "2027-05-13",
           "2027-08-16", "2027-09-14", "2027-09-15", "2027-09-16", "2027-10-04", "2027-10-11", "2027-12-27", "2027-12-31"}


# 12/24: 늦게 여는 날 (연초 개장일 10시 · 수능날 10시) — 한투 아침 매수 시간을 그만큼 늦춤
OPEN_HOUR = {"2027-01-04": 10}


def is_trading_day(d):
    return d.weekday() < 5 and f"{d:%Y-%m-%d}" not in KRX_HOL


def _next_day(t):
    d = t + timedelta(days=1)
    while not is_trading_day(d):          # 12/24: 주말뿐 아니라 성탄절·연말 휴장 같은 휴장일도 건너뜀
        d += timedelta(days=1)
    return d


# 실전에 쓰는 신호 두 가지와, 그걸 섞은 전략
# 12/17 최종본: 📈+🚀 둘 다 익절 +3% (8년·상장폐지 230개 포함: 1년 27.4% · 최대 -7.4% · 이긴 비율 70% · 매년 플러스)
LIVE_V = [("📈 크게 밀린 종목", "E", "R", {**_FE, "lb": -4, "tp": 3}),
          ("🚀 급등 후 눌림", "P", "R", {**_Q, "volx": 5, "tp": 3, "lb": -1}),      # 12/18: 지정가 -2% → -1%
          ("📈 예전 규칙 (익절 없음)", "E", "R", {**_FE, "lb": -4}),
          ("🚀 예전 규칙 (익절 +10%)", "P", "R", {**_Q, "volx": 5})]
LIVE_S = [("📈+🚀 최종 (🚀 -1% · 익절 +3%)", [0, 1], {**_FE, "lb": -4, "pos": 10}),   # 12/24: 10칸
          ("📈+🚀 예전 규칙 (비교용)", [2, 3], {**_FE, "lb": -4, "pos": 10})]


def live(prog=lambda m: None):
    """오늘(장중이면 지금 가격 기준) 신호와 모의매매 상태. 장 마감 30분 전쯤 돌리면 실제 매매에 쓸 수 있음"""
    p = dict(DEF)
    errs = []
    prog("종목 목록 받는 중…")
    uni, e2 = universe(500)
    errs += e2
    if not uni:
        raise RuntimeError("종목 목록을 못 받았어요")
    prog("코스피·나스닥 받는 중…")
    idx, i50, mkt_ok, last_nq = _market(400, errs)
    today = idx[-1]["t"]
    kup = mkt_ok(today)
    nxt = _next_day(today)
    fomc = nxt.date() in FOMC_KR
    per = {k: [] for k in range(len(LIVE_V))}
    data, sigs, done = {}, [], [0]
    oE, oP = LIVE_V[0][3], LIVE_V[1][3]

    def one(u):
        cs = fetch_days(u[0], 320)
        done[0] += 1
        if done[0] % 50 == 0:
            prog(f"일봉 받는 중… {done[0]}/{len(uni)}")
        if len(cs) < 220 or cs[-1]["t"] != today:
            return None
        rank = u[3] if len(u) > 3 else 0
        r = _bt_coin(u[0], u[1], cs, p, mkt_ok, PAPER_START, LIVE_V, rank)
        sig, I = _signals(cs)
        i = len(cs) - 1
        val = I["val"][i] or 0
        got = []
        base = dict(code=u[0], name=u[1], mk=u[2], close=cs[i]["c"], r2=I["r2"][i] or 0, val=val / 1e8, chg=(cs[i]["c"] / cs[i - 1]["c"] - 1) * 100)
        if rank < oE["top"] and I["r2"][i] is not None and I["r2"][i] < 10 and I["s200"][i] and cs[i]["c"] > I["s200"][i] and val >= oE.get("minV", p["minValue"]):
            got.append(dict(base, kind="E", lb=oE["lb"], sl=oE["sl"], tp=oE.get("tp"), pri=I["r2"][i]))
        ps = _psig(cs, oP, I)
        if ps and ps[-1] == i and val >= oP["minV"]:
            got.append(dict(base, kind="P", lb=oP["lb"], sl=oP["sl"], tp=oP["tp"], pri=-1))
        # 들고 있는 종목 표시에 필요한 최근 30일만 남김 (메모리 아끼기)
        return u, cs[-30:], r, got, I["r2"][i]

    r2now = {}
    with ThreadPoolExecutor(6) as ex:
        for res in ex.map(one, uni):
            if not res:
                continue
            u, tail, r, got, r2v = res
            data[u[0]] = (u, tail)
            r2now[u[0]] = r2v
            for k, v in r.items():
                per[k] += v
            sigs += got
    prog("계산 중…")
    sigs.sort(key=lambda x: x["pri"])
    out = []
    for sn, ks, o in LIVE_S:
        cands = [t for k in ks for t in per[k]]
        kinds = {LIVE_V[k][1] for k in ks}
        tpk = {LIVE_V[k][1]: LIVE_V[k][3].get("tp") for k in ks}     # 전략마다 익절 다름 (최종 +3% / 예전 규칙)
        taken, pf = _portfolio(cands, {**p, "capital": PAPER_CAPITAL}, o.get("pos"), o)
        mp = o.get("pos") or p["maxPos"]
        opn, sold, closed = [], [], []
        unreal = 0.0
        for t in taken:
            code = t["code"]
            tail = data[code][1]
            if t["why"] == "보유 중(기간 끝)":
                ki = next((j for j, b in enumerate(tail) if b["t"] == t["buy"]), 0)
                held = len(tail) - ki
                now = tail[-1]["c"]
                pnl = t["amount"] * ((now / t["entry"] - 1) * 100 - p["cost"]) / 100
                unreal += pnl
                opn.append(dict(name=t["name"], code=code, kind=t.get("kind"), buy=f"{t['buy']:%Y-%m-%d}", entry=t["entry"], now=now,
                                stop=floor_tick(t["stop"]), tp=floor_tick(t["tpPrice"]) if t.get("tpPrice") else None,
                                pct=(now / t["entry"] - 1) * 100, amount=t["amount"], won=pnl, held=held, left=5 - held, r2=r2now.get(code)))
            else:
                closed.append(t)
                if t["sell"] == today:
                    sold.append(dict(name=t["name"], code=code, kind=t.get("kind"), why=t["why"], pct=t["pct"], won=t["won"]))
        holding = {x["code"] for x in opn}
        free = max(mp - len(opn), 0)
        pool = pf["pool"]
        amt = pool / mp * (0.5 if (not kup and o.get("half")) else 1)
        orders, seen = [], set()
        for x in sigs:
            if x["kind"] not in kinds or x["code"] in holding or x["code"] in seen:
                continue
            seen.add(x["code"])
            lim = floor_tick(x["close"] * (1 + x["lb"] / 100))
            orders.append(dict(x, limit=lim, stop=floor_tick(lim * (1 - x["sl"] / 100)), tpPrice=floor_tick(lim * (1 + tpk[x["kind"]] / 100)) if tpk.get(x["kind"]) else None,
                               amount=amt, qty=int(amt // lim) if lim else 0))
        # 12/24: 🤖 한투가 쓸 전체 신호 (📊 장부가 들고 있는 종목도 빼지 않음 — 한투는 자기 계좌 기준으로 자리·금액 계산)
        allo, seen2 = [], set()
        for x in sigs:
            if x["kind"] not in kinds or x["code"] in seen2:
                continue
            seen2.add(x["code"])
            lim = floor_tick(x["close"] * (1 + x["lb"] / 100))
            allo.append(dict(x, limit=lim, stop=floor_tick(lim * (1 - x["sl"] / 100)), tpPrice=floor_tick(lim * (1 + tpk[x["kind"]] / 100)) if tpk.get(x["kind"]) else None))
        real = sum(t["won"] for t in closed)
        out.append(dict(name=sn, nqSkip=False, slots=mp, free=free, orders=orders[:free], spare=orders[free:free + 5], all=allo[:15],
                        open=opn, sold=sold, fomc=fomc,
                        paper=dict(start=f"{PAPER_START:%Y-%m-%d}", capital=PAPER_CAPITAL, pool=pool, bank=pf["bank"], realized=real,
                                   unreal=unreal, equity=PAPER_CAPITAL + real + unreal, trades=len(closed),
                                   wins=sum(1 for t in closed if t["won"] > 0),
                                   closed=[dict(sell=f"{t['sell']:%Y-%m-%d}", won=round(t["won"]), name=t["name"], kind=t.get("kind")) for t in closed],
                                   recent=[dict(name=t["name"], code=t["code"], kind=t.get("kind"), buy=f"{t['buy']:%Y-%m-%d}", sell=f"{t['sell']:%Y-%m-%d}",
                                                why=t["why"], pct=t["pct"], won=t["won"]) for t in sorted(closed, key=lambda t: t["sell"], reverse=True)[:15]])))
    return dict(time=datetime.now(KST).strftime("%Y-%m-%d %H:%M"), today=f"{today:%Y-%m-%d}", next=f"{nxt:%Y-%m-%d}",
                kospi=dict(close=idx[-1]["c"], ma50=i50[-1], up=kup), nasdaq=last_nq, fomcNext=fomc,
                stocks=len(uni), used=len(data), sigCount=len(sigs), strategies=out, errs=errs)


def check():
    """데이터가 제대로 오는지 빠르게 점검"""
    t0 = time.time()
    ex = ThreadPoolExecutor(2)
    fn = ex.submit(fetch_us, "^IXIC", 3)
    fv = ex.submit(fetch_us, "^VIX", 3)
    uni, errs = universe(20)
    sam = fetch_days("005930", 30)
    idx = fetch_days("KOSPI", 30)
    nq, vx = fn.result(), fv.result()
    ex.shutdown(wait=False)
    if nq:
        d = max(nq)
        errs = errs + [f"나스닥 {len(nq)}일치 · 마지막 {d} {nq[d]:,.0f} ({US_ERR.get('^IXIC', '')})"]
    else:
        errs = errs + [f"나스닥 못 받음 ({US_ERR.get('^IXIC', '')})"]
    if vx:
        d = max(vx)
        errs = errs + [f"VIX {len(vx)}일치 · 마지막 {d} {vx[d]:.1f} ({US_ERR.get('^VIX', '')})"]
    else:
        errs = errs + [f"VIX 못 받음 ({US_ERR.get('^VIX', '')})"]
    return dict(ok=bool(uni and sam and idx), stocks=len(uni), sample=[u[1] for u in uni[:6]],
                samsung=f"{sam[-1]['t']:%Y-%m-%d} 종가 {sam[-1]['c']:,.0f}원" if sam else "못 받음",
                kospi=f"{idx[-1]['t']:%Y-%m-%d} {idx[-1]['c']:,.2f}" if idx else "못 받음",
                errs=errs, sec=round(time.time() - t0, 1))


# ── 웹 ──
app = Flask(__name__)


@app.after_request
def nocache(r):
    r.headers["Cache-Control"] = "no-store"
    return r


@app.get("/manifest.json")
def manifest():
    return jsonify(name="국장 스윙 스캐너", short_name="국장 스윙", start_url="/", scope="/", display="standalone",
                   background_color="#f7f3f3", theme_color="#a3142a", lang="ko",
                   icons=[dict(src="/static/krx-icon-192.png", sizes="192x192", type="image/png"),
                          dict(src="/static/krx-icon-512.png", sizes="512x512", type="image/png"),
                          dict(src="/static/krx-icon-maskable.png", sizes="512x512", type="image/png", purpose="maskable")])


@app.get("/sw.js")
def sw():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "sw.js"), encoding="utf-8") as f:
        return Response(f.read(), mimetype="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/")
def home():
    return Response(PAGE, mimetype="text/html")


@app.get("/api/check")
def api_check():
    try:
        return jsonify(check())
    except Exception as e:
        return jsonify(ok=False, errs=[str(e)[:200]])


@app.post("/api/bt")
def api_bt():
    if JOB["state"] == "running":
        return jsonify(ok=False, msg="이미 도는 중이에요")
    body = request.get_json(silent=True) or {}

    def run():
        JOB.update(state="running", msg="시작", result=None)
        try:
            JOB["result"] = backtest(body, lambda m: JOB.update(msg=m))
            JOB.update(state="done", msg="완료")
        except Exception as e:
            JOB.update(state="error", msg=str(e)[:300])

    threading.Thread(target=run, daemon=True).start()
    return jsonify(ok=True)


@app.get("/api/bt")
def api_bt_status():
    r = JOB["result"]
    view = None
    if r:
        view = {k: v for k, v in r.items() if k not in ("trades", "tradesBy")}
        view["tradesCount"] = len(r["trades"])
    return jsonify(state=JOB["state"], msg=JOB["msg"], result=view)


LIVEJOB = dict(state="idle", msg="", result=None, at=0)


@app.post("/api/live")
def api_live():
    if LIVEJOB["state"] == "running":
        return jsonify(ok=True)
    if LIVEJOB["result"] and time.time() - LIVEJOB["at"] < 600 and not (request.get_json(silent=True) or {}).get("force"):
        return jsonify(ok=True)

    def run():
        LIVEJOB.update(state="running", msg="시작")
        try:
            LIVEJOB.update(result=live(lambda m: LIVEJOB.update(msg=m)), state="done", msg="완료", at=time.time())
        except Exception as e:
            LIVEJOB.update(state="error", msg=str(e)[:300])
    threading.Thread(target=run, daemon=True).start()
    return jsonify(ok=True)


@app.get("/api/live")
def api_live_status():
    return jsonify(state=LIVEJOB["state"], msg=LIVEJOB["msg"], result=LIVEJOB["result"])


@app.after_request
def _cors(r):
    if request.path.startswith("/api/cal/"):
        r.headers["Access-Control-Allow-Origin"] = "*"
    return r


@app.get("/api/cal/krx")
def cal_krx():
    """수익달력용: 국장 모의매매(📈+🚀 추천) 끝난 매매 — 마지막으로 '오늘 신호 불러오기'한 결과 기준"""
    r = LIVEJOB.get("result")
    if not r:
        # 12/19: 계산이 실패하거나 10분 넘게 멈춰 있으면 다시 시작 (예전엔 '계산 중'에서 영영 안 넘어갈 수 있었음)
        stuck = LIVEJOB["state"] == "running" and time.time() - LIVEJOB.get("started", time.time()) > 600
        if LIVEJOB["state"] != "running" or stuck:
            LIVEJOB.update(state="running", msg="수익달력용 모의매매 계산 중", started=time.time())

            def _calc():
                try:
                    LIVEJOB.update(result=live(), state="done", at=time.time())
                except Exception as e:
                    LIVEJOB.update(state="error", msg=f"모의매매 계산 실패: {str(e)[:100]}")
            threading.Thread(target=_calc, daemon=True).start()
        return jsonify(ok=False, msg="국장 모의매매를 계산 중이에요. 3~4분 뒤 다시 열어주세요.")
    pp = r["strategies"][0]["paper"]
    return jsonify(ok=True, time=r["time"], trades=pp.get("closed", []))


KIS_CACHE = {}


@app.get("/api/cal/kis")
def cal_kis():
    """수익달력용: 한투 모의투자 자동매매 실현 손익 (Render 환경변수에 KIS 키가 있어야 함)"""
    try:
        import kis
        if not (kis.KEY and kis.SECRET and len(kis.CANO) == 8):
            return jsonify(ok=False, msg="Render 환경변수에 KIS_APP_KEY · KIS_APP_SECRET · KIS_ACCOUNT를 넣어야 보여요")
        if KIS_CACHE.get("at", 0) > time.time() - 600:
            return jsonify(ok=True, time=KIS_CACHE["time"], trades=KIS_CACHE["trades"])
        tr = kis.realized(90)
        KIS_CACHE.update(at=time.time(), time=datetime.now(KST).strftime("%Y-%m-%d %H:%M"), trades=tr)
        return jsonify(ok=True, time=KIS_CACHE["time"], trades=tr)
    except Exception as e:
        return jsonify(ok=False, msg=f"한투 조회 실패: {str(e)[:120]}")


@app.get("/api/csv")
def api_csv():
    r = JOB["result"]
    if not r:
        return Response("결과가 없어요", status=404)
    p, buf = r["params"], io.StringIO()
    w = csv.writer(buf)
    w.writerow([f"국장 스윙 백테스트 (일봉): {r['start']}~{r['end']} · 코스피·코스닥 시총 상위 {r['stocks']}종목 중 {r['used']}개 · "
                f"20일 평균 거래대금 {p['minValue'] / 1e8:.0f}억↑ · 지정가(종가 -3% 또는 -4%)는 다음 날만 · 손절 -12% · 최대 5일 · "
                f"시작 {p['capital']:,}원 · 동시에 최대 10종목(12자리는 실험 이름에) · 한 번 = 굴리는 돈 ÷ 자리 수 · 전체 돈이 최고 기록을 넘을 때 새로 번 순수익의 {100 - p['reinvest']}%는 따로 빼두고 {p['reinvest']}%는 다시 굴림(복리) · 비용(수수료+세금) 왕복 {p['cost']}% 가정 · "
                f"갭 하락은 시가에 손절 · 판 다음 날부터 같은 종목 다시 살 수 있음 · " + ("[편향 뺀 시험: 코스피·코스닥 전 종목 + 상장폐지 · 📈 상위 150은 그날 20일 거래대금 순위] " if r.get("hist") else "") + (f"상장폐지 종목 {r.get('delistN', 0)}개 포함(시총 순위 없이 전부 넣음 · 폐지 때 들고 있으면 -80% 가정 · 거래정지 되면 못 팔고 폐지까지)" if r.get("delist") else "시총 상위는 지금 기준이라 예전에 망한 종목은 빠져 있음(결과가 실제보다 좋게 나올 수 있음)")])
    qs = r["variants"][0]["qStart"]
    k = r["kospi"]
    w.writerow([f"비교: 코스피 그냥 들고 있기 {k['start']:,.0f} → {k['end']:,.0f} = {k['pct']:+.1f}% ({p['capital']:,}원이면 {k['won']:+,.0f}원)"])
    if r.get("errs"):
        w.writerow(["주의: " + " / ".join(r["errs"])])
    w.writerow(["비교 방법", "수익률%", "1년 평균(복리)%", "가장 크게 빠진 폭%", "사고판 횟수"])
    for b in r.get("bench", []):
        w.writerow([b["name"], round(b["pct"], 1), round(b.get("yearPct", 0), 1), round(-b["mdd"], 1), b["switches"]])
    w.writerow([])
    w.writerow(["실험", "하루 평균 매매", "1년 평균(복리)%", "비용 빼기 전 손익(원)", "끝 수익률%", "굴리는 돈(원)", "빼둔 돈(원)", "가장 크게 빠진 폭%(그때까지 최고 돈 기준)", "신호", "자리 없어 못 산 신호", "참고: 돈 한도 없을 때 손익(원)",
                "코스피 50일선 아래서 산 매매", "그때 손익(원)", "매매", "이긴 비율%", "총 손익(원)", "가장 크게 잃은 구간(원)", "번돈/잃은돈", "앞쪽 절반(원)", "뒤쪽 절반(원)",
                "큰 수익 5번 빼면(원)", "평균 보유(일)", "청산 종류"] + [f"{d}~ 구간(원)" for d in qs] + ["통과"])
    for k, v in enumerate(r["variants"]):
        w.writerow([v["name"], round(v["perDay"], 2), round(v["yearPct"], 1), round(v["gross"]), round(v["retPct"], 1), round(v["pool"]), round(v["bank"]), round(-v["mddPct"], 1), v["cands"], v["skipped"], round(v["unlimited"]),
                    v["downN"], round(v["downWon"]), v["trades"], round(v["winRate"], 1), round(v["total"]), round(v["maxDD"]),
                    "" if v["pf"] is None else round(v["pf"], 2), round(v["first"]), round(v["second"]), round(v["noTop5"]),
                    round(v["avgHold"], 1), v["exits"]] + [round(x) for x in v["quarters"]] + ["⭐" if k == r["best"] else ("통과" if k in r["passed"] else "")])
    w.writerow([])
    w.writerow([PUMP_COMMON if r.get("set") in ("pump", "pump2", "tp", "nq", "sl", "nqup", "nqup3", "lb", "ptp", "tp2", "fin", "seed") else COMMON])
    vs = r["variants"]
    w.writerow([])
    w.writerow(["연도별"] + sum([[f"{v['name']} 매매", "성공률%", "손익(원)", "그해 수익률%"] for v in vs], []))
    yrs = sorted(set().union(*[v["years"].keys() for v in vs]))
    for y in yrs:
        row = [y]
        for v in vs:
            d = v["years"].get(y)
            row += [d["n"], round(d["winRate"], 1), round(d["won"]), round(d["pct"], 1)] if d else ["", "", "", ""]
        w.writerow(row)
    w.writerow(["전체"] + sum([[v["trades"], round(v["winRate"], 1), round(v["total"]), round(v["retPct"], 1)] for v in vs], []))
    w.writerow([])
    w.writerow(["월별"] + sum([[f"{v['name']} 매매", "성공률%", "손익(원)", "그달 수익률%"] for v in vs], []))
    for m in sorted(set().union(*[v["months"].keys() for v in vs])):
        row = [m]
        for v in vs:
            d = v["months"].get(m)
            row += [d["n"], round(d["winRate"]), round(d["won"]), round(d["pct"], 1)] if d else ["", "", "", ""]
        w.writerow(row)
    w.writerow(["플러스인 달"] + sum([[f"{v['posMonths']}/{len(v['months'])}", "", "", ""] for v in vs], []))
    for vi, v in enumerate(vs):
        _log(w, v["name"], r["tradesBy"][vi] if r.get("tradesBy") else r["trades"])
    return Response("\ufeff" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=krx_swing_backtest.csv"})


def _log(w, name, trades):
    w.writerow([])
    w.writerow([f"매매 기록: {name}", "코드", "신호일", "산 날", "판 날", "산 가격", "판 가격", "손절선", "결과",
                "보유(일)", "수익률%", "넣은 돈(원)", "손익(원)", "코스피 50일선 위", "보유중 최고%", "RSI(14)", "20일 평균 거래대금(억)"])
    for t in trades:
        w.writerow([t["name"], t["code"], f"{t['sig']:%Y-%m-%d}", f"{t['buy']:%Y-%m-%d}", f"{t['sell']:%Y-%m-%d}", round(t["entry"]),
                    round(t["exit"]), round(t["stop"]), t["why"], t["hold"], round(t["pct"], 2), round(t["amount"]), round(t["won"]), "O" if t["mktUp"] else "X", round(t["peak"], 2),
                    "" if t["rsi"] is None else round(t["rsi"], 1), round(t["val"])])


PAGE = """<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>국장 스윙 스캐너</title>
<link rel="manifest" href="/manifest.json"><meta name="theme-color" content="#a3142a">
<link rel="icon" href="/static/krx-icon-192.png"><link rel="apple-touch-icon" href="/static/krx-icon-192.png">
<meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="국장 스윙"><style>
body{font-family:system-ui,-apple-system,"Noto Sans KR",sans-serif;margin:0;background:#f7f3f3;color:#1b1f23}
header{background:linear-gradient(135deg,#c41e3a,#8c1024);color:#fff;padding:16px;font-size:19px;font-weight:800;display:flex;align-items:center;gap:10px;position:sticky;top:0;z-index:5;box-shadow:0 2px 8px rgba(140,16,36,.25)}
header img{width:30px;height:30px;border-radius:8px}
.card{background:#fff;border-radius:16px;margin:12px;padding:14px 16px;box-shadow:0 1px 3px rgba(140,16,36,.08);border:1px solid #f3e3e5}
button,a.btn{display:block;width:100%;padding:14px;border:0;border-radius:12px;background:linear-gradient(135deg,#c41e3a,#a3142a);color:#fff;font-size:16px;font-weight:700;text-align:center;text-decoration:none;margin-top:8px;box-shadow:0 2px 6px rgba(163,20,42,.25)}
button:disabled{opacity:.55}
button.sub,a.sub{background:#fdecee;color:#a3142a;box-shadow:none}
.note{color:#5b6670;font-size:14px;line-height:1.6}
table{border-collapse:collapse;font-size:13px;width:100%}td,th{padding:6px 4px;border-bottom:1px solid #eef1f4;text-align:right;white-space:nowrap}
td:first-child,th:first-child{text-align:left;white-space:normal}.up{color:#2e7d32}.dn{color:#c62828}
.wrap{overflow-x:auto}
.tabs2{display:flex;gap:6px;margin:12px 12px 0;background:#f1e1e3;padding:5px;border-radius:14px}.tabs2 button{margin:0;padding:10px;font-size:15px;background:none;color:#8c1024;box-shadow:none}.tabs2 button.on{background:#fff;box-shadow:0 1px 3px rgba(140,16,36,.15)}
.srcs{display:flex;flex-wrap:wrap;gap:6px;margin:12px 12px 0}.srcs button{width:auto;margin:0;padding:8px 14px;font-size:14px;border-radius:20px}.srcs button.off{background:#fdecee;color:#a3142a;box-shadow:none}
.calk{display:grid;grid-template-columns:1fr 1fr;margin:12px;border:1px solid #f3e3e5;border-radius:16px;overflow:hidden;background:#fff}
.calk div{padding:12px 14px;border-right:1px solid #f3e3e5;border-bottom:1px solid #f3e3e5}.calk div:nth-child(2n){border-right:0}.calk div:nth-child(n+3){border-bottom:0}
.calk small{display:block;color:#5b6670;font-size:13px}.calk b{display:block;font-size:20px;margin-top:2px}.calk i{font-style:normal;font-size:12px;color:#5b6670}
.cnav{display:flex;align-items:center;justify-content:space-between}.cnav button{width:auto;margin:0;padding:8px 12px;font-size:14px}
.calg{display:grid;grid-template-columns:repeat(7,1fr);gap:4px;margin-top:12px}.calg div{min-height:64px;border-radius:10px;padding:5px 3px;font-size:12px;background:#faf6f6;border:1px solid transparent;cursor:pointer;line-height:1.25;overflow:hidden}
.calg .h{min-height:0;background:none;border:0;font-weight:700;color:#5b6670;cursor:default;text-align:center;font-size:13px}.calg .e{background:none;cursor:default}
.calg .pos{background:#e8f5e9;border-color:#c3e3c5}.calg .neg{background:#fdecee;border-color:#f5c6cc}.calg .sel{outline:2px solid #1d6fb8;outline-offset:-1px}
.calg .n{display:block;color:#5b6670}.calg .sun .n,.calg .hol .n{color:#c62828}.calg .sat .n{color:#1d6fb8}.calg .today .n{font-weight:800;text-decoration:underline}
.calg .v{display:block;font-weight:800;font-size:12px;letter-spacing:-.6px;margin-top:3px;word-break:break-all}.calg .hn{display:block;font-size:9.5px;letter-spacing:-.5px;white-space:nowrap;color:#c62828;font-weight:700;margin-top:3px}
.cin{width:100%;font-size:16px;padding:10px;border:1px solid #f3e3e5;border-radius:10px;margin-top:4px;box-sizing:border-box}
</style></head><body><header><img src="/static/krx-icon-192.png" alt="">국장 스윙 스캐너</header>
<a href="/static/dash.html" style="display:block;margin:12px 12px 0;font-weight:700;color:#a3142a;text-decoration:none">📊 모의매매 대시보드 한눈에 보기 →</a>
<div class="tabs2"><button id="tbS" class="on">📌 스캐너</button><button id="tbC">📅 수익달력</button></div>
<div id="pCal" hidden>
<div class="srcs" id="calSrc"></div>
<div class="calk" id="calKpi"></div>
<div class="card"><div class="cnav"><button class="sub" id="calPrev">◀</button><b id="calTitle" style="font-size:19px"></b><button class="sub" id="calNext">▶</button></div>
<div id="calSum" class="note" style="margin-top:8px"></div><div class="calg" id="calGrid"></div><p class="note" id="calMsg" style="margin:8px 0 0"></p></div>
<div class="card" id="calChart"></div>
<div class="card" id="calDay"></div>
<div class="card"><b>✍️ 내 실제 매매 손익 적기</b>
<div class="note" style="margin-top:8px">날짜<input class="cin" type="date" id="calInD"></div>
<div class="note">손익(원, 손실은 -)<input class="cin" type="number" id="calInW" step="1000" placeholder="예: 35000 또는 -12000"></div>
<div class="note">메모 (종목 등)<input class="cin" type="text" id="calInM" placeholder="예: 삼성전자 일부 정리"></div>
<button id="calAdd">추가</button><p class="note" style="margin:6px 0 0">직접 적은 기록은 이 폰의 국장 앱에만 저장돼요.</p></div>
</div>
<div id="pScan">
<div class="card"><b>📌 오늘 신호 · 모의매매</b><p class="note">15시쯤 누르면 지금 가격으로 계산해요 (1~2분).</p>
<button id="lv">오늘 신호 불러오기</button><div id="lvMsg" class="note" style="margin-top:8px"></div></div>
<div id="lvRes"></div>
<details class="card" style="padding:14px 16px"><summary style="font-weight:700;color:#5b6670">🔧 관리 도구 (데이터 점검 · 백테스트) — 평소엔 안 열어도 돼요</summary>
<div class="card"><b>1. 데이터 점검</b><p class="note">네이버 금융에서 종목 목록과 일봉이 잘 오는지 먼저 확인해요. 10초쯤 걸려요.</p>
<button class="sub" id="chk">데이터 점검</button><div id="chkOut" class="note"></div></div>
<div class="card"><b>2. 최종본 백테스트 (8년, 일봉)</b><p class="note">📈 크게 밀린 종목(종가 -4%) + 🚀 급등 후 눌림(종가 -1%) · 둘 다 익절 +3% · 📈 손절 -12% · 🚀 손절 -10% · 최대 5일 · 동시에 10종목 · 코스피 50일선 아래면 금액 절반 · FOMC 날 쉬기.<br>
코스피·코스닥 시총 상위 500종목 + 상장폐지 종목 포함 · 시작 500만 원 · 새로 번 순수익의 50%만 다시 굴려요. 화면을 꺼도 서버에서 계속 돌아요.</p>
<button id="bt">⭐ 최종본 백테스트 (상장폐지 포함 · 20~30분)</button><button id="bt12" class="sub">💰 100만 원 실전 시험: 10칸 · 7칸 · 5칸 · 4칸 · 3칸 (상장폐지 포함 · 20~30분)</button><button id="bt11" class="sub">🎯 익절 낮추기 시험: +2% · +2.5% · +3% (상장폐지 포함 · 30~40분)</button><div id="btMsg" class="note" style="margin-top:8px"></div></div>
<div id="res"></div>
</details>
</div>
<script>
const $=s=>document.querySelector(s);
const won=v=>(v>=0?"+":"")+Math.round(v).toLocaleString("ko-KR");const cl=v=>v>=0?"up":"dn";
$("#chk").onclick=async()=>{$("#chkOut").textContent="확인 중…";try{const ac=new AbortController();setTimeout(()=>ac.abort(),60000);const r=await (await fetch("/api/check",{signal:ac.signal})).json();
$("#chkOut").innerHTML=(r.ok?"✅ 정상이에요":"❌ 문제가 있어요")+`<br>종목 목록 ${r.stocks||0}개 (${(r.sample||[]).join(", ")})<br>삼성전자 ${r.samsung||"-"}<br>코스피 ${r.kospi||"-"}`+((r.errs||[]).length?`<br>${r.errs.map(e=>e.includes("못 받음")?"❌ "+e:"🇺🇸 "+e).join("<br>")}`:"")+(r.sec?` · ${r.sec}초`:"");}catch(e){$("#chkOut").textContent="응답이 없어요. 새로고침하고 1분 뒤 다시 눌러주세요.";}};
function show(r){if(!r){$("#res").innerHTML="";return;}const vs=r.variants;
const pc=v=>`<span class="${cl(v)}">${v>=0?"+":""}${v.toFixed(1)}%</span>`;
const cards=vs.map(v=>{const ys=Object.keys(v.years||{}).sort();
return `<div class="card"><b>${v.name}</b>
<p style="font-size:22px;margin:8px 0">1년 평균 ${pc(v.yearPct||0)} <small class="note">(8년 ${v.retPct>=0?"+":""}${v.retPct.toFixed(1)}%)</small></p>
<p class="note">가장 크게 빠진 폭 <span class="dn">-${(v.mddPct||0).toFixed(1)}%</span> · 성공률 <b>${v.winRate.toFixed(1)}%</b> · 매매 ${v.trades}번 (하루 ${(v.perDay||0).toFixed(2)}번)<br>
플러스인 달 ${v.posMonths||0}/${Object.keys(v.months||{}).length} · 총 손익 <span class="${cl(v.total)}">${won(v.total)}원</span></p>
<div class="wrap"><table><tr><th>연도</th><th>매매</th><th>성공률</th><th>손익(원)</th><th>수익률</th></tr>
${ys.map(y=>{const d=v.years[y];return `<tr><td>${y}</td><td>${d.n}</td><td>${d.winRate.toFixed(0)}%</td><td class="${cl(d.won)}">${won(d.won)}</td><td>${pc(d.pct)}</td></tr>`}).join("")}</table></div></div>`}).join("");
$("#res").innerHTML=`<div class="card"><b>${(r.set||"").startsWith("pump")?"🚀 급등 후 눌림 ":""}결과 · ${r.start} ~ ${r.end}</b><p class="note">${r.stocks}종목 중 ${r.used}개 계산 · <span class="up">초록 = 수익</span>, <span class="dn">빨강 = 손실</span><br>
${(r.bench||[]).map(b=>`비교 · ${b.name}: 1년 ${pc(b.yearPct||0)} (가장 크게 빠진 폭 <span class="dn">-${b.mdd.toFixed(1)}%</span>)`).join("<br>")}
${(r.errs||[]).length?`<br>주의: ${r.errs.join(" / ")}`:""}</p></div>${cards}
<div class="card"><a class="btn" href="/api/csv">백테스트 CSV 저장 (월별·매매 기록 포함)</a></div>`;}
async function poll(){try{const r=await (await fetch("/api/bt")).json();$("#btMsg").textContent=r.state==="running"?"⏳ "+r.msg:r.state==="error"?"❌ "+r.msg:r.state==="done"?"✅ 완료":"";
$("#bt").disabled=$("#bt11").disabled=$("#bt12").disabled=r.state==="running";show(r.result);if(r.state==="running")setTimeout(poll,3000);}catch(e){setTimeout(poll,5000);}}
$("#bt").onclick=async()=>{await fetch("/api/bt",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({set:"fin",delist:true})});poll();};
$("#bt12").onclick=async()=>{await fetch("/api/bt",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({set:"seed",delist:true})});poll();};
$("#bt11").onclick=async()=>{await fetch("/api/bt",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({set:"tp2",delist:true})});poll();};
poll();
if("serviceWorker" in navigator)navigator.serviceWorker.register("/sw.js").catch(()=>{});

const nf=v=>Math.round(v).toLocaleString("ko-KR");
let LVR=null,LVK=(()=>{try{return +localStorage.getItem("krxPick")||0}catch(e){return 0}})();
function pickLive(k){LVK=k;try{localStorage.setItem("krxPick",k)}catch(e){}showLive(LVR);}
function showLive(r){if(!r){return;}LVR=r;const k=r.kospi,nq=r.nasdaq,s=r.strategies[LVK]||r.strategies[0],pp=s.paper;
const sg=v=>`<span class="${cl(v)}">${v>=0?"+":""}${v.toFixed(1)}%</span>`;
let h=`<div class="card"><div style="display:flex;gap:8px">${r.strategies.map((x,i)=>`<button class="${i===LVK?"":"sub"}" style="margin:0;padding:10px;font-size:14px" onclick="pickLive(${i})">${i===0?"📈+🚀 최종 (익절 +3%)":"예전 규칙"}</button>`).join("")}</div>
<p class="note" style="margin-bottom:0">${r.today} · 코스피 50일선 ${k.up?'<span class="up">위</span>':'<span class="dn">아래 → 금액 절반</span>'} · 간밤 나스닥 ${nq?sg(nq.chg):"-"}${r.fomcNext?' · <span class="dn">내일 FOMC → 주문 쉬기</span>':""}<br>
모의매매 <b class="${cl(pp.equity-pp.capital)}">${won(pp.equity-pp.capital)}원</b> (${pp.start}~ · 끝난 ${pp.trades}번 · 성공 ${pp.wins}번)</p></div>`;
h+=`<div class="card">`;
const ic=x=>x.kind==="P"?"🚀":"📈";
h+=`<p class="note" style="margin-top:0"><b>${s.name}</b></p>`;
{const tpS=s.sold.filter(x=>x.why.startsWith("익절")),clS=s.sold.filter(x=>!x.why.startsWith("익절"));
if(tpS.length)h+=`<p><b>🎯 오늘 익절됨</b> <small class="note">(걸어둔 +3% 지정가 매도로 장중에 팔림)</small></p>`+tpS.map(x=>`<div class="note">${ic(x)} ${x.name} ${sg(x.pct)} · ${x.why.includes("갭")?"아침에 갭 상승해서 시가에":"장중에 익절가에"} 팔림</div>`).join("");
if(clS.length)h+=`<p><b>🔴 오늘 동시호가에 팔기</b></p>`+clS.map(x=>`<div class="note">${ic(x)} ${x.name} ${sg(x.pct)} · ${x.why}</div>`).join("");}
if(s.open.length)h+=`<p><b>🟢 들고 가기</b></p><table>`+s.open.map(x=>`<tr><td>${ic(x)} ${x.name}<br><small class="note">${x.held}일째${x.left<=1?" · 내일 정리":""}</small></td><td>${sg(x.pct)}</td><td><small class="note">손절${x.tp?" / 익절":""}</small><br>${nf(x.stop)}${x.tp?" / "+nf(x.tp):""}</td></tr>`).join("")+`</table>`;
if(!s.sold.length&&!s.open.length)h+=`<p class="note">들고 있는 종목 없어요</p>`;
h+=`<p><b>📝 ${r.next.slice(5).replace("-","/")} 지정가 주문</b> <small class="note">빈 자리 ${s.free}/${s.slots}</small></p>`;
if(r.fomcNext)h+=`<div class="note dn">FOMC 날이라 쉬어요</div>`;
else if(!s.orders.length)h+=`<div class="note">${s.free?"신호 없어요":"자리가 다 찼어요"}</div>`;
else{const hasTp=s.orders.some(x=>x.tpPrice);h+=`<table><tr><th>종목</th><th>지정가</th><th>손절</th>${hasTp?"<th>익절</th>":""}</tr>`+s.orders.map(x=>`<tr><td>${ic(x)} <b>${x.name}</b></td><td><b>${nf(x.limit)}</b></td><td>${nf(x.stop)}</td>${hasTp?`<td>${x.tpPrice?nf(x.tpPrice):"-"}</td>`:""}</tr>`).join("")+`</table>
<p class="note">📈 크게 밀린 종목(종가 -4%, 익절 +3%) · 🚀 급등 후 눌림(종가 -1%, 익절 +3%) · 한 종목에 굴리는 돈의 ${k.up?"1/10":"1/20 (코스피 50일선 아래라 절반)"}씩 · 지정가는 내일 하루만</p>
<details><summary class="note">자세히 (오늘 등락 · RSI · 모의 수량)</summary>${s.orders.map(x=>`<div class="note">${ic(x)} ${x.name} (${x.code}) 오늘 ${nf(x.close)} ${sg(x.chg)} · 2일 RSI ${x.r2.toFixed(1)} · 모의 ${x.qty?x.qty+"주":"1주 값이 금액보다 커서 못 삼"}</div>`).join("")}</details>`;}
if(pp.recent.length)h+=`<details><summary class="note">최근 끝난 모의매매</summary>${pp.recent.map(x=>`<div class="note">${x.sell} ${ic(x)} ${x.name} ${sg(x.pct)} (${won(x.won)}원) · ${x.why}</div>`).join("")}</details>`;
h+=`</div>`;$("#lvRes").innerHTML=h;}
async function lpoll(){try{const r=await (await fetch("/api/live")).json();$("#lvMsg").textContent=r.state==="running"?"⏳ "+r.msg:r.state==="error"?"❌ "+r.msg:"";
$("#lv").disabled=r.state==="running";showLive(r.result);if(r.state==="running")setTimeout(lpoll,3000);}catch(e){setTimeout(lpoll,5000);}}
$("#lv").onclick=async()=>{await fetch("/api/live",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({force:true})});setTimeout(lpoll,800);};
lpoll();

const CALSRC=[["krx","📈 국장 모의"],["kis","🤖 한투 자동"],["me","✍️ 내 매매"]];
const CALHOL={"2026-12-25":"성탄절","2026-12-31":"증시 휴장","2027-01-01":"신정","2027-02-08":"설날","2027-02-09":"대체공휴일","2027-03-01":"삼일절","2027-05-05":"어린이날","2027-05-13":"부처님오신날","2027-08-16":"대체공휴일","2027-09-14":"추석","2027-09-15":"추석","2027-09-16":"추석","2027-10-04":"대체공휴일","2027-10-11":"대체공휴일","2027-12-27":"대체공휴일","2027-12-31":"증시 휴장"};
const lsG=(k,d)=>{try{return JSON.parse(localStorage.getItem(k)||d)}catch(e){return JSON.parse(d)}},lsS=(k,v)=>{try{localStorage.setItem(k,JSON.stringify(v))}catch(e){}};
const calM=()=>lsG("kcal_manual","[]"),calOn=()=>Object.assign({krx:true,kis:true,me:true},lsG("kcal_src","{}"));
const calD={krx:null,kis:null,msg:{}};
const ymd=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,"0")}-${String(d.getDate()).padStart(2,"0")}`;
let calYM=(()=>{const d=new Date();return[d.getFullYear(),d.getMonth()]})(),calSel=ymd(new Date());
const kw=v=>{const a=Math.abs(v),sg=v>0?"+":v<0?"-":"";return a>=10000?sg+(a/10000).toFixed(a>=100000?0:1)+"만":sg+Math.round(a).toLocaleString("ko-KR")};
const kwon=v=>(v>0?"+":v<0?"-":"")+Math.round(Math.abs(v)).toLocaleString("ko-KR")+"원",kc=v=>v>0?"up":v<0?"dn":"";
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
function calEntries(){const on=calOn(),o=[];
if(on.krx&&calD.krx)calD.krx.forEach(t=>o.push({d:t.sell,won:t.won,src:"krx",name:(t.kind==="P"?"🚀 ":"📈 ")+t.name}));
if(on.kis&&calD.kis)calD.kis.forEach(t=>o.push({d:t.date,won:t.won,src:"kis",name:t.name}));
if(on.me)calM().forEach(t=>o.push({d:t.d,won:t.won,src:"me",name:t.memo||"직접 입력",id:t.id}));return o;}
function calChart(all){const by={};all.forEach(e=>{by[e.d]=(by[e.d]||0)+e.won});const ds=Object.keys(by).sort();let c=0;const pts=ds.map(d=>(c+=by[d],[d,c]));
if(pts.length<2){$("#calChart").innerHTML=`<b>누적 손익</b><p class="note" style="margin:6px 0 0">매매가 이틀 이상 쌓이면 그래프가 나와요</p>`;return;}
const vs=pts.map(p=>p[1]),hi=Math.max(0,...vs),lo=Math.min(0,...vs),W=340,H=170,L=52,R=10,T=12,B=22;
const X=i=>L+(W-L-R)*i/(pts.length-1),Y=v=>T+(H-T-B)*(hi-v)/((hi-lo)||1),y0=Y(0);
const line=pts.map((p,i)=>`${i?"L":"M"}${X(i).toFixed(1)},${Y(p[1]).toFixed(1)}`).join(""),area=`${line}L${X(pts.length-1).toFixed(1)},${y0}L${L},${y0}Z`;
const ticks=[hi,(hi+lo)/2,lo].filter((v,i,a)=>a.indexOf(v)===i).map(v=>`<text x="${L-6}" y="${Y(v)+4}" text-anchor="end" font-size="10" fill="#5b6670">${kw(v)}</text><line x1="${L}" x2="${W-R}" y1="${Y(v)}" y2="${Y(v)}" stroke="#f3e3e5"/>`).join("");
const xl=[0,Math.floor((pts.length-1)/2),pts.length-1].map(i=>`<text x="${X(i)}" y="${H-6}" text-anchor="${i?(i===pts.length-1?"end":"middle"):"start"}" font-size="10" fill="#5b6670">${pts[i][0].slice(5).replace("-","/")}</text>`).join("");
const last=pts[pts.length-1];
$("#calChart").innerHTML=`<b>누적 손익</b><div class="note"><b class="${kc(last[1])}" style="font-size:17px">${kwon(last[1])}</b> · 최고 <span class="up">${kwon(hi)}</span> · 최저 <span class="dn">${kwon(lo)}</span></div>
<svg viewBox="0 0 ${W} ${H}" style="width:100%;margin-top:6px"><defs><clipPath id="cAb"><rect x="0" y="0" width="${W}" height="${y0}"/></clipPath><clipPath id="cBe"><rect x="0" y="${y0}" width="${W}" height="${H}"/></clipPath></defs>${ticks}
<path d="${area}" fill="#2e7d32" opacity=".15" clip-path="url(#cAb)"/><path d="${area}" fill="#c62828" opacity=".15" clip-path="url(#cBe)"/>
<line x1="${L}" x2="${W-R}" y1="${y0}" y2="${y0}" stroke="#9aa5ae" stroke-dasharray="3 3"/>
<path d="${line}" fill="none" stroke="#2e7d32" stroke-width="2.2" clip-path="url(#cAb)"/><path d="${line}" fill="none" stroke="#c62828" stroke-width="2.2" clip-path="url(#cBe)"/>
<circle cx="${X(pts.length-1)}" cy="${Y(last[1])}" r="4" fill="${last[1]>=0?"#2e7d32":"#c62828"}"/>${xl}</svg>`;}
function renderCal(){const[y,m]=calYM,on=calOn(),all=calEntries(),mk=`${y}-${String(m+1).padStart(2,"0")}`,today=ymd(new Date());
$("#calTitle").textContent=`${y}년 ${m+1}월`;$("#calPrev").textContent=`◀ ${m?m:12}월`;$("#calNext").textContent=`${m<11?m+2:1}월 ▶`;
$("#calSrc").innerHTML=CALSRC.map(([k,n])=>`<button data-cs="${k}" class="${on[k]?"":"off"}">${n}</button>`).join("");
const sumOf=f=>all.filter(f).reduce((s,e)=>s+e.won,0),days=[...new Set(all.map(e=>e.d))],cum=sumOf(()=>true),tdv=sumOf(e=>e.d===today),mv=sumOf(e=>e.d.startsWith(mk));
$("#calKpi").innerHTML=`<div><small>오늘 판 것만</small><b class="${kc(tdv)}">${kwon(tdv)}</b></div><div><small>이번 달</small><b class="${kc(mv)}">${kwon(mv)}</b></div><div><small>누적 손익</small><b class="${kc(cum)}">${kwon(cum)}</b><i>${all.length}건</i></div><div><small>매매일수</small><b>${days.length}일</b><i>하루 평균 <span class="${kc(cum)}">${kwon(days.length?cum/days.length:0)}</span></i></div>`;
const by={};all.forEach(e=>{if(e.d.startsWith(mk))(by[e.d]=by[e.d]||[]).push(e)});const tot=d=>(by[d]||[]).reduce((s,e)=>s+e.won,0),md=Object.keys(by);
const per=CALSRC.filter(([k])=>on[k]).map(([k,n])=>{const v=sumOf(e=>e.src===k&&e.d.startsWith(mk));return `${n.split(" ")[0]} <span class="${kc(v)}">${kwon(v)}</span>`}).join(" · ");
$("#calSum").innerHTML=`수익 난 날 ${md.filter(d=>tot(d)>0).length}일 · 손실 난 날 ${md.filter(d=>tot(d)<0).length}일<br>${per}`;
const first=new Date(y,m,1).getDay(),n=new Date(y,m+1,0).getDate();
let h=["일","월","화","수","목","금","토"].map((d,i)=>`<div class="h"${i===0?' style="color:#c62828"':i===6?' style="color:#1d6fb8"':""}>${d}</div>`).join("")+"<div class='e'></div>".repeat(first);
for(let i=1;i<=n;i++){const d=`${mk}-${String(i).padStart(2,"0")}`,t=tot(d),has=by[d],wd=(first+i-1)%7,hol=CALHOL[d];
h+=`<div data-cd="${d}" class="${has?(t>0?"pos":t<0?"neg":""):""}${wd===0?" sun":wd===6?" sat":""}${hol?" hol":""}${d===calSel?" sel":""}${d===today?" today":""}"><span class="n">${i}</span>${has?`<span class="v ${t>=0?"up":"dn"}">${kw(t)}</span>`:""}${hol?`<span class="hn">${hol}</span>`:""}</div>`;}
$("#calGrid").innerHTML=h;calChart(all);
const sel=all.filter(e=>e.d===calSel),nm=Object.fromEntries(CALSRC);
$("#calDay").innerHTML=`<b>${calSel.slice(5).replace("-","/")} 매매</b>`+(sel.length?`<table style="margin-top:6px">${sel.map(e=>`<tr><td>${nm[e.src].split(" ")[0]} ${esc(e.name)}</td><td class="${kc(e.won)}">${kwon(e.won)}</td><td>${e.id?`<button class="sub" data-cdel="${e.id}" style="padding:4px 10px;width:auto;margin:0">삭제</button>`:""}</td></tr>`).join("")}</table><p class="note" style="margin:6px 0 0">합계 <b class="${kc(sel.reduce((s,e)=>s+e.won,0))}">${kwon(sel.reduce((s,e)=>s+e.won,0))}</b></p>`:`<p class="note" style="margin:6px 0 0">이날 끝난 매매가 없어요</p>`);
$("#calMsg").innerHTML=Object.values(calD.msg).filter(Boolean).join("<br>");if(!$("#calInD").value)$("#calInD").value=calSel;}
async function calFetch(){const on=calOn();for(const[k,p,n]of[["krx","/api/cal/krx","📈 국장 모의"],["kis","/api/cal/kis","🤖 한투 자동"]]){if(!on[k])continue;
calD.msg[k]=`${n}: 불러오는 중…`;renderCal();
try{const ac=new AbortController();setTimeout(()=>ac.abort(),240000);let r=await (await fetch(p,{signal:ac.signal})).json();
if(!r.ok&&k==="krx"&&/다시|잠시/.test(r.msg||"")){calD.msg[k]=`${n}: ${r.msg}`;renderCal();for(let i=0;i<8&&!r.ok;i++){await new Promise(z=>setTimeout(z,20000));r=await (await fetch(p)).json();}}
if(r.ok){calD[k]=r.trades;calD.msg[k]=`${n}: ${r.time} 기준 · 끝난 매매 ${r.trades.length}번`;}else calD.msg[k]=`${n}: ${r.msg}`;}
catch(e){calD.msg[k]=`${n}: 응답이 없어요. 잠시 뒤 수익달력 탭을 다시 눌러주세요.`;}renderCal();}}
function tab(c){$("#pCal").hidden=!c;$("#pScan").hidden=c;$("#tbC").className=c?"on":"";$("#tbS").className=c?"":"on";try{localStorage.setItem("krxTab",c?"cal":"scan")}catch(e){}if(c){renderCal();calFetch();}}
$("#tbS").onclick=()=>tab(false);$("#tbC").onclick=()=>tab(true);
$("#calPrev").onclick=()=>{calYM=calYM[1]?[calYM[0],calYM[1]-1]:[calYM[0]-1,11];renderCal()};
$("#calNext").onclick=()=>{calYM=calYM[1]<11?[calYM[0],calYM[1]+1]:[calYM[0]+1,0];renderCal()};
$("#calGrid").onclick=e=>{const c=e.target.closest("[data-cd]");if(!c)return;calSel=c.dataset.cd;$("#calInD").value=calSel;renderCal()};
$("#calSrc").onclick=e=>{const b=e.target.closest("[data-cs]");if(!b)return;const o=calOn();o[b.dataset.cs]=!o[b.dataset.cs];lsS("kcal_src",o);renderCal();if(o[b.dataset.cs]&&b.dataset.cs!=="me"&&!calD[b.dataset.cs])calFetch()};
$("#calDay").onclick=e=>{const b=e.target.closest("[data-cdel]");if(!b)return;lsS("kcal_manual",calM().filter(x=>String(x.id)!==b.dataset.cdel));renderCal()};
$("#calAdd").onclick=()=>{const d=$("#calInD").value,w=Number($("#calInW").value);if(!d||!w){alert("날짜와 손익을 적어주세요");return;}
const a=calM();a.push({id:Date.now(),d,won:w,memo:$("#calInM").value.trim()});lsS("kcal_manual",a);$("#calInW").value="";$("#calInM").value="";calSel=d;calYM=[+d.slice(0,4),+d.slice(5,7)-1];renderCal()};
try{if(localStorage.getItem("krxTab")==="cal")tab(true)}catch(e){}
</script></body></html>"""
