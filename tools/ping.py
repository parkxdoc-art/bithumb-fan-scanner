"""확인용: Render 스캐너 3개 응답 (502 원인 찾기)"""
import time
import requests
print("===== 결과 =====")
for i in range(3):
    for s in ("bithumb-fan-scanner", "upbit-fan-scanner", "krx-swing-scanner"):
        for path in ("/", "/api/status", "/health"):
            t = time.time()
            try:
                r = requests.get(f"https://{s}.onrender.com{path}", timeout=60)
                print(i, s, path, r.status_code, f"{time.time() - t:.1f}s", r.headers.get("x-render-routing", ""), r.text[:80].replace("\n", " "))
            except Exception as e:
                print(i, s, path, "ERR", type(e).__name__, f"{time.time() - t:.1f}s")
    time.sleep(20)
