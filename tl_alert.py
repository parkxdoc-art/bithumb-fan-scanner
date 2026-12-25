"""📐 추세선 돌파 알림 (12/24 엉아 아이디어 · 알림 + 모의 기록만, 실제 주문 안 함)

백테스트로 고른 규칙 (편향 뺀 2년 4시간봉: 업비트 82번 +69만 · 빗썸 60번 +55만, 앞·뒤 1년 모두 +, 큰 수익 5번 빼도 +)
- 4시간봉 '꼬리(고가)' 기준 하락 추세선: 최근 180봉(30일) 안 최고점 A에서, 그 뒤 고가를 하나도 안 넘는 가장 완만한 선
  (내려가는 선 · A와 닿는 고점 B 사이 6봉↑ · A는 12봉 전보다 앞)
- 그 선에 고가가 1% 안까지 닿은 횟수 5번↑ (3봉 이상 떨어진 것만 셈 · A 포함)
- 4시간봉 종가가 선 위로 마감 = 돌파 · 그 봉 거래량이 20봉 평균 2배↑ · 비트코인 4시간봉 종가가 50 EMA 위 · 24시간(6봉) 거래대금 30억↑
- 👀 돌파 뒤 12봉(2일) 안에 저가가 선 +1% 안까지 내려왔다가 종가는 선 위 마감 → 🟢 다음 봉 시가 진입
  그 전에 종가가 선 -1% 아래로 마감하면 가짜 돌파 → 취소
- 손절 진입가 -3% · 익절 +6% (손절 폭 2배) · 60봉(10일) 지나면 종가 정리 · 비용 0.25%

live(st, msgs) — alerts.py가 매시 부름. 새 4시간봉이 마감된 뒤에만 검사 (봉은 마감된 것만 씀)
process(...) — 한 코인의 새로 마감된 봉들을 순서대로 처리 (tools/tl_replay.py가 과거 2년에 그대로 돌려 백테스트와 맞는지 확인)
"""
from datetime import datetime

import daytrade as dt

L, W = 3, 180
TOUCH, VOLX, MINVAL = 5, 2.0, 3e9
STOP, TP, HOLD, WAITB = 3.0, 6.0, 60, 12
COST = 0.25
BARS = 260


def ema(x, n):
    k, out, e = 2 / (n + 1), [], None
    for v in x:
        e = v if e is None else e + k * (v - e)
        out.append(e)
    return out


def btc_up_map(btc):
    bc = [x["c"] for x in btc]
    be = ema(bc, 50)
    return {x["t"]: bc[i] > be[i] for i, x in enumerate(btc) if i >= 50}


def _detect(cs, i):
    """i번째 봉이 추세선 돌파(터치 3번↑)면 선 정보, 아니면 None — 백테스트(tools/tl_bt.py)와 같은 계산"""
    if i < W + 1:
        return None
    h, c, v = [x["h"] for x in cs], [x["c"] for x in cs], [x["v"] for x in cs]
    if sum(c[k] * v[k] for k in range(i - 5, i + 1)) < MINVAL:
        return None
    sh = h
    a = max(range(i - W, i - L), key=lambda k: sh[k])
    if a > i - 12 or sh[a] != max(sh[max(0, a - L):a + L + 1]):
        return None
    s, b = max(((sh[j] - sh[a]) / (j - a), j) for j in range(a + 1, i))
    if s >= 0 or b - a < 6:
        return None
    line = sh[a] + s * (i - a)
    if c[i] <= line:
        return None
    tch, lastt = 0, -99
    for j in range(a, i):
        if sh[j] >= (sh[a] + s * (j - a)) * 0.99 and j - lastt >= 3:
            tch += 1
            lastt = j
    if tch < 3:
        return None
    vr = v[i] / (sum(v[i - 20:i]) / 20 or 1)
    return dict(ta=cs[a]["t"], sha=sh[a], s=s, tch=tch, vr=vr, line=line)


def _line(w, idx, k):
    return w["sha"] + w["s"] * (k - idx[w["ta"]])


def _pos_eval(p, cs, idx, n):
    """진입 신호 봉(tj) 다음 봉 시가에 샀다고 보고 n번째 봉까지 결과 — 백테스트와 같은 순서(손절 먼저)"""
    kj = idx.get(p["tj"])
    if kj is None or kj + 1 > n:
        return None, None
    e = cs[kj + 1]["o"]
    stop, tp = e * (1 - STOP / 100), e * (1 + TP / 100)
    for jj in range(kj + 1, min(n, kj + HOLD) + 1):
        x = cs[jj]
        if x["l"] <= stop:
            return e, dict(exit=min(x["o"], stop) if jj > kj + 1 else stop, why="손절", t=x["t"])
        if x["h"] >= tp:
            return e, dict(exit=max(x["o"], tp) if jj > kj + 1 else tp, why="익절", t=x["t"])
    if n >= kj + HOLD:
        return e, dict(exit=cs[kj + HOLD]["c"], why="10일 정리", t=cs[kj + HOLD]["t"])
    return e, None


def fmt(v):
    v = float(v)
    if v >= 100:
        return f"{v:,.0f}"
    if v >= 1:
        return f"{v:,.2f}".rstrip("0").rstrip(".")
    return f"{v:.6g}"


def process(tl, m, name, cs, btcup, msgs, gate=None, link=None, done=None, maxback=None):
    """한 코인: 지난번 뒤로 새로 마감된 봉마다 ① 감시 중인 돌파 확인 ② 모의 보유 결과 ③ 새 돌파 찾기"""
    idx = {x["t"]: k for k, x in enumerate(cs)}
    nm = link or name
    last = tl.setdefault("last", {}).get(m)
    start = (idx[last] + 1) if last in idx else len(cs) - 1     # 처음 보는 코인은 마지막 봉만
    if maxback:
        start = max(start, len(cs) - maxback)                   # 오래 못 본 코인은 지난 신호를 늦게 보내지 않게 최근 봉만
    for k in range(max(start, 0), len(cs)):
        t = cs[k]["t"]
        # ① 돌파 감시
        keepw = []
        for w in tl.get("watch", []):
            if w["m"] != m:
                keepw.append(w)
                continue
            ki = idx.get(w["ti"])
            if ki is None or w["ta"] not in idx:
                continue                    # 봉 기록이 끊김 → 조용히 지움
            if k <= ki:
                keepw.append(w)
                continue
            ln = _line(w, idx, k)
            x = cs[k]
            if x["c"] < ln * 0.99:
                msgs.append(f"📐 추세선 · {nm}\n❌ 가짜 돌파 — 종가 {fmt(x['c'])}원이 선({fmt(ln)}원) -1% 아래로 마감해서 감시 끝 (오류 아님)")
            elif x["l"] <= ln * 1.01 and x["c"] >= ln:
                tl.setdefault("pos", []).append(dict(m=m, name=name, tj=t, ti=w["ti"], tch=w["tch"]))
                msgs.append(f"📐 <b>추세선 진입 신호 · {nm}</b>\n🟢 선({fmt(ln)}원)까지 눌렸다가 위로 마감 ({t[5:16].replace('T', ' ')} 4시간봉)\n"
                            f"· 지금 시장가로 사면 돼요 (기준 {fmt(x['c'])}원)\n"
                            f"· 손절 <b>산 값 -3%</b> · 익절 <b>산 값 +6%</b> · 10일 지나면 정리\n"
                            f"· 터치 {w['tch']}번 · 돌파 거래량 {w['vr']:.1f}배\n"
                            f"(알림 시험 중 · 봇은 안 사요 · 직접 사면 빗썸/업비트 앱 예약 매도로 손절·익절을 걸어 두세요)")
            elif k >= ki + WAITB:
                msgs.append(f"📐 추세선 · {nm}\n⌛ 돌파 뒤 2일 동안 선까지 안 눌려서 감시 끝 (오류 아님)")
            else:
                keepw.append(w)
        tl["watch"] = keepw
        # ② 모의 보유
        keepp = []
        for p in tl.get("pos", []):
            if p["m"] != m:
                keepp.append(p)
                continue
            if p["tj"] not in idx:
                continue
            e, out = _pos_eval(p, cs, idx, k)
            if e is not None and not p.get("e"):
                p["e"] = e
                if not out:
                    msgs.append(f"📐 추세선 모의 · {nm}\n✅ 모의 진입 {fmt(e)}원 · 손절 {fmt(e * (1 - STOP / 100))}원 · 익절 {fmt(e * (1 + TP / 100))}원")
            if out:
                pct = (out["exit"] / e - 1) * 100 - COST
                ic = {"익절": "🎯", "손절": "🛑"}.get(out["why"], "⏰")
                msgs.append(f"📐 추세선 모의 · {nm}\n{ic} {out['why']} — 산 값 {fmt(e)}원 → 판 값 {fmt(out['exit'])}원 · "
                            f"<b>{pct:+.2f}%</b> (100만 원이면 {pct * 1e4:+,.0f}원)")
                if done is not None:
                    done.append(dict(m=m, t=p["ti"], tj=p["tj"], pct=pct, why=out["why"], tch=p.get("tch")))
                rec = tl.setdefault("rec", [])
                rec.append(dict(m=m, name=name, tj=p["tj"], pct=round(pct, 2), why=out["why"]))
                tl["rec"] = rec[-200:]
                continue
            keepp.append(p)
        tl["pos"] = keepp
        # ③ 새 돌파
        busy_t = tl.setdefault("busy", {}).get(m)
        if busy_t and busy_t in idx and k <= idx[busy_t] + 6:
            continue
        if gate and not gate(t, m):
            continue
        d = _detect(cs, k)
        if not d:
            continue
        tl["busy"][m] = t                                  # 백테스트처럼 돌파(터치 3번↑) 뒤 6봉은 새 돌파 안 봄
        if d["tch"] >= TOUCH and d["vr"] >= VOLX and btcup.get(t):
            tl.setdefault("watch", []).append(dict(m=m, name=name, ti=t, ta=d["ta"], sha=d["sha"], s=d["s"], tch=d["tch"], vr=round(d["vr"], 2)))
            tl["nWatch"] = tl.get("nWatch", 0) + 1
            msgs.append(f"📐 추세선 · {nm}\n👀 하락 추세선 돌파 마감 ({t[5:16].replace('T', ' ')} 4시간봉) · 터치 {d['tch']}번 · 거래량 {d['vr']:.1f}배\n"
                        f"· 선 가격 {fmt(d['line'])}원 · 종가 {fmt(cs[k]['c'])}원\n"
                        f"· 2일 안에 선 근처(+1%)까지 눌렸다 선 위로 마감하면 🟢 진입 신호를 보낼게요 (아직 사지 마세요)")
    if cs:
        tl["last"][m] = cs[-1]["t"]


def live(st, msgs, link=lambda m, name: name):
    """새 4시간봉이 마감됐을 때만 검사 · 결과는 st['tlday']에 하루 통계로 남김 (🌙 요약에 표시)"""
    tl = st.setdefault("tl", {})
    btc = dt.fetch("KRW-BTC", 240, 300)
    if len(btc) < 100:
        raise RuntimeError("비트코인 4시간봉을 못 받음")
    bt_last = btc[-1]["t"]
    if tl.get("bar") == bt_last:
        return
    btcup = btc_up_map(btc)
    pool, names, _ = dt._pool(dict(minValue=MINVAL, topN=60), lambda *a: None)
    want = set(pool) | {w["m"] for w in tl.get("watch", [])} | {p["m"] for p in tl.get("pos", [])}
    ok = fail = 0
    for m in sorted(want):
        try:
            cs = dt.fetch(m, 240, BARS)
            if len(cs) < W + 30:
                continue
            if m not in pool:                         # 거래대금 순위에서 빠진 코인은 감시·보유만 이어서 확인 (새 돌파는 안 봄)
                process(tl, m, names.get(m, m), cs, btcup, msgs, gate=lambda t, mm: False, link=link(m, names.get(m, m)), maxback=3)
            else:
                process(tl, m, names.get(m, m), cs, btcup, msgs, link=link(m, names.get(m, m)), maxback=3)
            ok += 1
        except Exception as e:
            fail += 1
            print("추세선", m, type(e).__name__, str(e)[:80])
    tl["bar"] = bt_last
    today = datetime.now(dt.scanner.KST).strftime("%Y-%m-%d")
    D = st.get("tlday") or {}
    if D.get("date") != today:
        D = dict(date=today, scans=0, watch=0, sig=0, fail=0, btcOff=0)
    D["scans"] += 1
    D["fail"] += fail
    D["btcOff"] += 0 if btcup.get(bt_last) else 1
    D["watch"] += sum("👀 하락 추세선" in x for x in msgs)
    D["sig"] += sum("추세선 진입 신호" in x for x in msgs)
    st["tlday"] = D
    print(f"추세선 검사 ({bt_last} 4시간봉): 코인 {ok}개 · 실패 {fail} · 비트 4시간 50EMA {'위' if btcup.get(bt_last) else '아래(돌파 신호 안 냄)'} · "
          f"감시 중 {len(tl.get('watch', []))} · 모의 보유 {len(tl.get('pos', []))}")
