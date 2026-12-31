"""12/28 엉아: 실제 통장 그대로 4개 합친 백테스트 (1년) — 60만 원 한 통장 · 승률 순서(스윙 → 단타 → 추세선 → 급등주) · 같은 코인 한 번만
월별 손익 · 손해 달 · 가장 나쁜 달 · 전략별 몫 · 돈 없어서 건너뛴 신호"""
import os
import sys
import time
from collections import Counter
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
S["단타"] = [dict(m=x["market"], a=iso(x["entryTime"]), b=iso(x["exitTime"]), pct=x["pct"]) for x in r["trades"]]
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


def sim(cash0, amt, cap, use, comp=False, order=None, mult=None):
    order = order or ORDER
    ev = []
    for k in use:
        for x in S[k]:
            ev.append((x["a"], 1, order.index(k), k, x))
            ev.append((x["b"], 0 if x["b"] > x["a"] else 2, order.index(k), k, x))   # 같은 봉에서 사고 판 건 산 다음에 팔기
    ev.sort(key=lambda e: (e[0], e[1], e[2]))
    cash, held, open_n, live = cash0, {}, {k: 0 for k in ORDER}, set()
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
            if cash < a_:
                skip[k]["cash"] += 1
                continue
            cash -= a_
            inv += a_
            size[id(x)] = a_
            held[x["m"]] = id(x)
            open_n[k] += 1
            live.add(id(x))
        else:
            if id(x) not in live:
                continue
            live.discard(id(x))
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
# 12/31 엉아 2: 효율 좋은 급등주·단타 신호 늘리기 — 상위 100개 · 단타 주말 · 단타 24시간 (통장 전체 60만 · 1년)
cv = lambda r: [dict(m=x["market"], a=iso(x["entryTime"]), b=iso(x["exitTime"]), pct=x["pct"],
                     frac=x.get("amount", r["params"].get("invest", 1)) / r["params"].get("invest", 1) if "invest" in r["params"] else 1) for x in r["trades"]]
ALT = {}
for nm, kind, body in [("단타 상위100", "bt", {"topN": 100}), ("단타 주말도", "bt", {"weekendOff": False}),
                       ("단타 0~24시", "bt", {"hourFrom": 0, "hourTo": 24}), ("단타 상위100+주말", "bt", {"topN": 100, "weekendOff": False}),
                       ("급등 상위100", "pumpbt", {"topN": 100})]:
    try:
        ALT[nm] = cv(run(kind, body))
        print(nm, len(ALT[nm]), f"{(time.time() - t0) / 60:.0f}분", flush=True)
    except Exception as e:
        print(nm, "실패", e, flush=True)
B0 = {k: list(S[k]) for k in S}

def one(title, swaps):
    for k in S:
        S[k] = list(B0[k])
    for k, nm in swaps:
        S[k] = ALT[nm]
    taken, skip, mon, by, cum, dd = sim(600000, A2, CAP5, NEW, order=NEW)
    h1 = sum(w for t, k, w, _ in taken if t[:7] < "2026-07")
    h2 = cum - h1
    c100 = sim(1000000, A2, CAP5, NEW, order=NEW)[4]
    raw = {k: (len(S[k]), sum(1 for x in S[k] if x["pct"] > 0), sum(x["pct"] for x in S[k])) for k in ("단타", "급등주")}
    out.append(f"ROW|{title}|{cum / 1e4:+.1f}|{dd / 1e4:.1f}|{h1 / 1e4:+.1f}|{h2 / 1e4:+.1f}|{len(taken)}|{sum(skip[k]['cash'] for k in NEW)}|{c100 / 1e4:+.1f}|"
               f"단타 {raw['단타'][0]}번 {raw['단타'][1] / max(raw['단타'][0], 1) * 100:.0f}% 합 {raw['단타'][2]:+.0f}%p · 급등 {raw['급등주'][0]}번 {raw['급등주'][1] / max(raw['급등주'][0], 1) * 100:.0f}% 합 {raw['급등주'][2]:+.0f}%p|"
               f"통장에서 단타 {by['단타'][0]}번 {by['단타'][2] / 1e4:+.1f}만 · 급등 {by['급등주'][0]}번 {by['급등주'][2] / 1e4:+.1f}만")

one("⭐ 지금", [])
for nm in ALT:
    one(nm, [("단타" if nm.startswith("단타") else "급등주", nm)])
if "급등 상위100" in ALT:
    for nm in [n for n in ALT if n.startswith("단타")]:
        one(f"급등 상위100 + {nm}", [("급등주", "급등 상위100"), ("단타", nm)])
for k in S:
    S[k] = list(B0[k])
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
