"""12/24 엉아: 📐 추세선 돌파에 지표 더하면 성공률이 오르는지 — 실제 알림 코드로 신호를 뽑고, 진입 때 지표를 붙여서 조건별로 나눠 봄
기본: 터치 5↑·거래량 2배·비트 50EMA 위·되돌림 진입·손절 -3%·익절 +6%·10일 정리
두 묶음: A = 지금 규칙(그날 60위 안 + 30억↑) / B = 순위 상관없이 10억↑ (표본 더 많게)"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import pump  # noqa: E402
import tl_alert as ta  # noqa: E402

DAYS = 730
BARS = DAYS * 6 + 300
COST = 0.25
t0 = time.time()
pool, names, _, note = pump.hist_pool(dict(days=DAYS, topN=9999, minValue=1e9), lambda *a: None, cap=9999)
btcup = ta.btc_up_map(dt.fetch("KRW-BTC", 240, BARS))


def rsi(c, n=14):
    out = [None] * len(c)
    g = l = 0.0
    for i in range(1, len(c)):
        d = c[i] - c[i - 1]
        up, dn = max(d, 0), max(-d, 0)
        if i <= n:
            g += up / n
            l += dn / n
            if i == n:
                out[i] = 100 - 100 / (1 + g / l) if l else 100
        else:
            g = (g * (n - 1) + up) / n
            l = (l * (n - 1) + dn) / n
            out[i] = 100 - 100 / (1 + g / l) if l else 100
    return out


def sim(cs, kj, stop, tp):
    e = cs[kj + 1]["o"]
    for jj in range(kj + 1, min(len(cs), kj + 61)):
        x = cs[jj]
        if x["l"] <= stop:
            return (min(x["o"], stop) if jj > kj + 1 else stop) / e * 100 - 100 - COST
        if x["h"] >= tp:
            return (max(x["o"], tp) if jj > kj + 1 else tp) / e * 100 - 100 - COST
    return cs[min(len(cs) - 1, kj + 60)]["c"] / e * 100 - 100 - COST


T = {"A": [], "B": []}
for n, m in enumerate(pool):
    try:
        cs = dt.fetch(m, 240, BARS)
    except Exception:
        continue
    if len(cs) < 400:
        continue
    c = [x["c"] for x in cs]
    h = [x["h"] for x in cs]
    lo = [x["l"] for x in cs]
    o = [x["o"] for x in cs]
    v = [x["v"] for x in cs]
    R = rsi(c)
    e12, e26, e120 = ta.ema(c, 12), ta.ema(c, 26), ta.ema(c, 120)
    mac = [a - b for a, b in zip(e12, e26)]
    sig = ta.ema(mac, 9)
    tr = [max(h[k] - lo[k], abs(h[k] - c[k - 1]), abs(lo[k] - c[k - 1])) if k else h[k] - lo[k] for k in range(len(cs))]
    atr = ta.ema(tr, 14)
    idx = {x["t"]: k for k, x in enumerate(cs)}
    for g, mv, rk in (("A", 3e9, 60), ("B", 1e9, None)):
        ta.MINVAL = mv
        tl, done = {"last": {m: cs[ta.W]["t"]}}, []
        ta.process(tl, m, m, cs, btcup, [], gate=(lambda t, mm: pump.day_rank_ok(t, mm, 60)) if rk else None, done=done)
        wl = {}
        for x in done:
            ki, kj = idx[x["t"]], idx[x["tj"]]
            if kj + 1 >= len(cs):
                continue
            e = o[kj + 1]
            # 추세선 시작점 A(돌파 전 180봉 최고가)와 그 뒤 바닥
            ka = max(range(ki - ta.W, ki - ta.L), key=lambda k: h[k])
            low = min(lo[ka:ki + 1])
            rng = h[ka] - low
            f382, f5, f618 = low + rng * 0.382, low + rng * 0.5, low + rng * 0.618
            body = abs(c[kj] - o[kj])
            wick = min(o[kj], c[kj]) - lo[kj]
            bb = []
            for k in range(ki - 120, ki):
                w = c[k - 19:k + 1]
                mu = sum(w) / 20
                sd = (sum((y - mu) ** 2 for y in w) / 20) ** 0.5
                bb.append(sd / mu)
            T[g].append(dict(t=x["t"], m=m, pct=x["pct"],
                             rv=v[kj] / max(v[ki], 1e-9), rv20=v[kj] / (sum(v[kj - 20:kj]) / 20 or 1),
                             room=(f382 / e - 1) * 100, depth=(low / h[ka] - 1) * 100,
                             rsi=R[ki] or 50, day=c[ki] > e120[ki], dayUp=e120[ki] > e120[ki - 6],
                             ham=wick >= max(body * 1.5, (h[kj] - lo[kj]) * 0.4),
                             macd0=mac[ki] > 0, hist=mac[ki] > sig[ki],
                             sq=bb[-1] <= sorted(bb)[len(bb) * 3 // 10],
                             fib382=sim(cs, kj, e * 0.97, f382) if f382 > e * 1.02 else None,
                             fib5=sim(cs, kj, e * 0.97, f5) if f5 > e * 1.02 else None,
                             atr15=sim(cs, kj, e - 1.5 * atr[kj], e + 3 * atr[kj]),
                             atr2=sim(cs, kj, e - 2 * atr[kj], e + 4 * atr[kj])))
    if n % 50 == 0:
        print(f"{n}/{len(pool)} {int(time.time() - t0)}초", flush=True)


def stat(nm, ts, key="pct"):
    ts = sorted([x for x in ts if x.get(key) is not None], key=lambda x: x["t"])
    ws = [x[key] * 1e4 for x in ts]
    if len(ws) < 5:
        return f"{nm}: {len(ws)}번 (적음)"
    pos = sum(w for w in ws if w > 0)
    neg = -sum(w for w in ws if w <= 0)
    hf = len(ws) // 2
    return (f"{nm}: {len(ws)}번 · 승률 {sum(w > 0 for w in ws) / len(ws) * 100:.0f}% · 총 {sum(ws) / 1e4:+.0f}만 · 번돈/잃은돈 {pos / max(neg, 1):.2f} · "
            f"앞/뒤 {sum(ws[:hf]) / 1e4:+.0f}/{sum(ws[hf:]) / 1e4:+.0f}만 · 큰5빼면 {sum(sorted(ws)[:-5]) / 1e4:+.0f}만")


F = [("기본", lambda x: True),
     ("1 눌림 거래량 ≤ 돌파봉 50%", lambda x: x["rv"] <= 0.5), ("1 눌림 거래량 ≤ 돌파봉 30%", lambda x: x["rv"] <= 0.3),
     ("1 눌림 거래량 > 돌파봉 50%", lambda x: x["rv"] > 0.5), ("1 눌림 거래량 ≤ 20봉 평균", lambda x: x["rv20"] <= 1),
     ("2 피보 0.382까지 +6%↑ 여유", lambda x: x["room"] >= 6), ("2 피보 0.382까지 +10%↑ 여유", lambda x: x["room"] >= 10),
     ("2 피보 0.382까지 여유 6% 미만", lambda x: x["room"] < 6),
     ("3 하락 깊이 -20% 덜", lambda x: x["depth"] > -20), ("3 하락 깊이 -20~-35%", lambda x: -35 < x["depth"] <= -20),
     ("3 하락 깊이 -35~-50%", lambda x: -50 < x["depth"] <= -35), ("3 하락 깊이 -50% 넘게", lambda x: x["depth"] <= -50),
     ("4 돌파 RSI 50 미만", lambda x: x["rsi"] < 50), ("4 돌파 RSI 50~60", lambda x: 50 <= x["rsi"] < 60),
     ("4 돌파 RSI 60~70", lambda x: 60 <= x["rsi"] < 70), ("4 돌파 RSI 70↑", lambda x: x["rsi"] >= 70),
     ("5 일봉 20일선(4h 120EMA) 위", lambda x: x["day"]), ("5 일봉 20일선 아래", lambda x: not x["day"]),
     ("5 20일선 올라가는 중", lambda x: x["dayUp"]), ("5 20일선 내려가는 중", lambda x: not x["dayUp"]),
     ("6 눌림 봉 망치형", lambda x: x["ham"]), ("6 망치형 아님", lambda x: not x["ham"]),
     ("7 MACD 0선 위", lambda x: x["macd0"]), ("7 MACD 0선 아래", lambda x: not x["macd0"]),
     ("7 MACD 시그널 위", lambda x: x["hist"]), ("7 볼린저 좁았다 돌파", lambda x: x["sq"])]
out = [f"[{'업비트' if dt.scanner.EXCHANGE == 'upbit' else '빗썸'}] 📐 추세선 + 지표 (2년 · 100만 · 비용 0.25%)"]
for g, gn in (("A", "A 지금 규칙(60위+30억)"), ("B", "B 10억↑")):
    out.append(f"── {gn} ──")
    for nm, f in F:
        out.append(stat(nm, [x for x in T[g] if f(x)]))
    out.append(stat("익절을 피보 0.382로", T[g], "fib382"))
    out.append(stat("익절을 피보 0.5로", T[g], "fib5"))
    out.append(stat("손절 ATR×1.5 · 익절 ATR×3", T[g], "atr15"))
    out.append(stat("손절 ATR×2 · 익절 ATR×4", T[g], "atr2"))
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
