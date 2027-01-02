"""1/2 엉아: 급등주 · 추세선 8년 매매에 더 많은 지표 붙이기 (산 시각 직전 마감 봉 기준 · 분석만)"""
import base64, json, os, sys, zlib
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
from scanner import ema, sma  # noqa: E402
IN = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "str8_in.json")))
C = {}


def prep(m):
    got, _ = dt._cload(m, 60)
    cs = [dt._conv(x) for _, x in sorted(got.items())]
    c = [x["c"] for x in cs]
    D, cur = [], None
    for x in cs:
        d = (x["ts"] - timedelta(hours=9)).date()
        if cur is None or cur["d"] != d:
            if cur:
                D.append(cur)
            cur = dict(d=d, o=x["o"], h=x["h"], l=x["l"], c=x["c"], v=x["v"] * x["c"])
        else:
            cur["h"] = max(cur["h"], x["h"]); cur["l"] = min(cur["l"], x["l"]); cur["c"] = x["c"]; cur["v"] += x["v"] * x["c"]
    if cur:
        D.append(cur)
    dc = [x["c"] for x in D]
    return dict(cs=cs, ix={x["t"][:13]: k for k, x in enumerate(cs)}, c=c, e20=ema(c, 20), s50=sma(c, 50), s100=sma(c, 100), s120=sma(c, 120), s200=sma(c, 200), s240=sma(c, 240),
                D=D, dpos={x["d"]: k for k, x in enumerate(D)}, de20=ema(dc, 20), de50=ema(dc, 50), ds120=sma(dc, 120))


B = prep("KRW-BTC")
OUT = {}
for kind, L in IN.items():
    res = []
    for m, a in L:
        m = m if m.startswith("KRW-") else "KRW-" + m
        if m not in C:
            try:
                C[m] = prep(m)
            except Exception:
                C[m] = None
        P = C[m]
        t = datetime.fromisoformat(a[:19] if "T" in a else a + "T09:00:00") - timedelta(hours=1)
        i = P["ix"].get(t.strftime("%Y-%m-%dT%H")) if P else None
        if i is None or i < 250:
            res.append(None); continue
        cs, c = P["cs"], P["c"]; b = cs[i]
        rg = b["h"] - b["l"] or 1e-12
        v24 = sum(x["v"] * x["c"] for x in cs[i - 23:i + 1]); v7 = sum(x["v"] * x["c"] for x in cs[i - 167:i + 1]) / 7 or 1e-12
        dk = P["dpos"].get((b["ts"] - timedelta(hours=9)).date(), 0) - 1
        D = P["D"]
        f = dict(vol1h=round(b["v"] / (sum(x["v"] for x in cs[i - 24:i]) / 24 or 1e-12), 2), val24x7=round(v24 / v7, 2),
                 upw=round((b["h"] - max(b["o"], b["c"])) / rg, 2), body1h=round((b["c"] - b["o"]) / b["o"] * 100, 2),
                 hi24=round((c[i] / max(x["h"] for x in cs[i - 23:i + 1]) - 1) * 100, 2),
                 lo7=round((c[i] / min(x["l"] for x in cs[i - 167:i + 1]) - 1) * 100, 2),
                 hi30=round((c[i] / max(x["h"] for x in cs[max(0, i - 719):i + 1]) - 1) * 100, 2),
                 d20h=round((c[i] / P["e20"][i] - 1) * 100, 2),
                 up120=1 if P["s120"][i] and P["s120"][i] > P["s120"][i - 24] else 0,
                 dclong=1 if any(P["s50"][k - 1] >= P["s100"][k - 1] and P["s50"][k] < P["s100"][k] for k in range(i - 23, i + 1) if P["s100"][k - 1]) or
                 any(P["s120"][k - 1] >= P["s240"][k - 1] and P["s120"][k] < P["s240"][k] for k in range(i - 23, i + 1) if P["s240"][k - 1]) else 0)
        if dk >= 130:
            f["dd50"] = round((D[dk]["c"] / P["de50"][dk] - 1) * 100, 2)
            f["dup120"] = 1 if D[dk]["c"] > P["ds120"][dk] else 0
            f["dgreen"] = next((n for n in range(10) if not D[dk - n]["c"] > D[dk - n]["o"]), 10)
            f["prior90"] = 1 if any(D[k]["c"] / D[k - 1]["c"] - 1 >= 0.30 for k in range(dk - 90, dk - 1) if D[k - 1]["c"]) else 0
            f["dchg3"] = round((D[dk]["c"] / D[dk - 3]["c"] - 1) * 100, 2)
        j = B["ix"].get(b["t"][:13])
        if j and j > 30:
            f["b24"] = round((B["c"][j] / B["c"][j - 24] - 1) * 100, 2)
            f["bg1h"] = round((B["c"][j] / B["e20"][j] - 1) * 100, 2)
            bk = B["dpos"].get((b["ts"] - timedelta(hours=9)).date(), 0) - 1
            if bk > 50:
                f["bd50"] = round((B["D"][bk]["c"] / B["de50"][bk] - 1) * 100, 2)
        res.append(f)
    OUT[kind] = res
    print(kind, sum(1 for x in res if x), "/", len(res), flush=True)
_z = base64.b64encode(zlib.compress(json.dumps(OUT, ensure_ascii=False).encode(), 9)).decode()
for _i in range(0, len(_z), 30000):
    print(f"Z8 0 {_i // 30000} {_z[_i:_i + 30000]}")
print("===== 결과 =====\n끝", flush=True)
