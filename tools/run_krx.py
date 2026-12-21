"""GitHub Actions에서 국장 스윙 백테스트 돌리기 → bt_out/ CSV · 로그 · 텔레그램"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests  # noqa: E402
import krx  # noqa: E402

body = json.loads(os.environ.get("BT_BODY") or "{}")
t0 = time.time()
last = [0]


def prog(m):
    if time.time() - last[0] > 20:
        last[0] = time.time()
        print(f"[{int(time.time() - t0)}초] {m}", flush=True)


krx.JOB["result"] = krx.backtest(body, prog)
with krx.app.test_client() as c:
    data = c.get("/api/csv").get_data()
name = "krx_" + (body.get("set") or "final") + ("_hist" if body.get("hist") else "") + ".csv"
os.makedirs("bt_out", exist_ok=True)
open(os.path.join("bt_out", name), "wb").write(data)
txt = data.decode("utf-8-sig")
mins = (time.time() - t0) / 60
print(f"===== 걸린 시간 {mins:.1f}분 =====")
print("===== CSV 시작 =====")
print(txt)
print("===== CSV 끝 =====")
tok, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
if tok and chat:
    try:
        requests.post(f"https://api.telegram.org/bot{tok}/sendDocument",
                      data=dict(chat_id=chat, caption=f"[국장] 📊 백테스트 끝 ({mins:.0f}분) · {name}"),
                      files={"document": (name, data)}, timeout=30)
    except Exception as e:
        print("텔레그램 실패", e)
