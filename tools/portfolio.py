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


# ── 1/1 엉아 9번: 무너지는 패턴(헤드앤숄더 목선 이탈 · 쌍봉 이탈 · 하락 삼각형 이탈 · 박스 아래 이탈)이 나오면 다음 날 09시에 팔기 / 5일 안에 나왔으면 안 사기 ──
from datetime import datetime as _dtm, timedelta as _td
_PD = {}


def bear(m):
    """코인 일봉(09시 시작) · 날짜별 무너지는 패턴 · 1시간봉(산 값 찾기)"""
    if m in _PD:
        return _PD[m]
    try:
        cs = dt.fetch(m, 60, 24 * 560)
    except Exception:
        _PD[m] = None
        return None
    H1 = {x["t"][:13]: x for x in cs}
    D, cur = [], None
    for r in cs:
        d = (r["ts"] - _td(hours=9)).date()
        if cur is None or cur["d"] != d:
            if cur:
                D.append(cur)
            cur = dict(d=d, o=r["o"], h=r["h"], l=r["l"], c=r["c"])
        else:
            cur["h"] = max(cur["h"], r["h"]); cur["l"] = min(cur["l"], r["l"]); cur["c"] = r["c"]
    if cur:
        D.append(cur)
    D = D[:-1]
    n, K = len(D), 3
    h = [x["h"] for x in D]; lo = [x["l"] for x in D]; c = [x["c"] for x in D]
    ph = [j for j in range(K, n - K) if h[j] == max(h[j - K:j + K + 1])]
    pl = [j for j in range(K, n - K) if lo[j] == min(lo[j - K:j + K + 1])]
    B = {}
    for t in range(61, n):
        Hh = [j for j in ph if t - 120 <= j <= t - K]
        Ll = [j for j in pl if t - 120 <= j <= t - K]
        why = None
        if len(Hh) >= 3:
            a, b_, d_ = Hh[-3], Hh[-2], Hh[-1]
            if h[b_] > h[a] and h[b_] > h[d_] and abs(h[a] - h[d_]) / h[b_] < 0.10 and t - d_ <= 20:
                l1 = [j for j in Ll if a < j < b_]; l2 = [j for j in Ll if b_ < j < d_]
                if l1 and l2 and c[t] < min(lo[l1[-1]], lo[l2[-1]]) <= c[t - 1]:
                    why = "헤드앤숄더"
        if not why and len(Hh) >= 2:
            b_, d_ = Hh[-2], Hh[-1]
            if abs(h[b_] - h[d_]) / h[d_] < 0.04 and d_ - b_ >= 8 and t - d_ <= 20:
                mids = [j for j in Ll if b_ < j < d_]
                if mids:
                    ml = min(lo[j] for j in mids)
                    if c[t] < ml <= c[t - 1] and h[d_] / ml > 1.08:
                        why = "쌍봉"
        if not why and len(Hh) >= 2 and len(Ll) >= 2 and t - Hh[-1] <= 15:
            h1, h2 = h[Hh[-2]], h[Hh[-1]]; l1, l2 = lo[Ll[-2]], lo[Ll[-1]]
            if abs(l1 - l2) / l2 < 0.02 and h2 < h1 * 0.98 and c[t] < min(l1, l2) <= c[t - 1]:
                why = "하락 삼각형"
        if not why:
            for bl in (20, 40, 60):
                bh, bb = max(h[t - bl:t]), min(lo[t - bl:t])
                if bh / bb <= 1.25 and c[t] < bb <= c[t - 1]:
                    why = "박스 이탈"
                    break
        if why and t + 1 < n:
            B[D[t]["d"]] = (why, D[t + 1]["o"], D[t + 1]["d"])
    _PD[m] = (B, H1)
    return _PD[m]


def pat_fix(trades, sell=True, skip=True, gap=5):
    out, ns, nk, why = [], 0, 0, Counter()
    for x in trades:
        r = bear(x["m"])
        if not r:
            out.append(x)
            continue
        B, H1 = r
        ta_ = _dtm.fromisoformat(x["a"][:19]); tb = _dtm.fromisoformat(x["b"][:19])
        d0 = (ta_ - _td(hours=9)).date(); d1 = (tb - _td(hours=9)).date()
        if skip and any((d0 - _td(days=k)) in B for k in range(1, gap + 1)):
            nk += 1
            continue
        y = x
        if sell:
            bar = H1.get(x["a"][:13])
            if bar:
                e = bar["o"]
                for k in range(0, (d1 - d0).days):
                    dd = d0 + _td(days=k)
                    if dd in B:
                        w, px, nd = B[dd]
                        sb = f"{nd}T09:00:00"
                        if sb < x["b"]:
                            y = dict(x, b=sb, pct=px / e * 100 - 100.25, frac=x.get("frac", 1))
                            ns += 1
                            why[w] += 1
                        break
        out.append(y)
    return out, ns, nk, why


B1 = {k: list(S[k]) for k in S}
RES = {}
for nm, keys, sell, skip in [("팔기만 (스윙·추세선)", ("스윙", "추세선"), True, False), ("안 사기만 (스윙·추세선)", ("스윙", "추세선"), False, True),
                             ("팔기+안 사기 (스윙·추세선)", ("스윙", "추세선"), True, True), ("팔기+안 사기 (4개 전부)", ("스윙", "추세선", "단타", "급등주"), True, True),
                             ("안 사기만 (4개 전부)", ("스윙", "추세선", "단타", "급등주"), False, True)]:
    alt, info = {}, []
    for k in keys:
        alt[k], ns, nk, why = pat_fix(B1[k], sell, skip)
        info.append(f"{k} 일찍 판 것 {ns}번 {dict(why)} · 안 산 것 {nk}번")
    RES[nm] = (alt, " / ".join(info))
    print(nm, RES[nm][1], flush=True)
for c0 in (1000000, 600000):
    for k in S:
        S[k] = list(B1[k])
    one("⭐ 지금", NEW, c0)
    for nm, (alt, info) in RES.items():
        for k in S:
            S[k] = list(B1[k])
        S.update(alt)
        one(nm, NEW, c0)
        out.append("INFO|" + nm + "|" + info)
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
