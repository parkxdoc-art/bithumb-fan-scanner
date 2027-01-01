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


# ── 1/1 엉아: 지금 봇 고치기 3가지 ① 요일 ② 손절 뒤 다시 사기 ③ 자꾸 손절 나는 코인 빼기 ──
from datetime import datetime as _dtm, timedelta as _td
B1 = {k: list(S[k]) for k in S}
W4 = ["스윙", "단타", "추세선", "급등주"]
_wd = lambda x: _dtm.fromisoformat(x["a"][:19]).weekday()     # 월0 … 일6 (한국 시간)
_H = {}


def h1(m):
    if m not in _H:
        try:
            _H[m] = dt.fetch(m, 60, 24 * 420)
        except Exception:
            _H[m] = []
    return _H[m]


def reentry(trades, tp, sl, mx):
    """손절(손실로 끝난) 매매: 판 뒤 24시간 안에 산 값까지 다시 오면 그 값에 다시 사기 → +tp 익절 / -sl 손절 / mx시간"""
    out = []
    for x in trades:
        if x["pct"] >= 0:
            continue
        cs = h1(x["m"])
        if not cs:
            continue
        ix = {c["t"][:13]: k for k, c in enumerate(cs)}
        ka, kb = ix.get(x["a"][:13]), ix.get(x["b"][:13])
        if ka is None or kb is None:
            continue
        e = cs[ka]["o"]
        for q in range(kb + 1, min(kb + 25, len(cs))):
            if cs[q]["h"] >= e:
                g, qq = None, None
                for r in range(q + 1, min(q + mx + 1, len(cs))):
                    if cs[r]["l"] <= e * (1 - sl):
                        g, qq = -sl * 100, r
                        break
                    if cs[r]["h"] >= e * (1 + tp):
                        g, qq = tp * 100, r
                        break
                if g is None:
                    qq = min(q + mx, len(cs) - 1)
                    g = cs[qq]["c"] / e * 100 - 100
                out.append(dict(m=x["m"], a=cs[q]["t"][:19], b=cs[qq]["t"][:19], pct=g - 0.25))
                break
    return out


def blacklist(n, days):
    """코인이 최근 days일 안에 손실로 끝난 게 n번 이상이면 안 사기 (4개 전략 모두 합쳐서 · 그 전에 끝난 것만)"""
    allx = sorted([x for k in W4 for x in B1[k]], key=lambda x: x["b"])
    res, cut = {}, 0
    for k in W4:
        L = []
        for x in B1[k]:
            lo_ = (_dtm.fromisoformat(x["a"][:19]) - _td(days=days)).isoformat()
            bad = sum(1 for y in allx if y["m"] == x["m"] and lo_ <= y["b"] < x["a"] and y["pct"] < 0)
            if bad >= n:
                cut += 1
                continue
            L.append(x)
        res[k] = L
    return res, cut


def case(title, alt=None, extra=None, amt=None):
    for k in S:
        S[k] = list(B1[k])
    if alt:
        S.update(alt)
    use = list(NEW)
    if extra:
        S["다시 사기"] = extra
        use.append("다시 사기")
        if "다시 사기" not in ORDER:
            ORDER.append("다시 사기")
    return use


CASES = []
for nm, days_, keys in [("일·월 안 사기 (급등·단타)", {6, 0}, ("급등주", "단타")), ("일·월 안 사기 (4개 전부)", {6, 0}, W4),
                        ("일요일만 안 사기 (4개)", {6}, W4), ("월요일만 안 사기 (4개)", {0}, W4), ("금요일만 사기 (급등·단타)", {0, 1, 2, 3, 5, 6}, ("급등주", "단타"))]:
    alt = {k: [x for x in B1[k] if _wd(x) not in days_] for k in keys}
    CASES.append((nm, alt, None, sum(len(B1[k]) - len(alt[k]) for k in keys)))
for tp, sl, mx in [(0.05, 0.03, 24), (0.10, 0.05, 48), (0.03, 0.03, 24)]:
    ex_ = reentry(B1["급등주"] + B1["단타"], tp, sl, mx)
    CASES.append((f"손절 뒤 다시 사기 +{tp * 100:.0f}/-{sl * 100:.0f} {mx}시간 (급등·단타)", None, ex_, len(ex_)))
    print("다시 사기", tp, sl, len(ex_), f"{sum(x['pct'] for x in ex_):+.0f}%p", flush=True)
for n, d_ in [(2, 30), (2, 60), (3, 90)]:
    alt, cut = blacklist(n, d_)
    CASES.append((f"{d_}일 안 손실 {n}번↑ 코인 빼기", alt, None, cut))
for c0 in (1000000, 600000):
    for k in S:
        S[k] = list(B1[k])
    one("⭐ 지금", NEW, c0)
    for nm, alt, ex_, cnt in CASES:
        use = case(nm, alt, ex_)
        one(nm + f" [바뀐 매매 {cnt}번]", use, c0, amt={"다시 사기": 100000}, cap={"다시 사기": 3})
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
