"""1/1 엉아: 분석에서 나온 '오르는 자리'를 실제 매매로 (빗썸 전체 · 1시간봉 · 최대 8년 · 앞4년/뒤4년)
BT_BODY {"part": k, "parts": N}  · 결과 JSON을 모아서 봄
A 패닉 반등: 크게 빠져서 RSI 낮고 20봉선 한참 아래 (+ 비트도 같이 빠졌을 때)
B 고점 근처 이어가기: 7일 고점 3% 안 · 과열 아님 · 거래대금 적당히 늘어남
비용 편도 0.09% (수수료 0.04 + 밀림 0.05) · 신호봉 마감 다음 봉 시가에 삼 · 코인마다 한 번에 하나"""
import json
import os
import sys
from bisect import bisect_right

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import scanner  # noqa: E402

b = json.loads(os.environ.get("BT_BODY") or "{}")
PART, PARTS = int(b.get("part", 0)), int(b.get("parts", 1))
pre = f"{scanner.EXCHANGE}_"
mkts = [f[len(pre):-8] for f in sorted(os.listdir(dt._CDIR)) if f.startswith(pre) and f.endswith("_60.json")]
mine = [m for i, m in enumerate(mkts) if i % PARTS == PART]
COST = 0.0009


def load(m):
    got, _ = dt._cload(m, 60)
    rows = [dt._conv(x) for _, x in sorted(got.items())]
    return dt.continuous(rows, 60) if rows else []


def ema(xs, n):
    k, e, o = 2 / (n + 1), None, []
    for x in xs:
        e = x if e is None else e + k * (x - e)
        o.append(e)
    return o


def rsi(cl, n=14):
    o, ag, al = [None] * len(cl), 0.0, 0.0
    for i in range(1, len(cl)):
        d = cl[i] - cl[i - 1]
        g, l = max(d, 0), max(-d, 0)
        if i <= n:
            ag += g / n
            al += l / n
        else:
            ag = (ag * (n - 1) + g) / n
            al = (al * (n - 1) + l) / n
        if i >= n:
            o[i] = 100 - 100 / (1 + ag / al) if al else 100
    return o


btc = load("KRW-BTC")
bts = [x["t"][:13] for x in btc]
bcl = [x["c"] for x in btc]

# 전략: 이름 → (신호 조건 함수, 나가는 법)
EXITS = {"24h": ("hold", 24), "tp5sl5": ("tpsl", 0.05, 0.05, 24), "tp8sl4": ("tpsl", 0.08, 0.04, 48), "tp3sl3": ("tpsl", 0.03, 0.03, 12)}
RULES = {
    "A1 패닉: RSI<25 · 20봉선 -5%↓": lambda f: f["rsi"] < 25 and f["d20"] <= -5,
    "A2 패닉 + 비트 24h -3%↓": lambda f: f["rsi"] < 25 and f["d20"] <= -5 and f["b24"] is not None and f["b24"] <= -3,
    "A3 패닉 + 비트 24h -5%↓": lambda f: f["rsi"] < 30 and f["d20"] <= -3 and f["b24"] is not None and f["b24"] <= -5,
    "A4 24h -10%↓ · 7일 -20%↓": lambda f: f["r24"] <= -10 and f["r168"] <= -20,
    "B1 7일 고점 3% 안 · 과열 아님": lambda f: -3 <= f["fromHi"] < 0 and 0.5 <= f["d20"] < 5 and 50 <= f["rsi"] < 70 and 1.2 <= f["valr"] < 3 and f["r24"] < 10,
    "B2 B1 + 변동성 1.1~2배": lambda f: -3 <= f["fromHi"] < 0 and 0.5 <= f["d20"] < 5 and 50 <= f["rsi"] < 70 and 1.2 <= f["valr"] < 3 and f["r24"] < 10 and 1.1 <= f["volx"] < 2,
    "B3 B1 + 비트 200봉선 위": lambda f: -3 <= f["fromHi"] < 0 and 0.5 <= f["d20"] < 5 and 50 <= f["rsi"] < 70 and 1.2 <= f["valr"] < 3 and f["r24"] < 10 and f["bup"],
}
R = {}   # (rule, exit, era) -> [n, sum, wins, year dict]
be200 = ema(bcl, 200)
for m in mine:
    try:
        cs = load(m)
    except Exception:
        continue
    n = len(cs)
    if n < 600 or m == "KRW-BTC":
        continue
    cl = [x["c"] for x in cs]
    hi = [x["h"] for x in cs]
    lo = [x["l"] for x in cs]
    vo = [x["v"] for x in cs]
    e20 = ema(cl, 20)
    rs = rsi(cl)
    rng = [(hi[i] - lo[i]) / cl[i] if cl[i] else 0 for i in range(n)]
    pv, pr = [0.0], [0.0]
    for i in range(n):
        pv.append(pv[-1] + cl[i] * vo[i])
        pr.append(pr[-1] + rng[i])
    busy = {}
    for i in range(500, n - 50):
        if cs[i].get("gap"):
            continue
        v24 = pv[i + 1] - pv[i - 23]
        if v24 < 1e9 or not cl[i]:
            continue
        k = bisect_right(bts, cs[i]["t"][:13]) - 1
        r168 = (pr[i + 1] - pr[i - 167]) / 168
        f = dict(rsi=rs[i] or 50, d20=(cl[i] / e20[i] - 1) * 100, r24=(cl[i] / cl[i - 24] - 1) * 100, r168=(cl[i] / cl[i - 168] - 1) * 100,
                 fromHi=(cl[i] / max(hi[i - 167:i + 1]) - 1) * 100, valr=v24 / ((pv[i + 1] - pv[i - 167]) / 7) if pv[i + 1] - pv[i - 167] else 1,
                 volx=((pr[i + 1] - pr[i - 23]) / 24) / r168 if r168 else 1,
                 b24=(bcl[k] / bcl[k - 24] - 1) * 100 if k >= 24 else None, bup=k >= 200 and bcl[k] > be200[k])
        era = "앞" if cs[i]["t"][:4] <= "2022" else "뒤"
        for rn, rule in RULES.items():
            if busy.get(rn, 0) > i or not rule(f):
                continue
            e = cs[i + 1]["o"]
            for en, ex in EXITS.items():
                if ex[0] == "hold":
                    j = i + ex[1]
                    g = cl[j] / e - 1
                else:
                    _, tp, sl, mh = ex
                    g, j = None, i + mh
                    for jj in range(i + 1, i + mh + 1):
                        if lo[jj] <= e * (1 - sl):
                            g, j = -sl, jj
                            break
                        if hi[jj] >= e * (1 + tp):
                            g, j = tp, jj
                            break
                    if g is None:
                        g = cl[i + mh] / e - 1
                net = g - 2 * COST
                s = R.setdefault(f"{rn}|{en}|{era}", [0, 0.0, 0, {}])
                s[0] += 1
                s[1] += net
                s[2] += net > 0
                y = cs[i]["t"][:4]
                s[3][y] = s[3].get(y, 0) + net
            busy[rn] = i + 24
print("TRADEJSON " + json.dumps({"part": PART, "r": R}, ensure_ascii=False))
print("===== 결과 =====\n조각", PART, "코인", len(mine))
