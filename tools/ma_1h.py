"""12/30 엉아 (2차: 큰 코인 10개로 늘려서 횟수↑ · 같은 필터): 비트 1시간봉 5 > 25 > 75 정배열 + 5선 이탈 뒤 회복 · 손절 25선(손절폭 1%↑) — 승률 올리기 실험
필터를 하나씩 더해서 승률·한 번 평균·4구간이 어떻게 바뀌나 · 비용 왕복 0.2% · 9년"""
import os
import sys
import time
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
from scanner import sma  # noqa: E402

t0 = time.time()
MKN = "KRW-BTC"


def load(mk):
    global H, D, H4, cl, vo, M5, M25, M75, V20, R14, DAY, H4AL, MKN
    MKN = mk
    H = dt.fetch(mk, 60, 9 * 365 * 24 + 300)
    D = dt.fetch_days(mk, 9 * 365 + 120)
    H4 = dt.fetch(mk, 240, 9 * 365 * 6 + 300)
    cl = [x["c"] for x in H]
    vo = [x["v"] for x in H]
    M5, M25, M75 = sma(cl, 5), sma(cl, 25), sma(cl, 75)
    V20 = sma(vo, 20)
    R14 = dt.rsi_series(cl, 14)
    dc = [x["c"] for x in D]
    d5, d25, d75 = sma(dc, 5), sma(dc, 25), sma(dc, 75)
    DAY = {x["t"][:10]: dict(al=d75[k] is not None and d5[k] > d25[k] > d75[k], up25=d25[k] is not None and dc[k] > d25[k]) for k, x in enumerate(D)}
    h4c = [x["c"] for x in H4]
    h5, h25, h75 = sma(h4c, 5), sma(h4c, 25), sma(h4c, 75)
    H4AL = {x["t"][:13]: (h75[k] is not None and h5[k] > h25[k] > h75[k]) for k, x in enumerate(H4)}


def h4_at(t):
    """그 시각 이미 마감된 4시간봉"""
    dtt = datetime.fromisoformat(t[:13] + ":00:00")
    for back in range(4, 9):
        key = (dtt - timedelta(hours=back)).isoformat()[:13]
        if key in H4AL:
            return H4AL[key]
    return False


prevd = lambda t: (datetime.fromisoformat(t[:10]) - timedelta(days=1)).strftime("%Y-%m-%d")


def run(rr=2.0, f=None, be=None, hold=168):
    f = f or {}
    out, i, N = [], 80, len(H)
    while i < N - 1:
        c, p = H[i], H[i - 1]
        if not (M75[i] and M5[i] > M25[i] > M75[i]) or not (p["c"] < M5[i - 1]) or c["c"] <= M5[i]:
            i += 1
            continue
        e, st = c["c"], M25[i]
        risk = (e - st) / e * 100
        if st >= e or risk < 1.0:
            i += 1
            continue
        dd = DAY.get(prevd(c["t"]), {})
        ok = True
        if f.get("dayal") and not dd.get("al"):
            ok = False
        if f.get("day25") and not dd.get("up25"):
            ok = False
        if f.get("h4") and not h4_at(c["t"]):
            ok = False
        if f.get("vol") and not (V20[i] and vo[i] >= V20[i] * f["vol"]):
            ok = False
        if f.get("rsi") and not (R14[i] is not None and R14[i] >= f["rsi"]):
            ok = False
        if f.get("bull") and not (c["c"] > c["o"] and (c["c"] - c["l"]) >= (c["h"] - c["l"]) * 0.6):
            ok = False
        if f.get("night") and 0 <= int(c["t"][11:13]) < 6:
            ok = False
        if f.get("touch25") and not (min(H[i - 1]["l"], c["l"]) <= M25[i] * 1.005):
            ok = False
        if f.get("maxr") and risk > f["maxr"]:
            ok = False
        if not ok:
            i += 1
            continue
        tg = e + (e - st) * rr
        res, k, bed = None, i + 1, False
        for k in range(i + 1, min(N, i + 1 + hold)):
            x = H[k]
            if x["l"] <= st:
                res = min(x["o"], st) / e * 100 - 100
                break
            if x["h"] >= tg:
                res = max(x["o"], tg) / e * 100 - 100
                break
            if be and not bed and x["h"] >= e + (e - st) * be:
                st, bed = e * 1.002, True
        if res is None:
            res = H[min(N - 1, k)]["c"] / e * 100 - 100
        out.append(dict(t=c["t"], pct=res - 0.2, m=MKN, a=c["t"][:19], b=H[min(N - 1, k)]["t"][:19]))
        i = k + 1
    return out


def line(name, tr):
    if not tr:
        return f"{name} | 0번"
    vs = [x["pct"] for x in tr]
    q = [sum(vs[k * len(vs) // 4:(k + 1) * len(vs) // 4]) for k in range(4)]
    sv = sorted(vs)
    eq, pk, mdd = 1.0, 1.0, 0.0
    for v in vs:
        eq *= 1 + v / 100
        pk = max(pk, eq)
        mdd = min(mdd, eq / pk - 1)
    ok = all(x > 0 for x in q) and sum(sv[:-5]) > 0 and len(vs) >= 30
    return (f"{'✅' if ok else '❌'} {name} | {len(vs)}번 · 승률 {sum(v > 0 for v in vs) / len(vs) * 100:.0f}% · 한 번 평균 {sum(vs) / len(vs):+.2f}% | "
            f"4구간 {' / '.join(f'{x:+.0f}' for x in q)} | 통장 전부 {(eq - 1) * 100:+.0f}% · 낙폭 {mdd * 100:.0f}%")


def trades3(coins=("KRW-BTC", "KRW-ETH", "KRW-XRP"), f=None, rr=2.0, be=1.0):
    """12/30: 합친 통장 시험용 — 큰 코인 3개 매매 목록 (일봉 25일선 위 + 4시간 정배열 + 1R 본전)"""
    f = f if f is not None else dict(day25=True, h4=True)
    allt = []
    for mk in coins:
        load(mk)
        allt += run(rr=rr, f=f, be=be)
    return sorted(allt, key=lambda x: x["a"])


if __name__ == "__main__":
    COINS = ["KRW-BTC", "KRW-ETH", "KRW-XRP", "KRW-SOL", "KRW-DOGE", "KRW-ADA", "KRW-TRX", "KRW-LINK", "KRW-BCH", "KRW-AVAX"]
    V = [("기본 (1:2 · 손절폭 1%↑)", {}, 2.0, None),
         ("일봉 25일선 위 + 4시간 정배열", dict(day25=True, h4=True), 2.0, None),
         ("일봉 정배열 + 1R 본전", dict(dayal=True), 2.0, 1.0),
         ("일봉 25일선 위 + 4시간 정배열 + 1R 본전", dict(day25=True, h4=True), 2.0, 1.0)]
    out = ["[빗썸] 큰 코인 10개 1시간봉 5>25>75 정배열 눌림 회복 (코인마다 9년 또는 상장 뒤부터 · 비용 0.2%)"]
    ALLT = {v[0]: [] for v in V}
    for mk in COINS:
        try:
            load(mk)
        except Exception as e:
            out.append(f"{mk}: 불러오기 실패 {e}")
            continue
        out.append(f"\n■ {mk[4:]} ({H[80]['t'][:10]} ~)")
        for name, f, rr, be in V:
            tr = run(rr=rr, f=f, be=be)
            ALLT[name] += tr
            out.append(line(name, tr))
    out.append("\n■ 10개 합치면 (시간 순)")
    for name, *_ in V:
        tr = sorted(ALLT[name], key=lambda x: x["t"])
        yrs = sorted({x["t"][:4] for x in tr})
        out.append(line(name, tr).split(" | 통장")[0] + " | 해마다 매매 수 " + " ".join(f"{y[2:]}:{sum(1 for x in tr if x['t'][:4] == y)}" for y in yrs))
    print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
