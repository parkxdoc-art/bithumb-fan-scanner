"""12/28 엉아: 실제 통장 그대로 4개 합친 백테스트 (1년) — 60만 원 한 통장 · 승률 순서(스윙 → 단타 → 추세선 → 급등주) · 같은 코인 한 번만
월별 손익 · 손해 달 · 가장 나쁜 달 · 전략별 몫 · 돈 없어서 건너뛴 신호"""
import os
import sys
import time
from collections import Counter
_DED = {"chg24h": [1.2594, 2.3755, 3.4458, 5.2811], "bbWidth": [2.9763, 4.0805, 5.4456, 7.4189], "emaGap": [0.2288, 0.4242, 0.6311, 0.9888],
        "breadth": [64.0351, 74.359, 83.5443, 91.8033], "coinDGap": [-2.6605, 0.802, 3.3166, 5.9298]}   # 1/2: 8년 단타 앞 4년(2019~22)으로 정한 칸


def _dsc(x):
    """1/2 엉아: 단타 힘 점수 0~20 (24시간 상승 · 밴드 폭 · 1시간선 위 · 시장 폭 · 일봉 20선 위는 낮을수록)"""
    from bisect import bisect_right as _br
    s = 0
    for k, ed in _DED.items():
        v = x.get(k)
        if v is None:
            s += 2
            continue
        b = _br(ed, v)
        s += (4 - b) if k == "coinDGap" else b
    return s


from itertools import combinations

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import daytrade as dt  # noqa: E402
import pump  # noqa: E402
import tl_alert as ta  # noqa: E402

t0 = time.time()
DAYS = 365
S = {}


def run(kind, body):
    fn, mk, _ = app.KINDS[kind]
    return fn(mk(body), progress=lambda d, t, m: None)


def iso(t):
    return t if "T" in t else t + "T09:00:00"


r = run("pumpbt", {})
S["급등주"] = [dict(m=x["market"], a=iso(x["entryTime"]), b=iso(x["exitTime"]), pct=x["pct"], frac=x.get("amount", r["params"]["invest"]) / r["params"]["invest"]) for x in r["trades"]]
print("급등주", len(S["급등주"]), f"{(time.time() - t0) / 60:.0f}분", flush=True)
r = run("bt", {})
S["단타"] = [dict(m=x["market"], a=iso(x["entryTime"]), b=iso(x["exitTime"]), pct=x["pct"], rsi=x.get("rsi"), fb=x.get("fanBreaks") or 0, bg=x.get("btcH1Gap") or 0, sc=_dsc(x)) for x in r["trades"]]
print("단타", len(S["단타"]), f"{(time.time() - t0) / 60:.0f}분", flush=True)
r = run("swingbt", {"days": DAYS, "only": "최종 승률형"})
S["스윙"] = [dict(m=x["market"], a=iso(x["entryTime"]), b=iso(x["exitTime"]), pct=x["pct"]) for x in r["trades"]]
print("스윙", len(S["스윙"]), r.get("tradesName"), f"{(time.time() - t0) / 60:.0f}분", flush=True)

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
start = min(x["a"] for x in S["급등주"])
S["추세선"] = [x for x in L if x["a"] >= start]
print("추세선", len(S["추세선"]), f"{(time.time() - t0) / 60:.0f}분", flush=True)


ORDER = ["스윙", "단타", "추세선", "급등주"]


SWAP = None
MISS = []
SW = dict(n=0, gave=0.0)
_PX = {}


def price_pct(x, t):
    """들고 있는 매매 x를 시각 t(그 시각 1시간봉 시가)에 팔면 몇 % (수수료 0.25% 빼고)"""
    m = x["m"]
    if m not in _PX:
        try:
            cs = dt.fetch(m, 60, 24 * 420)
            _PX[m] = {c["t"][:13]: c for c in cs}
        except Exception:
            _PX[m] = {}
    a = _PX[m].get(x["a"][:13]); b = _PX[m].get(t[:13])
    if not a or not b or not a["o"]:
        return None
    return b["o"] / a["o"] * 100 - 100.25


def sim(cash0, amt, cap, use, comp=False, order=None, mult=None):
    order = order or ORDER
    ev = []
    for k in use:
        for x in S[k]:
            ev.append((x["a"], 1, order.index(k), k, x))
            ev.append((x["b"], 0 if x["b"] > x["a"] else 2, order.index(k), k, x))   # 같은 봉에서 사고 판 건 산 다음에 팔기
    ev.sort(key=lambda e: (e[0], e[1], e[2]))
    cash, held, open_n, live = cash0, {}, {k: 0 for k in ORDER}, set()
    pos = {}
    inv, size = 0.0, {}          # 들고 있는 것 산 금액 합 · 매매별 금액 (복리: 통장 전체 × 처음 비율)
    taken, skip, mon, by = [], {k: dict(cash=0, slot=0, coin=0) for k in ORDER}, {}, {k: [0, 0, 0.0] for k in ORDER}
    for t, kind, _, k, x in ev:
        if kind == 1:
            if id(x) in live:
                continue
            if x["m"] in held:
                skip[k]["coin"] += 1
                continue
            if open_n[k] >= cap[k]:
                skip[k]["slot"] += 1
                continue
            a_ = (cash + inv) * amt[k] / cash0 if comp else amt[k]
            if mult:
                a_ *= mult(x)
            a_ *= x.get("am", 1)
            if a_ <= 0:
                continue
            if cash < a_ and SWAP and k == "스윙":
                cands = [(yid, info) for yid, info in pos.items() if info[0] != "스윙"]
                for yid, (yk, yx, ya) in SWAP(cands, t):
                    if cash >= a_:
                        break
                    now_pct = price_pct(yx, t)
                    if now_pct is None:
                        continue
                    live.discard(yid)
                    pos.pop(yid, None)
                    inv -= ya
                    won = ya * yx.get("frac", 1) * now_pct / 100
                    cash += ya + won
                    held.pop(yx["m"], None)
                    open_n[yk] -= 1
                    size.pop(yid, None)
                    taken.append((t, yk, won, now_pct))
                    mon.setdefault(t[:7], {kk: 0.0 for kk in ORDER})[yk] += won
                    by[yk][0] += 1
                    by[yk][1] += now_pct > 0
                    by[yk][2] += won
                    SW["n"] += 1
                    SW["gave"] += ya * yx.get("frac", 1) * (yx["pct"] - now_pct) / 100   # 원래대로 뒀으면 더 벌었을 돈(+) / 덜 잃었을 돈(-)
            if cash < a_:
                skip[k]["cash"] += 1
                if k == "스윙":
                    MISS.append((x["m"], x["a"][:10], round(x["pct"], 2), round(a_ * x["pct"] / 100)))
                continue
            cash -= a_
            inv += a_
            size[id(x)] = a_
            held[x["m"]] = id(x)
            open_n[k] += 1
            live.add(id(x))
            pos[id(x)] = (k, x, a_)
        else:
            if id(x) not in live:
                continue
            live.discard(id(x))
            pos.pop(id(x), None)
            a_ = size.pop(id(x))
            inv -= a_
            won = a_ * x.get("frac", 1) * x["pct"] / 100     # 반씩: 나머지 반이 안 사졌으면 맡겨 둔 돈의 반만 굴러감
            cash += a_ + won
            held.pop(x["m"], None)
            open_n[k] -= 1
            taken.append((t, k, won, x["pct"]))
            mm = t[:7]
            mon.setdefault(mm, {kk: 0.0 for kk in ORDER})[k] += won
            by[k][0] += 1
            by[k][1] += x["pct"] > 0
            by[k][2] += won
    cum = peak = dd = 0.0
    for t, k, w, _ in sorted(taken):
        cum += w
        peak = max(peak, cum)
        dd = min(dd, cum - peak)
    return taken, skip, mon, by, cum, dd


def report(title, cash0, amt, cap, use, comp=False, order=None, mult=None):
    taken, skip, mon, by, cum, dd = sim(cash0, amt, cap, use, comp, order, mult)
    w = [x for x in taken if x[2] > 0]
    out = [f"\n■ {title}",
           f"매매 {len(taken)}번 · 승률 {len(w) / max(len(taken), 1) * 100:.0f}% · 1년 손익 {cum / 10000:+.1f}만 ({cum / cash0 * 100:+.1f}%) · 최대 손실 구간 {dd / 10000:.1f}만"]
    for k in use:
        n, wn, s_ = by[k]
        sk = skip[k]
        out.append(f"  {k}: {n}번 · 승률 {wn / max(n, 1) * 100:.0f}% · {s_ / 10000:+.1f}만 · 건너뜀(돈 없음 {sk['cash']} · 칸 꽉 참 {sk['slot']} · 같은 코인 {sk['coin']})")
    neg = [m for m, v in mon.items() if sum(v.values()) < 0]
    out.append(f"  월별: 손해 달 {len(neg)} / {len(mon)}달 · 가장 나쁜 달 {min(mon, key=lambda m: sum(mon[m].values()))} {min(sum(v.values()) for v in mon.values()) / 10000:+.1f}만")
    for m in sorted(mon):
        v = mon[m]
        out.append(f"   {m}: {sum(v.values()) / 10000:+.1f}만  (" + " · ".join(f"{k} {v[k] / 10000:+.1f}" for k in use if v[k]) + ")")
    return out


AMT = dict(스윙=100000, 단타=100000, 추세선=100000, 급등주=150000)
CAP = dict(스윙=99, 단타=99, 추세선=3, 급등주=2)
NOCAP = {k: 999 for k in ORDER}
out = ["[빗썸] 실제 통장 그대로 4개 합친 백테스트 (1년 · 승률 순서 · 같은 코인 한 번만)",
       "따로 돌린 결과: " + " · ".join(f"{k} {len(v)}번 {sum(x['pct'] > 0 for x in v) / max(len(v), 1) * 100:.0f}%" for k, v in S.items())]
CAP5 = dict(CAP, 추세선=5)
NEW = ["스윙", "급등주", "단타", "추세선"]
A2 = dict(AMT, 스윙=200000, 추세선=50000)
# 1/1 엉아: 새 전략 3개(패닉 반등 · 알트 약세 반등 · 박스 돌파)를 지금 봇이랑 같은 통장에 (1년 · 100만 · 60만)
import json as _js
EX = _js.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "extra8.json")))
start = min(x["a"] for x in S["급등주"])
for k, v in EX.items():
    S[k] = sorted([x for x in v if x["a"] >= start], key=lambda x: (x["a"], -x.get("sc", 0)))
    print(k, len(S[k]), flush=True)
ORDER[:] = ["스윙", "단타", "추세선", "급등주"] + list(EX)


def one(title, use, cash0, amt=None, cap=None):
    amt = {**A2, **{k: 100000 for k in EX}, **(amt or {})}
    cap = {**CAP5, **{k: 5 for k in EX}, **(cap or {})}
    taken, skip, mon, by, cum, dd = sim(cash0, amt, cap, use, order=ORDER)
    h1 = sum(w for t, k, w, _ in taken if t[:7] < "2026-07")
    neg = sum(1 for v in mon.values() if sum(v.values()) < 0)
    out.append(f"ROW|{cash0 // 10000}만|{title}|{cum / 1e4:+.1f}|{dd / 1e4:.1f}|{h1 / 1e4:+.1f}|{(cum - h1) / 1e4:+.1f}|{len(taken)}|{neg}/{len(mon)}|"
               + " · ".join(f"{k} {by[k][0]}번 {by[k][2] / 1e4:+.1f}만(돈없음{skip[k]['cash']})" for k in use))


# 1/2 엉아 4: 스윙 신호인데 돈이 없으면 → 다른 걸 그 시각 가격에 팔고 스윙 사기
B1 = {k: list(S[k]) for k in S}
_lv = lambda x: 0 if x["sc"] < 7 else 1 if x["sc"] < 12 else 2
S["단타"] = [dict(x, am=(0.6, 1.0, 1.4)[_lv(x)]) for x in B1["단타"]]
RULES = {"손실 중인 것 먼저": lambda c, t: sorted(c, key=lambda z: price_pct(z[1][1], t) if price_pct(z[1][1], t) is not None else 0),
         "수익 중인 것 먼저": lambda c, t: sorted(c, key=lambda z: -(price_pct(z[1][1], t) or 0)),
         "단타 먼저 (손실 중인 것부터)": lambda c, t: sorted(c, key=lambda z: (z[1][0] != "단타", price_pct(z[1][1], t) or 0)),
         "제일 오래 들고 있던 것 먼저": lambda c, t: sorted(c, key=lambda z: z[1][1]["a"])}
for c0 in (1000000, 600000):
    for nm, fn in (("바꿔 타기 없음", None), ("바꿔 타기 있음", RULES["단타 먼저 (손실 중인 것부터)"])):
        SWAP = fn
        MISS.clear()
        one(nm, NEW, c0)
        out.append(f"MISS|{c0 // 10000}만|{nm}|" + " / ".join(f"{m[4:]} {d} {p:+.2f}% ({w / 1e4:+.1f}만)" for m, d, p, w in MISS)
                   + f"|합 {sum(w for *_, w in MISS) / 1e4:+.1f}만")
    SWAP = None
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
