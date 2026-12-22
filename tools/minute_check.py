"""12/22 시험: 빗썸 급등주 최종본을 '들고 있으면 1분마다 현재가로 손절·지키는 선 확인'으로 다시 계산
1시간봉 백테스트 매매(⭐ 최종본)를 그대로 가져와서, 각 매매를 1분봉으로 따라가며 파는 시점·가격만 다시 계산.
- 익절 +15%: 거래소 지정가 (1분봉 고가가 닿으면 그 가격)
- 손절 -5% / +7% 찍은 뒤 +3% 지키기: 1분봉 종가(그때 현재가)가 선 아래면 그 값에 팖 + 매시 3분에 지난 1시간봉 저가도 확인
- 그 밖의 정리(힘없음·비트 급락·지표 전·3일): 원래 백테스트와 같은 시각·가격"""
import os
import sys
import time
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests  # noqa: E402
import app  # noqa: E402
import scanner  # noqa: E402
import pump  # noqa: E402

B0 = pump.BT_VARIANTS[0]
LOCKS = [("지금: +7% 찍으면 +3% 지키기", (7, 3)), ("+8% → +4%", (8, 4)), ("+10% → +3%", (10, 3)), ("+10% → +5%", (10, 5)),
         ("+12% → +6%", (12, 6)), ("+15% 전 지키기 없음 (손절 -5% · 익절 +15%만)", None)]
pump.BT_VARIANTS = [B0] + [(nm,) + tuple(B0[1:-1]) + (dict(B0[-1], lock=lk),) for nm, lk in LOCKS[1:]]
fn, mk, _ = app.KINDS["pumpbt"]
t0 = time.time()
body = mk({})
body["allTrades"] = True
res = fn(body, progress=lambda d, t, m: None)
p = res["params"]
fee, slip = p["feePct"] / 100, p["slipPct"] / 100
trades = res["trades"]
print(f"매매 {len(trades)}개 · 백테스트 {(time.time() - t0) / 60:.1f}분", flush=True)


def minutes(m, a, b):
    """a~b (KST, 봉 시작 시각) 1분봉, 오래된 것부터"""
    out, to = {}, (b + timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S")
    for _ in range(40):
        raw = scanner._get("/candles/minutes/1", {"market": m, "count": 200, "to": to}) or []
        for x in raw:
            ts = datetime.fromisoformat(x["candle_date_time_kst"][:19])
            out[ts] = dict(o=float(x["opening_price"]), h=float(x["high_price"]), l=float(x["low_price"]), c=float(x["trade_price"]))
        if len(raw) < 200:
            break
        old = min(datetime.fromisoformat(x["candle_date_time_kst"][:19]) for x in raw)
        if old <= a:
            break
        to = old.strftime("%Y-%m-%d %H:%M:%S")
    return [(k, out[k]) for k in sorted(out) if a <= k <= b]


CACHE = {}


def sim(step, lock_hourly=False, la=7, lp=3, conf=1):
    rows, miss = [], 0
    for n, t in enumerate(trades):
        e = float(t["entry"])
        k = datetime.fromisoformat(str(t["entryTime"])[:19])
        j = datetime.fromisoformat(str(t["exitTime"])[:19])
        why0 = t["why"]
        key = (t["market"], str(t["entryTime"]), str(t["exitTime"]))
        if key not in CACHE:
            try:
                CACHE[key] = minutes(t["market"], k, j + timedelta(hours=1, minutes=5))
            except Exception:
                CACHE[key] = []
        ms = CACHE[key]
        if len(ms) < 30:
            miss += 1
            rows.append((t, t["won"], why0, "1분봉 없음"))
            continue
        st = next((i for i, (_, b) in enumerate(ms) if b["l"] <= e * 1.000001), 0)
        peak, ex, why, below = e, None, None, 0
        for i in range(st, len(ms)):
            ts, b = ms[i]
            if ts >= j + timedelta(hours=1) and why0 not in ("손절", "+3% 지키기", "익절"):
                ex, why = float(t["exit"]), why0
                break
            line = e * (1 + lp / 100) if peak >= e * (1 + la / 100) else e * 0.95
            if ts.minute == 3 and ts - timedelta(minutes=3) > k:
                h0 = ts.replace(minute=0) - timedelta(hours=1)
                lows = [bb["l"] for tt, bb in ms[st:i] if h0 <= tt < h0 + timedelta(hours=1)]
                if lows and min(lows) <= line:
                    ex, why = b["c"] * (1 - slip), "매시 확인 정리"
                    break
            if b["h"] >= e * 1.15:
                ex, why = e * 1.15, "익절"
                break
            chk = step == 1 or ts.minute % step == 3 % step
            below = below + 1 if (b["c"] <= line and line > e) else 0
            if chk and b["c"] <= line and i > st and not (lock_hourly and line > e) and (line <= e or below >= conf):
                ex, why = b["c"] * (1 - slip), ("+3% 지키기" if line > e else "손절") + f" ({step}분)"
                break
            peak = max(peak, b["h"]) if step == 1 or chk else max(peak, b["c"] if False else b["h"])
        if ex is None:
            ex, why = float(t["exit"]), why0
        pct = (ex * (1 - fee) / (e * (1 + fee)) - 1) * 100
        rows.append((t, t.get("amount", p["invest"]) * pct / 100, why, ""))
    return rows, miss


def dd(ws):
    eq = mx = low = 0.0
    for w in ws:
        eq += w
        mx = max(mx, eq)
        low = min(low, eq - mx)
    return low


pf = lambda ws: sum(w for w in ws if w > 0) / max(1e-9, -sum(w for w in ws if w < 0))
order = sorted(range(len(trades)), key=lambda i: str(trades[i]["exitTime"]))
A = [trades[i]["won"] for i in order]
line = lambda nm, ws: (f"{nm}: {sum(ws):+,.0f}원 · 승률 {sum(w > 0 for w in ws) / len(ws) * 100:.0f}% · "
                       f"최대 손실 구간 {dd(ws):,.0f} · 번돈/잃은돈 {pf(ws):.2f} · 가장 크게 잃은 1번 {min(ws):,.0f}")
out = [line("1시간봉 백테스트 (손절선 그 가격)", A)]
ALL = res["allTrades"]
for vi, (nm, lk) in enumerate(LOCKS):
    trades = ALL[vi]
    order = sorted(range(len(trades)), key=lambda i: str(trades[i]["exitTime"]))
    la, lp = lk if lk else (999, 0)
    rows, miss = sim(1, la=la, lp=lp)
    ws = [rows[i][1] for i in order]
    hw = [trades[i]["won"] for i in order]
    half = len(ws) // 2
    out.append(line(nm, ws) + f" · 앞 {sum(ws[:half]):+,.0f} / 뒤 {sum(ws[half:]):+,.0f} · 익절 {sum(r[2] == '익절' for r in rows)}번 · 매매 {len(ws)}"
               + f" (1시간봉으로는 {sum(hw):+,.0f})" + (f" · 1분봉 없음 {miss}" if miss else ""))
    print(out[-1], flush=True)
txt = f"[빗썸] 🧪 1분 확인 +3% 지키기 선 비교 (급등주 최종본 1년 · 매매 {len(trades)}개 · 한 번 {p['invest']:,.0f}원)\n\n" + "\n\n".join(out)
print("===== 결과 =====\n" + txt)
tok, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
if tok and chat:
    requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", data=dict(chat_id=chat, text=txt), timeout=10)
