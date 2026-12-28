"""12/28 엉아: 최근 3달 단타가 왜 약한가 — 1년 단타 매매를 3달씩 나눠서 무엇이 달라졌는지 비교
(신호 수 · 승률 · 익절/손절 비율 · 손절폭 · 산 뒤 최고(MFE) · 판 뒤 더 올랐나 · 셋업 · 시간 · 시장 넓이 · 비트 흐름 · 놓친 신호)"""
import os
import sys
import time
from collections import Counter
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import daytrade as dt  # noqa: E402

t0 = time.time()
fn, mk, _ = app.KINDS["bt"]
p = mk({})
r = fn(p, progress=lambda d, t, m: None)
T = sorted(r["trades"], key=lambda t: t["entryTime"])
end = datetime.utcnow() + timedelta(hours=9)
st = end - timedelta(days=p["days"])
E = [(st + timedelta(days=p["days"] * k / 4)).strftime("%Y-%m-%dT%H:%M:%S") for k in range(5)]
E[0], E[-1] = "0", "9999"
btc = dt.fetch("KRW-BTC", 1440 if False else 240, p["days"] * 6 + 60)
bt = {x["t"][:10]: x["c"] for x in btc}
days = sorted(bt)


def btc_chg(d, n):
    k = days.index(d) if d in days else None
    if k is None or k < n:
        return None
    return bt[days[k]] / bt[days[k - n]] * 100 - 100


avg = lambda xs: sum(xs) / len(xs) if xs else 0
out = [f"[빗썸] 단타 3달씩 비교 (1년 · {len(T)}번 · 한 번 {p['invest'] / 10000:.0f}만)"]
for q in range(4):
    ts = [t for t in T if E[q] <= t["entryTime"] < E[q + 1]]
    if not ts:
        out.append(f"\n■ {q + 1}구간: 매매 없음")
        continue
    w = [t["won"] for t in ts]
    why = Counter(t["why"] for t in ts)
    setup = Counter(t["setup"] for t in ts)
    hrs = Counter(int(t["entryTime"][11:13]) // 6 * 6 for t in ts)
    br = [t["breadth"] for t in ts if t.get("breadth") is not None]
    risk = [(t["entry"] - t["stop"]) / t["entry"] * 100 for t in ts]
    tgt = [(t["target"] - t["entry"]) / t["entry"] * 100 for t in ts]
    mfe = [t["mfe"] for t in ts if t.get("mfe") is not None]
    loss = [t for t in ts if t["won"] <= 0]
    aft = [t["aftHi"] for t in loss if t.get("aftHi") is not None]
    bc = [btc_chg(t["entryTime"][:10], 6 * 7) for t in ts]
    bc = [x for x in bc if x is not None]
    coins = Counter(t["market"][4:] for t in ts).most_common(4)
    d0, d1 = (E[q] if q else T[0]["entryTime"])[:10], (E[q + 1] if q < 3 else T[-1]["entryTime"])[:10]
    out += [f"\n■ {q + 1}구간 ({d0}~{d1})",
            f"매매 {len(ts)}번 · 승률 {sum(v > 0 for v in w) / len(w) * 100:.0f}% · 합 {sum(w) / 10000:+.1f}만 · 한 번 평균 {avg([t['pct'] for t in ts]):+.2f}%",
            f"이긴 매매 평균 {avg([t['pct'] for t in ts if t['won'] > 0]):+.2f}% · 진 매매 평균 {avg([t['pct'] for t in loss]):+.2f}%",
            "끝난 방식: " + " · ".join(f"{k} {v}" for k, v in why.most_common()),
            "셋업: " + " · ".join(f"{k} {v}" for k, v in setup.most_common()),
            f"손절폭 평균 -{avg(risk):.2f}% · 목표폭 평균 +{avg(tgt):.2f}% · 산 뒤 최고(손절폭 배수) 평균 {avg(mfe):.2f}",
            f"진 매매가 판 뒤 다시 손절폭만큼 넘게 오른 비율: {sum(a >= 1 for a in aft) / len(aft) * 100 if aft else 0:.0f}% ({len(aft)}번 중)",
            "산 시각(6시간 단위): " + " · ".join(f"{h}시~ {hrs[h]}" for h in sorted(hrs)),
            f"시장 넓이(살 때 오르는 코인 비율) 평균 {avg(br):.0f}% · 비트 7일 등락 평균 {avg(bc):+.1f}%",
            "많이 산 코인: " + " · ".join(f"{c} {n}" for c, n in coins)]
# 승패 갈림: 시장 넓이 · 비트 7일로 나눠 보기 (1년 전체)
out.append("\n■ 1년 전체: 살 때 상황별")
for lab, f in (("시장 넓이 50%↑", lambda t: (t.get("breadth") or 0) >= 50), ("시장 넓이 50% 아래", lambda t: t.get("breadth") is not None and t["breadth"] < 50),
               ("비트 7일 +", lambda t: (btc_chg(t["entryTime"][:10], 42) or 0) > 0), ("비트 7일 -", lambda t: (btc_chg(t["entryTime"][:10], 42) or 0) <= 0)):
    ts = [t for t in T if f(t)]
    if ts:
        out.append(f"{lab}: {len(ts)}번 · 승률 {sum(t['won'] > 0 for t in ts) / len(ts) * 100:.0f}% · 합 {sum(t['won'] for t in ts) / 10000:+.1f}만 · 마지막 3달 {sum(t['won'] for t in ts if t['entryTime'] >= E[3]) / 10000:+.1f}만 ({sum(1 for t in ts if t['entryTime'] >= E[3])}번)")
print("===== 결과 =====\n" + "\n".join(out) + f"\n({(time.time() - t0) / 60:.0f}분)")
