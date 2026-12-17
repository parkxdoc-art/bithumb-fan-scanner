"""상장폐지 종목도 네이버 일봉을 받을 수 있는지 확인 (생존자 편향 점검용)"""
import re, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests
import krx

H = {"User-Agent": "Mozilla/5.0"}
url = "https://kind.krx.co.kr/investwarn/delcompany.do"
rows = []
try:
    r = requests.post(url, data={"method": "searchDelCompanySub", "currentPageSize": "3000", "pageIndex": "1",
                                 "fromDate": "2019-01-01", "toDate": "2026-12-17", "searchType": "", "marketType": ""},
                      headers=H, timeout=30)
    print("KIND", r.status_code, len(r.text))
    i = r.text.find("<tbody")
    print("HTML샘플", re.sub(r"\s+", " ", r.text[i:i + 1500]))
    # 행: 회사명, 종목코드, 폐지일, 사유
    for m in re.finditer(r"<tr>(.*?)</tr>", r.text, re.S):
        tds = [re.sub(r"<.*?>", "", x).strip() for x in re.findall(r"<td[^>]*>(.*?)</td>", m.group(1), re.S)]
        codes = [t for t in tds if re.fullmatch(r"\d{6}", t)]
        dates = [t for t in tds if re.fullmatch(r"\d{4}-\d{2}-\d{2}", t)]
        if codes and dates:
            rows.append((tds[1] if len(tds) > 1 else "?", codes[0], dates[0], tds[-1][:30]))
except Exception as e:
    print("KIND 실패", e)
print("상장폐지 목록", len(rows))
for x in rows[:5]:
    print(" ", x)
ok = 0
test = rows[::max(1, len(rows) // 25)][:25]
for name, code, d, why in test:
    try:
        cs = krx.fetch_days(code, 2500)
    except Exception as e:
        cs = []
    last = cs[-1]["t"] if cs else "-"
    print(f"{code} {name} 폐지 {d} → 일봉 {len(cs)}개 · 마지막 {last}")
    ok += 1 if cs else 0
print(f"결과: 시험 {len(test)}개 중 {ok}개 일봉 받음")
