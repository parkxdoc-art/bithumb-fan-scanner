"""12/25 엉아: 🚀 급등주 새 최종의 최대 낙폭(4년 -84만) 줄이기
A) 조건 바꾸기 (백테스트 엔진) B) 연속 손절·한 달 손실이면 잠깐 쉬기 (최종 매매 목록에 덧씌워 계산 · 쉬는 동안 신호는 건너뜀)"""
import os
import sys
import time
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import pump  # noqa: E402

B = pump.BT_VARIANTS[0]
nm, rule, sl, tp, tr, mh, ch, cp, mo, op = B


def V(name, sl_=sl, fmax=None, fmin=None, **o):
    d = dict(op, **o)
    if fmax:
        d["fmax"] = dict(d["fmax"], **fmax)
    if fmin:
        d["fmin"] = dict(d["fmin"], **fmin)
    return (name, rule, sl_, tp, tr, mh, ch, cp, mo, d)


VS = [V("새 최종"), V("+ EMA20-50 3%↑ 안 삼", fmax={"EMA20-50거리%": 3}), V("3시간 +1.5%↑", fmin={"3시간 등락%": 1.5}),
      V("3시간 +2%↑", fmin={"3시간 등락%": 2}), V("손절 -4%", sl_=4), V("지키기 +5%→+2%", lock=(5, 2)),
      V("손절 -4% + EMA20-50 3%↑ 안 삼", sl_=4, fmax={"EMA20-50거리%": 3}),
      V("3시간 +1.5%↑ + EMA20-50 3%↑ 안 삼", fmin={"3시간 등락%": 1.5}, fmax={"EMA20-50거리%": 3})]
pump.BT_VARIANTS = VS
fn, mk, _ = app.KINDS["pumpbt"]
P = lambda s: datetime.fromisoformat(str(s)[:19])


def dd_of(ts):
    eq = pk = dd = 0
    for t in sorted(ts, key=lambda t: t["exitTime"]):
        eq += t["won"]
        pk = max(pk, eq)
        dd = min(dd, eq - pk)
    return dd


def pause(ts, n=None, hours=None, month=None):
    out, closed = [], []
    for t in sorted(ts, key=lambda t: t["entryTime"]):
        e = P(t["entryTime"])
        done = sorted([x for x in out if P(x["exitTime"]) <= e], key=lambda x: x["exitTime"])
        if n and len(done) >= n and all(x["won"] <= 0 for x in done[-n:]) and e - P(done[-1]["exitTime"]) < timedelta(hours=hours):
            continue
        if month is not None:
            mon = sum(x["won"] for x in done if x["exitTime"][:7] == t["entryTime"][:7])
            if mon <= -month:
                continue
        out.append(t)
    return out


def line(name, ts, cap=3e6):
    ws = [t["won"] for t in ts]
    if not ws:
        return f"{name}: 0번"
    yrs = {}
    for t in ts:
        yrs.setdefault(t["entryTime"][:4], 0)
        yrs[t["entryTime"][:4]] += t["won"]
    d = dd_of(ts)
    return (f"{name}: {len(ws)}번 · 승률 {sum(w > 0 for w in ws) / len(ws) * 100:.0f}% · 총 {sum(ws) / 1e4:+.0f}만 · 최대낙폭 {d / 1e4:.0f}만 ({d / cap * 100:.0f}%) · "
            f"수익/낙폭 {sum(ws) / max(-d, 1):.1f} · 해마다(달력) {' '.join(f'{y[2:]}:{v / 1e4:+.0f}' for y, v in sorted(yrs.items()))}")


t0 = time.time()
out = ["[빗썸] 🚀 급등주 최대 낙폭 줄이기 (150만×2칸 = 300만 기준)"]
for days in (1460, 365):
    res = fn(mk({"days": days, "allTrades": True}), progress=lambda d, t, m: None)
    out.append(f"── {days // 365}년 ──")
    allt = res.get("allTrades") or {}
    for vi, v in enumerate(res["variants"]):
        k = int(res["params"]["capital"] // res["params"]["invest"])
        ts = pump.dt.cap_open(allt.get(vi) or allt.get(str(vi)) or [], k) if allt else []
        out.append(line(v["name"], ts) if ts else f"{v['name']}: 총 {v['totalWon'] / 1e4:+.0f}만 · 최대낙폭 {v['maxDDWon'] / 1e4:.0f}만")
    base = res["trades"]
    for nn, hh in ((2, 24), (3, 24), (3, 48), (2, 48), (4, 72)):
        out.append(line(f"새 최종 + 연속 손절 {nn}번이면 {hh}시간 쉬기", pause(base, n=nn, hours=hh)))
    for mm in (30e4, 50e4):
        out.append(line(f"새 최종 + 한 달 -{mm / 1e4:.0f}만이면 그 달 쉬기", pause(base, month=mm)))
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
