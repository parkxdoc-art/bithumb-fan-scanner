"""확인용: 오늘 시세"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import krx
print("===== 결과 =====")
for code in ("002710", "161890", "090430"):
    cs = krx.fetch_days(code, 4)
    for c in cs[-3:]:
        print(code, f"{c['t']:%m-%d}", "시", c["o"], "고", c["h"], "저", c["l"], "종", c["c"], "거래량", c.get("v"))
