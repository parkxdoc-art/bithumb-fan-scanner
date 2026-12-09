"""빗각 눌림 스캐너 웹 앱 (폰에서 쓰는 화면)

PC:     python3 app.py  →  브라우저에서 http://localhost:5000
Render: Start Command = gunicorn -w 1 --threads 4 -b 0.0.0.0:$PORT app:app
"""
import csv
import io
import os
import threading

from flask import Flask, Response, jsonify, request, send_from_directory

import scanner

HERE = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=None)
STATE = {"running": False, "done": 0, "total": 0, "msg": "대기", "error": None, "result": None}
LOCK = threading.Lock()


def _run(p):
    def prog(done, total, msg):
        STATE.update(done=done, total=total, msg=msg)
    try:
        STATE["result"] = scanner.scan(p, prog)
        STATE.update(msg="완료", error=None)
    except Exception as e:
        STATE.update(msg="오류", error=str(e))
    finally:
        STATE["running"] = False


@app.get("/")
def index():
    return send_from_directory(HERE, "index.html")


@app.post("/api/scan")
def start():
    with LOCK:
        if STATE["running"]:
            return jsonify(ok=False, msg="이미 검색 중이에요"), 409
        STATE.update(running=True, done=0, total=0, msg="시작", error=None)
    p = scanner.params(request.get_json(silent=True) or {})
    threading.Thread(target=_run, args=(p,), daemon=True).start()
    return jsonify(ok=True)


@app.get("/api/status")
def status():
    return jsonify(STATE)


@app.get("/api/defaults")
def defaults():
    return jsonify(scanner.DEFAULTS)


@app.get("/api/csv")
def csv_out():
    res = STATE["result"] or {}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["검색시각", "신호", "신호봉", "코인", "심볼", "종가", "빗각", "빗각거리%", "하락추세선",
                "거래량배수", "빗각이탈횟수", "24h거래대금"])
    for r in res.get("rows", []):
        w.writerow([res.get("time"), r["status"] or "관망", r["signalTime"] or "", r["name"], r["symbol"],
                    r["close"], r["fan"] or "", round(r["dist"], 2) if r["dist"] is not None else "",
                    r["res"] or "", round(r["volRatio"], 2) if r["volRatio"] else "", r["breaks"],
                    round(r["value24h"])])
    return Response("﻿" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=fan_scan.csv"})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
