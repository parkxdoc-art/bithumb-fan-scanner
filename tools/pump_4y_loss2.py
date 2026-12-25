"""12/25 엉아: 🚀 급등주 새 최종(4년)에서 손해가 몰리는 신호의 특징 찾기 — 코인 특징 + '시장 전체 분위기'(알트 몇 %가 20일선 위인지 등)
매매마다 특징을 붙여 로그로 남김 (로컬에서 해마다 나눠 분석)"""
import json
import os
import sys
import time
from bisect import bisect_right
from datetime import timedelta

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
BARS = 1460 * 24 + 520
pool, names, val, note = pump.hist_pool(dict(days=1460, topN=60, minValue=3e9), lambda *a: None)
# 시장 분위기: 시각(정시) → [20일선 위 코인 수, 전체 수, 24h 등락 합, 24h +10%↑ 수, 7일 등락 합]
M = {}
cache = {}
for m in pool:
    try:
        cs = dt.fetch(m, 60, BARS)
    except Exception:
        continue
    if len(cs) < 800:
        continue
    cl = [x["c"] for x in cs]
    e = ema(cl, 480)
    cache[m] = (cs, {x["t"]: k for k, x in enumerate(cs)}, e)
    for k in range(480, len(cs)):
        a = M.setdefault(cs[k]["t"], [0, 0, 0.0, 0, 0.0])
        a[0] += cl[k] > e[k]
        a[1] += 1
        c24 = (cl[k] / cl[k - 24] - 1) * 100 if cl[k - 24] else 0
        a[2] += c24
        a[3] += c24 >= 10
        a[4] += (cl[k] / cl[k - 168] - 1) * 100 if cl[k - 168] else 0
print(f"시장 분위기 계산 끝 · {(time.time() - t0) / 60:.0f}분", flush=True)
btc = dt.fetch("KRW-BTC", 60, BARS + 900)
bi = {x["t"]: k for k, x in enumerate(btc)}
bc = [x["c"] for x in btc]
b480, b1200 = ema(bc, 480), ema(bc, 1200)
for x in P:
    m = x["market"]
    if m not in cache:
        cs = dt.fetch(m, 60, BARS)
        cl = [y["c"] for y in cs]
        cache[m] = (cs, {y["t"]: k for k, y in enumerate(cs)}, ema(cl, 480))
    cs, idx, e480 = cache[m]
    i = idx.get(x["signalTime"])
    if i is None or i < 200:
        continue
    c = cs[i]["c"]
    a = M.get(cs[i]["t"]) or [0, 1, 0, 0, 0]
    # 지난 7일 동안 '이 전략 신호가 몇 개 났었나' 대신: 시장에서 24h +10% 코인 수의 7일 평균
    k = bi.get(x["signalTime"])
    hot7 = [M.get(cs[q]["t"], [0, 1, 0, 0, 0]) for q in range(max(0, i - 168), i + 1, 6)]
    f = {"20일선위%(시장)": a[0] / max(a[1], 1) * 100, "알트24h평균%": a[2] / max(a[1], 1), "24h+10%코인수": a[3], "알트7일평균%": a[4] / max(a[1], 1),
         "급등코인수7일평균": sum(h[3] for h in hot7) / max(len(hot7), 1),
         "코인20일선%": (c / e480[i] - 1) * 100, "3h%": (c / cs[i - 3]["c"] - 1) * 100, "24h%": (c / cs[i - 24]["c"] - 1) * 100,
         "7일%": (c / cs[i - 168]["c"] - 1) * 100 if i >= 168 else 0, "거래대금배수": x.get("volRatio"), "RSI": x.get("rsi"),
         "비트24h%": (bc[k] / bc[k - 24] - 1) * 100 if k and k >= 24 else 0, "비트20일선%": (bc[k] / b480[k] - 1) * 100 if k else 0,
         "비트50일선%": (bc[k] / b1200[k] - 1) * 100 if k else 0, "비트7일%": (bc[k] / bc[k - 168] - 1) * 100 if k and k >= 168 else 0,
         "시": (cs[i]["ts"].hour + 1) % 24, "요일": cs[i]["ts"].weekday()}
    print("TRADE " + json.dumps(dict(t=x["entryTime"], m=m, p=round(x["pct"], 2), w=round(x["won"]), why=x["why"],
                                     f={q: round(v, 3) if isinstance(v, float) else v for q, v in f.items()}), ensure_ascii=False))
print(f"===== 결과 =====\n끝 ({(time.time() - t0) / 60:.0f}분)")
