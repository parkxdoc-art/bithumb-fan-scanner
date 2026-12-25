"""12/25: 🚀 급등주 4년 매매 하나하나에 특징 붙여서 기록 (손해 본 해에 뭐가 달랐나 → 로컬에서 분석)"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import daytrade as dt  # noqa: E402
import pump  # noqa: E402
from scanner import ema  # noqa: E402

pump.BT_VARIANTS = [pump.BT_VARIANTS[0]]
fn, mk, _ = app.KINDS["pumpbt"]
t0 = time.time()
res = fn(mk({"days": 1460}), progress=lambda d, t, m: None)
P = res["trades"]
print(f"매매 {len(P)}번 · {(time.time() - t0) / 60:.0f}분", flush=True)
btc = dt.fetch("KRW-BTC", 60, 1460 * 24 + 1400)
bi = {x["t"]: k for k, x in enumerate(btc)}
bc = [x["c"] for x in btc]
b480, b1200 = ema(bc, 480), ema(bc, 1200)
cache = {}
for x in P:
    m = x["market"]
    if m not in cache:
        cs = dt.fetch(m, 60, 1460 * 24 + 520)
        cl = [y["c"] for y in cs]
        cache[m] = (cs, {y["t"]: k for k, y in enumerate(cs)}, ema(cl, 480), ema(cl, 20), ema(cl, 50))
    cs, idx, e480, e20, e50 = cache[m]
    i = idx.get(x["signalTime"])
    if i is None or i < 200:
        continue
    c = cs[i]["c"]
    v24 = sum(cs[q]["c"] * cs[q]["v"] for q in range(i - 23, i + 1))
    v7 = sum(cs[q]["c"] * cs[q]["v"] for q in range(max(0, i - 167), i + 1)) / 7
    tr = [max(cs[q]["h"] - cs[q]["l"], abs(cs[q]["h"] - cs[q - 1]["c"]), abs(cs[q]["l"] - cs[q - 1]["c"])) / cs[q]["c"] * 100 for q in range(i - 23, i + 1)]
    k = bi.get(x["signalTime"])
    f = {"거래대금배수": x.get("volRatio"), "RSI": x.get("rsi"), "24h%": (c / cs[i - 24]["c"] - 1) * 100, "7일%": (c / cs[i - 168]["c"] - 1) * 100 if i >= 168 else None,
         "3h%": (c / cs[i - 3]["c"] - 1) * 100, "24h거래대금억": v24 / 1e8, "7일평균거래대금억": v7 / 1e8, "20일선%": (c / e480[i] - 1) * 100,
         "EMA20-50%": (e20[i] / e50[i] - 1) * 100, "변동성%": sum(tr) / 24, "상장후일수": i / 24, "시": (cs[i]["ts"].hour + 1) % 24, "요일": cs[i]["ts"].weekday(),
         "가격": c, "비트24h%": (bc[k] / bc[k - 24] - 1) * 100 if k and k >= 24 else None, "비트20일선%": (bc[k] / b480[k] - 1) * 100 if k else None,
         "비트50일선%": (bc[k] / b1200[k] - 1) * 100 if k else None, "20봉고점%": (c / max(y["h"] for y in cs[i - 20:i + 1]) - 1) * 100}
    print("TRADE " + json.dumps(dict(t=x["entryTime"], m=m, p=round(x["pct"], 2), w=round(x["won"]), why=x["why"], pk=round(x.get("peakPct") or 0, 1),
                                     f={a: (round(b, 3) if isinstance(b, float) else b) for a, b in f.items()}), ensure_ascii=False))
print(f"===== 결과 =====\n끝 ({(time.time() - t0) / 60:.0f}분)")
