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
    for m in re.finditer(r"<tr[^>]*>(.*?)</tr>", r.text, re.S):
        row = m.group(1)
        mk = re.search(r"alt='(코스피|유가증권|코스닥|코넥스)[^']*'", row)
        cid = re.search(r"companysummary_open\('(\d{5})'\)", row)
        nm = re.search(r"title='([^']+)'", row)
        dt = re.search(r"(\d{4}-\d{2}-\d{2})", row)
        tds = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        why = re.sub(r"<.*?>", "", tds[3]).strip() if len(tds) > 3 else ""
        if cid and dt and mk and mk.group(1) != "코넥스" and "이전상장" not in why:
            rows.append((nm.group(1) if nm else "?", cid.group(1) + "0", dt.group(1), why[:30], mk.group(1)))
except Exception as e:
    print("KIND 실패", e)
print("상장폐지 목록", len(rows))
for x in rows[:5]:
    print(" ", x)
ok = 0
test = rows[::max(1, len(rows) // 25)][:25]
for name, code, d, why, mk in test:
    try:
        cs = krx.fetch_days(code, 2500)
    except Exception as e:
        cs = []
    last = cs[-1]["t"] if cs else "-"
    print(f"{code} {name}({mk}) 폐지 {d} [{why}] → 일봉 {len(cs)}개 · 마지막 {last}")
    ok += 1 if cs else 0
print(f"결과: 시험 {len(test)}개 중 {ok}개 일봉 받음")
