"""1/2 엉아: 단타 힘 점수(24시간 상승 · 밴드 폭 · 1시간 EMA 간격 · 시장 폭 · 일봉 20선 위)를 급등주 · 추세선 8년 매매에도 붙여 보기 — 분석용 매매 목록"""
import base64, json, os, sys, time, zlib
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
import pump  # noqa: E402
import tl_alert as ta  # noqa: E402
from scanner import ema  # noqa: E402
t0 = time.time()
DAYS = 2920
_b = json.loads(os.environ.get("BT_BODY") or "{}")
WHAT = _b.get("what", "both")
OUT = {}
if WHAT in ("both", "pump"):
    pump.BT_VARIANTS = pump.BT_VARIANTS[:1]
    res = pump.backtest({"days": DAYS, "allTrades": True}, progress=lambda d, t, m: None)
    OUT["급등주"] = [dict(m=x["market"], a=x["entryTime"], pct=x["pct"], won=x["won"]) for x in res["allTrades"][0]]
    print("급등주", len(OUT["급등주"]), f"{(time.time() - t0) / 60:.0f}분", flush=True)
if WHAT in ("both", "tl"):
    BARS = DAYS * 6 + 300
    pool, names, _, note = pump.hist_pool(dict(days=DAYS, topN=9999, minValue=1e9), lambda *a: None, cap=9999)
    btcup = ta.btc_up_map(dt.fetch("KRW-BTC", 240, BARS))
    ta.MINVAL, ta.TOUCH = 1e9, 4
    L = []
    for m in pool:
        try:
            cs = dt.fetch(m, 240, BARS)
        except Exception:
            continue
        if len(cs) < 400:
            continue
        idx = {x["t"]: k for k, x in enumerate(cs)}
        tl, done = {"last": {m: cs[ta.W]["t"]}}, []
        ta.process(tl, m, m, cs, btcup, [], done=done)
        for x in done:
            ki, kj = idx[x["t"]], idx[x["tj"]]
            ka = max(range(ki - ta.W, ki - ta.L), key=lambda k: cs[k]["h"])
            if min(c["l"] for c in cs[ka:ki + 1]) / cs[ka]["h"] - 1 <= -0.15 or kj + 1 >= len(cs):
                continue
            e = cs[kj + 1]["o"]
            st, lock, pct, ex = e * 0.97, False, None, None
            for jj in range(kj + 1, min(len(cs), kj + 61)):
                c = cs[jj]
                if c["l"] <= st:
                    pct, ex = min(c["o"], st) / e * 100 - 100.25, jj
                    break
                if c["h"] >= e * 1.10:
                    pct, ex = 9.75, jj
                    break
                if not lock and c["h"] >= e * 1.05:
                    lock, st = True, e * 1.02
            if pct is None:
                ex = min(len(cs) - 1, kj + 60)
                pct = cs[ex]["c"] / e * 100 - 100.25
            L.append(dict(m=m, a=cs[kj + 1]["t"], b=cs[ex]["t"], pct=pct))

    OUT["추세선"] = [dict(m=x["m"], a=x["a"], pct=x["pct"], won=x["pct"] * 1000) for x in L]
    print("추세선", len(OUT["추세선"]), f"{(time.time() - t0) / 60:.0f}분", flush=True)
# ── 힘 지표: 산 시각 직전에 마감된 1시간봉 기준 (미래 안 봄) ──
C = {}


def feats(m, a):
    if m not in C:
        got, _ = dt._cload(m, 60)
        cs = [dt._conv(x) for _, x in sorted(got.items())]
        c = [x["c"] for x in cs]
        e12, e26 = ema(c, 12), ema(c, 26)
        dk, dc = [], []
        for x in cs:
            d = (x["ts"] - timedelta(hours=9)).date()
            if not dk or dk[-1] != d:
                dk.append(d); dc.append(x["c"])
            else:
                dc[-1] = x["c"]
        de = ema(dc, 20)
        C[m] = (cs, {x["t"][:13]: k for k, x in enumerate(cs)}, c, e12, e26, {d: k for k, d in enumerate(dk)}, dc, de)
    cs, ix, c, e12, e26, dpos, dc, de = C[m]
    ta_ = datetime.fromisoformat(a[:19] if "T" in a else a + "T09:00:00") - timedelta(hours=1)
    i = ix.get(ta_.strftime("%Y-%m-%dT%H"))
    if i is None or i < 30:
        return None
    w = c[i - 19:i + 1]; mu = sum(w) / 20; sd = (sum((x - mu) ** 2 for x in w) / 20) ** 0.5
    dkx = dpos.get((cs[i]["ts"] - timedelta(hours=9)).date(), 0) - 1
    return dict(chg24h=round((c[i] / c[i - 24] - 1) * 100, 2), bbWidth=round(4 * sd / mu * 100, 2),
                emaGap=round((e12[i] / e26[i] - 1) * 100, 3) if e26[i] else None,
                coinDGap=round((dc[dkx] / de[dkx] - 1) * 100, 2) if dkx >= 20 and de[dkx] else None, day=str((cs[i]["ts"] - timedelta(hours=9)).date()))


for k, L in OUT.items():
    for x in L:
        f = feats("KRW-" + x["m"] if not x["m"].startswith("KRW-") else x["m"], x["a"])
        if f:
            x.update(f)
print("지표 끝", f"{(time.time() - t0) / 60:.0f}분", flush=True)
_z = base64.b64encode(zlib.compress(json.dumps(OUT, ensure_ascii=False).encode(), 9)).decode()
for _i in range(0, len(_z), 30000):
    print(f"Z8 0 {_i // 30000} {_z[_i:_i + 30000]}")
print("===== 결과 =====\n" + " · ".join(f"{k} {len(v)}번" for k, v in OUT.items()), flush=True)
