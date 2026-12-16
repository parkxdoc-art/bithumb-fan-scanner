"""모의매수: 폰에 저장된 가상 매매들을 실제 1시간봉으로 따라가며 지금 상태를 계산.

서버는 아무것도 저장하지 않음 (무료 서버는 잠들거나 재배포되면 파일이 지워짐).
매매 목록은 폰 브라우저에 저장되고, '상태 업데이트'를 누를 때마다 서버가 다시 계산해서 돌려줌.

kind="pump" (급등주 최종 규칙)
  지정가 = 신호봉 종가 × (1 + 여유%), 3시간 안에 안 사지면 취소
  익절 +15% · 손절 -5% · 12시간 안에 +3% 못 가면 정리(밤이면 아침에) · 3일 지나면 정리
  · 비트코인 24시간 -2% 이하로 빠지면 정리 (손절필요 C, 1년 백테스트 앞·뒤 모두 좋아짐)
kind="day" (단타 최종본)
  신호봉 고가를 2봉 안에 넘으면 고가×(1+여유%) 지정가 (갭으로 시가가 그 아래면 바로 체결),
  못 넘거나 3봉 안에 안 내려오면 취소. 손절 = 검색 때 손절가, 목표 = 매수가 + (매수가-손절)×손익비, 최대 16봉
"""
from datetime import datetime, timedelta

import daytrade as dt
import macro
import swing

FEE, SLIP = 0.0004, 0.0005


def _idx(cs, t):
    t = str(t)[:19]
    for k, x in enumerate(cs):
        if x["t"][:19] == t:
            return k
    return None


def _result(tr, entry, ex, why, k, j, cs, amount):
    net = (ex * (1 - FEE) - entry * (1 + FEE)) / (entry * (1 + FEE))
    return dict(id=tr.get("id"), status=why, fill=entry, fillTime=cs[k]["t"], exit=ex,
                exitTime=cs[j]["t"] if j is not None else None,
                pct=net * 100, won=amount * net, last=cs[-1]["c"], lastTime=cs[-1]["t"])


def _open(tr, entry, k, cs, amount, peak, extra=""):
    net = (cs[-1]["c"] * (1 - FEE) - entry * (1 + FEE)) / (entry * (1 + FEE))
    return dict(id=tr.get("id"), status="보유중", fill=entry, fillTime=cs[k]["t"], exit=None, exitTime=None,
                pct=net * 100, won=amount * net, last=cs[-1]["c"], lastTime=cs[-1]["t"],
                peakPct=(peak / entry - 1) * 100, note=extra)


def _pump(tr, cs, i, btc24=lambda ts: None):
    amount = float(tr.get("amount") or 500000)
    lim = float(tr["limit"])
    wait = int(tr.get("wait", 3))
    k = next((j for j in range(i + 1, min(i + 1 + wait, len(cs))) if cs[j]["l"] <= lim), None)
    if k is None:
        if len(cs) - 1 >= i + wait:
            return dict(id=tr.get("id"), status="미체결 취소", last=cs[-1]["c"], lastTime=cs[-1]["t"])
        return dict(id=tr.get("id"), status="주문 대기", last=cs[-1]["c"], lastTime=cs[-1]["t"])
    entry = min(cs[k]["o"], lim)
    stop = entry * (1 - float(tr.get("stopPct", 5)) / 100)
    tgt = entry * (1 + float(tr.get("tgtPct", 15)) / 100)
    chk_h, chk_p, max_h = int(tr.get("chkH", 12)), float(tr.get("chkPct", 3)), int(tr.get("maxH", 72))
    peak = entry
    last = min(k + max_h, len(cs) - 1)
    for j in range(k, last + 1):
        b = cs[j]
        if b["l"] <= stop:
            return _result(tr, entry, (min(b["o"], stop) if j > k else stop) * (1 - SLIP), "손절", k, j, cs, amount)
        if b["h"] >= tgt:
            return _result(tr, entry, tgt, "익절", k, j, cs, amount)
        peak = max(peak, b["h"])
        awake = 6 <= (b["ts"] + timedelta(hours=1)).hour < 23
        if j - k + 1 >= chk_h and awake and peak < entry * (1 + chk_p / 100):
            return _result(tr, entry, b["c"] * (1 - SLIP), "힘없어 정리", k, j, cs, amount)
        # 손절필요 C (1년 백테스트로 채택): 비트코인 24시간 -2% 이하로 빠지면 정리
        bc = btc24(b["ts"])
        if j > k and awake and bc is not None and bc <= -2:
            return _result(tr, entry, b["c"] * (1 - SLIP), "손절필요(비트코인 급락)", k, j, cs, amount)
        # 빗썸: 미국 큰 지표(CPI·고용·FOMC) 발표 1시간 전에 들고 있으면 정리 (12/16 백테스트 지표 C 채택)
        if not dt.scanner.UPBIT and macro.close_bar(b["ts"] + timedelta(hours=1)):
            return _result(tr, entry, b["c"] * (1 - SLIP), "지표 발표 전 정리", k, j, cs, amount)
    if k + max_h <= len(cs) - 1:
        return _result(tr, entry, cs[k + max_h]["c"] * (1 - SLIP), "3일 정리", k, k + max_h, cs, amount)
    held = len(cs) - k
    note = f"{held}시간째 · 익절 {tgt:.6g} · 손절 {stop:.6g}"
    if held < chk_h:
        note += f" · {chk_h - held}시간 안에 {entry * (1 + chk_p / 100):.6g} 못 넘으면 정리"
    if not dt.scanner.UPBIT:
        nx = next(((k2, e) for k2, e in macro.EVENTS if cs[-1]["ts"] + timedelta(hours=1) < e <= cs[-1]["ts"] + timedelta(hours=25)), None)
        if nx:
            note += f" · ⚠️ {macro.label(*nx)} 발표 → {nx[1] - timedelta(hours=1):%H}시쯤 정리 예정"
    return _open(tr, entry, k, cs, amount, peak, note)


def _day(tr, cs, i):
    amount = float(tr.get("amount") or 500000)
    trig = float(tr["trigger"])
    buf = float(tr.get("buf", 0.5))
    lim = trig * (1 + buf / 100)
    tb, wait = int(tr.get("triggerBars", 2)), int(tr.get("wait", 3))
    k, entry = None, None
    pending = True
    for e in range(i + 1, min(i + 1 + tb, len(cs))):
        if cs[e]["h"] > trig:
            if buf > 0 and cs[e]["o"] <= lim:
                k, entry = e, max(trig, cs[e]["o"])
            else:
                for q in range(e + 1, min(e + 1 + wait, len(cs))):
                    if cs[q]["l"] < lim:
                        k, entry = q, min(lim, cs[q]["o"])
                        break
                pending = len(cs) - 1 < e + wait
            break
    else:
        pending = len(cs) - 1 < i + tb
    if k is None:
        return dict(id=tr.get("id"), status="주문 대기" if pending else "미체결 취소",
                    last=cs[-1]["c"], lastTime=cs[-1]["t"])
    stop = float(tr["stop"])
    risk = entry - stop
    if risk <= 0:
        return dict(id=tr.get("id"), status="손절가 오류(매수 안 함)", last=cs[-1]["c"], lastTime=cs[-1]["t"])
    tgt = entry + risk * float(tr.get("rr", 1.5))
    max_b = int(tr.get("maxBars", 16))
    peak = entry
    for j in range(k, min(k + max_b, len(cs))):
        b = cs[j]
        if b["l"] <= stop:
            return _result(tr, entry, min(stop, b["o"]) * (1 - SLIP), "손절", k, j, cs, amount)
        if b["h"] >= tgt:
            return _result(tr, entry, max(tgt, b["o"]), "익절", k, j, cs, amount)
        peak = max(peak, b["h"])
    if k + max_b <= len(cs):
        j = k + max_b - 1
        return _result(tr, entry, cs[j]["c"] * (1 - SLIP), "시간청산", k, j, cs, amount)
    return _open(tr, entry, k, cs, amount, peak,
                 f"{len(cs) - k}/{max_b}시간 · 목표 {tgt:.6g} · 손절 {stop:.6g}")


def check(trades):
    """trades: 폰에 저장된 매매 목록 → 매매마다 지금 상태"""
    out, cache = [], {}
    now = datetime.now(dt.scanner.KST).replace(tzinfo=None)
    btc24 = lambda ts: None
    if any(t.get("kind") == "pump" for t in trades):
        try:
            oldest = min(datetime.fromisoformat(str(t["signalTime"])[:19]) for t in trades if t.get("kind") == "pump")
            hrs = int((now - oldest).total_seconds() // 3600) + 40
            bs = dt.fetch("KRW-BTC", 60, min(max(hrs, 60), 24 * 21))
            ch = {bs[k]["ts"]: (bs[k]["c"] / bs[k - 24]["c"] - 1) * 100 for k in range(24, len(bs))}
            btc24 = ch.get
        except Exception:
            pass
    scache = {}
    for tr in trades[:150]:
        if tr.get("kind") == "swing":
            try:
                out.append(swing.paper_one(tr, scache))
            except Exception as e:
                out.append(dict(id=tr.get("id"), status="오류", error=str(e)[:100]))
            continue
        try:
            m = tr["market"]
            st = datetime.fromisoformat(str(tr["signalTime"])[:19])
            hours = int((now - st).total_seconds() // 3600) + 6
            if hours > 24 * 20:
                out.append(dict(id=tr.get("id"), status="기간 지남(20일↑)"))
                continue
            key = (m, max(30, hours))
            if m not in cache or len(cache[m]) < hours:
                cache[m] = dt.fetch(m, 60, max(30, hours))
            cs = cache[m]
            i = _idx(cs, tr["signalTime"])
            if i is None:
                out.append(dict(id=tr.get("id"), status="신호봉을 못 찾음"))
                continue
            out.append(_pump(tr, cs, i, btc24) if tr.get("kind") == "pump" else _day(tr, cs, i))
        except Exception as e:
            out.append(dict(id=tr.get("id"), status="오류", error=str(e)[:100]))
    return dict(time=dt.scanner.now_kst(), results=out)
