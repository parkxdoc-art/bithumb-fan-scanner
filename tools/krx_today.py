"""확인용: 국장 오늘 신호·주문"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import krx
r = krx.live()
print("===== 결과 =====")
print("today", r.get("today"), "next", r.get("next"), "keys", list(r.keys())[:20])
for s in r["strategies"][:1]:
    print("name", s.get("name"), "open", len(s.get("open", [])), "orders", len(s.get("orders", [])), "sold", len(s.get("sold", [])))
    for x in s.get("orders", []):
        print("ORDER", x.get("name"), x.get("kind"), x.get("limit"), x.get("close"))
    for x in s.get("open", []):
        print("OPEN", x.get("name"), x.get("kind"), x.get("buy"), x.get("pct"))
print("signals", {k: len(v) for k, v in (r.get("signals") or {}).items()} if isinstance(r.get("signals"), dict) else len(r.get("signals") or []))
print("errs", r.get("errors") or r.get("errs"))
