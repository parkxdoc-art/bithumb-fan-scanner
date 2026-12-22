"""📊 국장 스윙 모의: 들고 있는 종목·산 날·오늘 산 것 (확인용)"""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import krx
r = krx.live()
s = r["strategies"][0]
print("===== 결과 =====")
print("today", r["today"], "next", r["next"])
for x in s["open"]:
    print("OPEN", json.dumps({k: x.get(k) for k in ("name", "code", "kind", "buy", "entry", "entryTime", "fill", "pct", "left", "limit")}, ensure_ascii=False, default=str))
for x in s["sold"]:
    print("SOLD", json.dumps({k: x.get(k) for k in ("name", "kind", "buy", "entry", "why", "pct")}, ensure_ascii=False, default=str))
print("KEYS", list(s["open"][0].keys()) if s["open"] else None)
