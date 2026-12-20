"""GitHub Actions에서 백테스트 돌리기 (Render보다 빠르고, 받은 봉을 캐시에 저장해서 다음엔 더 빠름)
결과 CSV는 bt_out/ 에 저장 → 아티팩트로 올리고, 로그에도 요약을 찍고, 텔레그램으로 파일을 보냄."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests  # noqa: E402
import app  # noqa: E402

kind = os.environ.get("BT_KIND", "pumpbt")
body = json.loads(os.environ.get("BT_BODY") or "{}")
fn, mk, _ = app.KINDS[kind]
t0 = time.time()
last = [0]


def prog(done, total, msg):
    if time.time() - last[0] > 30:
        last[0] = time.time()
        print(f"[{int(time.time() - t0)}초] {done}/{total} {msg}", flush=True)


app.JOBS[kind]["result"] = fn(mk(body), progress=prog)
with app.app.test_client() as c:
    r = c.get(f"/api/csv/{kind}")
    data = r.get_data()
name = (r.headers.get("Content-Disposition") or "filename=result.csv").split("filename=")[-1]
ex = os.environ.get("EXCHANGE", "bithumb")
name = f"{ex}_{name}"
os.makedirs("bt_out", exist_ok=True)
path = os.path.join("bt_out", name)
open(path, "wb").write(data)
txt = data.decode("utf-8-sig")
mins = (time.time() - t0) / 60
print(f"===== 걸린 시간 {mins:.1f}분 =====")
print("===== CSV 시작 =====")
print(txt)
print("===== CSV 끝 =====")
tok, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
if tok and chat:
    head = "\n".join(txt.splitlines()[2:12])
    cap = f"[{'업비트' if ex == 'upbit' else '빗썸' if ex == 'bithumb' else ex}] 📊 백테스트 끝 ({mins:.0f}분) · {name}"
    try:
        requests.post(f"https://api.telegram.org/bot{tok}/sendDocument", data=dict(chat_id=chat, caption=cap),
                      files={"document": (name, data)}, timeout=30)
    except Exception as e:
        print("텔레그램 실패", e)
