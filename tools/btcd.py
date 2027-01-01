"""1/1: 비트 일봉 종가만 출력 (새 전략 시험용)"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["BT_BODY"] = '{"part":0,"parts":100000}'
import importlib.util
spec = importlib.util.spec_from_file_location("s8h", os.path.join(os.path.dirname(__file__), "strat8.py"))
src = open(spec.origin).read().split("COST = 0.0009")[0]
g = {"__file__": spec.origin}
exec(compile(src, spec.origin, "exec"), g)
D = g["daily"]("KRW-BTC")
print("BTCN", len(D), flush=True)
for i in range(0, len(D), 200):
    print("BTCD " + json.dumps({str(x["d"]): x["c"] for x in D[i:i + 200]}), flush=True)
