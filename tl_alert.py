"""📐 추세선 돌파 알림 (12/24 엉아 아이디어 · 알림 + 모의 기록만, 실제 주문 안 함)

12/25 지금 쓰는 규칙 (빗썸만 · 업비트는 쉼) = LIVE: 거래대금 10억↑ · 터치 4번↑ · 하락 깊이 -15% 이내 · 손절 -3% · 익절 +10%
  · +5% 찍으면 그 뒤엔 +2% 아래로 오면 정리(지키기) · 모의 8칸 → 빗썸 2년 74번 · 승률 62% · +177만 · 앞 +106만 / 뒤 +71만 · 최대 낙폭 -18만
  (처음 16시 전 규칙: 익절 +6%·지키기 없음 → 승률 57% · +120만)
  빗썸 2년: 74번 · 승률 57% · +120만 (한 번 100만) · 앞 1년 +75만 / 뒤 1년 +45만 · 최대 낙폭 -17만 · 동시에 최대 8개
  급등주와 같은 코인을 같이 든 적 0번 (12/25 확인)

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
DEPTH = None          # 하락 깊이 하한 (%) · None이면 안 봄 (시험 도구용 기본)
LOCK = None          # (찍는 %, 지키는 %) · None이면 안 씀 (시험 도구용 기본)
LIVE = dict(minval=1e9, touch=4, depth=-15.0, slots=8, tp=10.0, lock=(5.0, 2.0))   # 12/25 16시: 익절 +10% · +5% 찍으면 +2% 지키기
DATA_BRANCH = "tl-data"


def use_live():
    """알림·스캐너가 쓰는 지금 규칙으로 맞춤"""
    global MINVAL, TOUCH, DEPTH, TP, LOCK
    MINVAL, TOUCH, DEPTH, TP, LOCK = LIVE["minval"], LIVE["touch"], LIVE["depth"], LIVE["tp"], LIVE["lock"]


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
    depth = (min(x["l"] for x in cs[a:i + 1]) / sh[a] - 1) * 100
    return dict(ta=cs[a]["t"], sha=sh[a], s=s, tch=tch, vr=vr, line=line, depth=depth)


def _line(w, idx, k):
    return w["sha"] + w["s"] * (k - idx[w["ta"]])


def _pos_eval(p, cs, idx, n):
    """진입 신호 봉(tj) 다음 봉 시가에 샀다고 보고 n번째 봉까지 결과 — 백테스트와 같은 순서
    봉마다 ① 손절선(지키기 켜졌으면 +2%선) 먼저 ② 익절 ③ 이 봉 고가가 +5% 찍었으면 다음 봉부터 지키기
    → (산 값, 끝난 결과 또는 None, 지키기 켜짐)"""
    kj = idx.get(p["tj"])
    if kj is None or kj + 1 > n:
        return None, None, False
    e = cs[kj + 1]["o"]
    stop, tp, armed = e * (1 - STOP / 100), e * (1 + TP / 100), False
    for jj in range(kj + 1, min(n, kj + HOLD) + 1):
        x = cs[jj]
        if x["l"] <= stop:
            return e, dict(exit=min(x["o"], stop) if jj > kj + 1 else stop, why="지키기" if armed else "손절", t=x["t"]), armed
        if x["h"] >= tp:
            return e, dict(exit=max(x["o"], tp) if jj > kj + 1 else tp, why="익절", t=x["t"]), armed
        if LOCK and not armed and x["h"] >= e * (1 + LOCK[0] / 100):
            armed, stop = True, max(stop, e * (1 + LOCK[1] / 100))
    if n >= kj + HOLD:
        return e, dict(exit=cs[kj + HOLD]["c"], why="10일 정리", t=cs[kj + HOLD]["t"]), armed
    return e, None, armed


def fmt(v):
    v = float(v)
    if v >= 100:
        return f"{v:,.0f}"
    if v >= 1:
        return f"{v:,.2f}".rstrip("0").rstrip(".")
    return f"{v:.6g}"


def process(tl, m, name, cs, btcup, msgs, gate=None, link=None, done=None, maxback=None, slots=None):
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
                tl.setdefault("sig", []).append(dict(m=m, name=name, tj=t, ref=x["c"]))     # 12/26 실전 자동매매용 (모의 칸과 상관없이)
                tl["sig"] = tl["sig"][-50:]
                held = len(tl.get("pos", []))
                full = slots and held >= slots
                if not full:
                    tl.setdefault("pos", []).append(dict(m=m, name=name, tj=t, ti=w["ti"], tch=w["tch"]))
                msgs.append((f"📐 모의 {slots}칸이 꽉 차서 이번 건 모의 기록은 안 해요 (신호는 맞음)\n" if full else "")
                            + f"📐 <b>추세선 진입 신호 · {nm}</b>\n🟢 선({fmt(ln)}원)까지 눌렸다가 위로 마감 ({t[5:16].replace('T', ' ')} 4시간봉)\n"
                            + f"· 지금 시장가로 사면 돼요 (기준 {fmt(x['c'])}원)\n"
                            + f"· 손절 <b>산 값 -{STOP:g}%</b> ({fmt(x['c'] * (1 - STOP / 100))}원쯤) · 익절 <b>산 값 +{TP:g}%</b> ({fmt(x['c'] * (1 + TP / 100))}원쯤) · 10일 지나면 정리\n"
                            + (f"· 🔒 <b>+{LOCK[0]:g}% 찍으면</b> 그 뒤엔 <b>+{LOCK[1]:g}% 아래로 오면 정리</b> (알림 보내 드려요)\n" if LOCK else "")
                            + f"· 터치 {w['tch']}번 · 돌파 거래량 {w['vr']:.1f}배" + (f" · 하락 깊이 {w['depth']}%" if w.get("depth") is not None else "") + "\n"
                            + (f"· 모의 보유 {held + (0 if full else 1)}/{slots}칸\n" if slots else "")
                            + "(🤖 빗썸 추세선 자동매매가 칸이 있으면 10만 원어치 바로 사고 손절·익절까지 관리해요 · 결과는 아래 메시지로)")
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
            e, out, armed = _pos_eval(p, cs, idx, k)
            if e is not None and not p.get("e"):
                p["e"] = e
                if not out:
                    msgs.append(f"📐 추세선 모의 · {nm}\n✅ 모의 진입 {fmt(e)}원 · 손절 {fmt(e * (1 - STOP / 100))}원 · 익절 {fmt(e * (1 + TP / 100))}원"
                                + (f" · +{LOCK[0]:g}%({fmt(e * (1 + LOCK[0] / 100))}원) 찍으면 +{LOCK[1]:g}%({fmt(e * (1 + LOCK[1] / 100))}원) 지키기" if LOCK else ""))
            if armed and not out and not p.get("armed"):
                p["armed"] = True
                msgs.append(f"📐 추세선 모의 · {nm}\n🔒 +{LOCK[0]:g}% 찍었어요 → 이제 <b>+{LOCK[1]:g}%({fmt(e * (1 + LOCK[1] / 100))}원) 아래로 오면 정리</b>"
                            f" (직접 샀다면 손절 예약을 {fmt(e * (1 + LOCK[1] / 100))}원으로 올려 두세요) · 익절 {fmt(e * (1 + TP / 100))}원은 그대로")
            if out:
                pct = (out["exit"] / e - 1) * 100 - COST
                ic = {"익절": "🎯", "손절": "🛑", "지키기": "🔒"}.get(out["why"], "⏰")
                msgs.append(f"📐 추세선 모의 · {nm}\n{ic} {out['why']} — 산 값 {fmt(e)}원 → 판 값 {fmt(out['exit'])}원 · "
                            f"<b>{pct:+.2f}%</b> (100만 원이면 {pct * 1e4:+,.0f}원)")
                if done is not None:
                    done.append(dict(m=m, t=p["ti"], tj=p["tj"], pct=pct, why=out["why"], tch=p.get("tch"), tx=out["t"]))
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
        if d["tch"] >= TOUCH and d["vr"] >= VOLX and btcup.get(t) and (DEPTH is None or d["depth"] > DEPTH):
            tl.setdefault("watch", []).append(dict(m=m, name=name, ti=t, ta=d["ta"], sha=d["sha"], s=d["s"], tch=d["tch"], vr=round(d["vr"], 2),
                                                   depth=round(d["depth"], 1)))
            tl["nWatch"] = tl.get("nWatch", 0) + 1
            msgs.append(f"📐 추세선 · {nm}\n👀 하락 추세선 돌파 마감 ({t[5:16].replace('T', ' ')} 4시간봉) · 터치 {d['tch']}번 · 거래량 {d['vr']:.1f}배\n"
                        f"· 선 가격 {fmt(d['line'])}원 · 종가 {fmt(cs[k]['c'])}원 · 하락 깊이 {d['depth']:.1f}%\n"
                        f"· 2일 안에 선 근처(+1%)까지 눌렸다 선 위로 마감하면 🟢 진입 신호를 보낼게요 (아직 사지 마세요)")
    if cs:
        tl["last"][m] = cs[-1]["t"]


def _bars_iso(t):
    return t[5:16].replace("T", " ")


def pull_data():
    """봇 기록(감시·모의 보유·결과) — 공개 브랜치에서 (스캐너·백업 복구용)"""
    import requests
    ex = dt.scanner.EXCHANGE
    try:
        r = requests.get(f"https://raw.githubusercontent.com/parkxdoc-art/bithumb-fan-scanner/{DATA_BRANCH}/tl_{ex}.json", timeout=10)
        return r.json() if r.status_code == 200 else {}
    except Exception:
        return {}


def push_data(st):
    """바뀌었을 때만 tl-data 브랜치에 올림 (모의 기록이라 잠그지 않음 · 실패해도 알림과 상관없음)"""
    import hashlib
    import json
    import os
    import shutil
    import tempfile
    import live_record as Lr
    if not os.environ.get("GH_TOKEN"):
        return
    body = dict(savedAt=datetime.now(dt.scanner.KST).strftime("%Y-%m-%d %H:%M"), tl=st.get("tl") or {}, tlday=st.get("tlday") or {}, rule=LIVE)
    fp = hashlib.sha256(json.dumps([body["tl"], body["tlday"]], sort_keys=True, default=str).encode()).hexdigest()[:16]
    if fp == st.get("tlFp"):
        return
    work = tempfile.mkdtemp(prefix="tld-")
    try:
        fn = f"tl_{dt.scanner.EXCHANGE}.json"
        Lr._git(["init", "-q"], work)
        Lr._git(["fetch", "-q", "--depth=1", Lr._remote(), DATA_BRANCH], work)
        Lr._git(["checkout", "-q", "--orphan", "tmp"], work)
        with open(os.path.join(work, fn), "w") as fh:
            json.dump(body, fh, ensure_ascii=False)
        Lr._git(["add", fn], work)
        Lr._git(["-c", "user.name=tl-record", "-c", "user.email=tl-record@users.noreply.github.com", "commit", "-q", "-m", "추세선 모의 기록"], work)
        if Lr._git(["push", "-q", "-f", Lr._remote(), f"HEAD:refs/heads/{DATA_BRANCH}"], work).returncode == 0:
            st["tlFp"] = fp
    except Exception as e:
        print("추세선 기록 올리기 실패", type(e).__name__)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def live(st, msgs, link=lambda m, name: name):
    """새 4시간봉이 마감됐을 때만 검사 · 결과는 st['tlday']에 하루 통계로 남김 (🌙 요약에 표시) · 빗썸만"""
    if dt.scanner.UPBIT:
        return
    use_live()
    tl = st.setdefault("tl", {})
    if not tl.get("bar"):                                  # 기록(캐시)이 없어졌으면 올려 둔 기록으로 되살림
        bk = pull_data()
        if bk.get("tl", {}).get("bar"):
            st["tl"] = tl = bk["tl"]
            if bk.get("tlday"):
                st["tlday"] = bk["tlday"]
            msgs.append(f"🛟 📐 추세선 기록을 백업({bk.get('savedAt')})으로 되살렸어요 · 감시 {len(tl.get('watch', []))} · 모의 보유 {len(tl.get('pos', []))}")
    btc = dt.fetch("KRW-BTC", 240, 300)
    if len(btc) < 100:
        raise RuntimeError("비트코인 4시간봉을 못 받음")
    bt_last = btc[-1]["t"]
    if tl.get("bar") == bt_last:
        return
    btcup = btc_up_map(btc)
    pool, names, _ = dt._pool(dict(minValue=MINVAL, topN=9999), lambda *a: None)
    want = set(pool) | {w["m"] for w in tl.get("watch", [])} | {p["m"] for p in tl.get("pos", [])}
    ok = fail = 0
    mine = []
    last_bar = {}
    for s_ in tl.get("sig", []):
        s_["done"] = True                   # 예전 신호는 실전 주문 안 냄 (이번 검사에서 새로 난 것만)
    for m in sorted(want):
        try:
            cs = dt.fetch(m, 240, BARS)
            if len(cs) < W + 30:
                continue
            last_bar[m] = cs[-1]["t"]
            nm = names.get(m, m)
            process(tl, m, nm, cs, btcup, mine, gate=None if m in pool else (lambda t, mm: False),   # 거래대금 빠진 코인은 감시·보유만 이어서
                    link=link(m, nm), maxback=3, slots=LIVE["slots"])
            ok += 1
        except Exception as e:
            fail += 1
            print("추세선", m, type(e).__name__, str(e)[:80])
    # 12/26: 이번 검사에서 방금 마감한 봉의 🟢 진입 신호 → 실전 자동매매 (tl_trade · 빗썸)
    try:
        import tl_trade
        nowk = datetime.now(dt.scanner.KST).replace(tzinfo=None)
        for sg in [s_ for s_ in tl.get("sig", []) if not s_.get("done")]:
            sg["done"] = True
            if sg["tj"] == last_bar.get(sg["m"]):
                tl_trade.on_entry(st, sg["m"], sg["name"], sg["ref"], nowk, mine, sg["tj"])
    except Exception as e:
        mine.append(f"⚠️ 📐 추세선 자동매매 주문 처리 오류: {e}")
    # 12/25 엉아: 👀 감시 시작 · ❌ 가짜 돌파 · ⌛ 기간 끝은 텔레그램으로 안 보냄 (스캐너 추세선 탭·🌙 요약에서 확인) · 🟢 진입·🔒·결과만 보냄
    QUIET = ("👀 하락 추세선", "❌ 가짜 돌파", "⌛ 돌파 뒤")
    msgs.extend(x for x in mine if not any(q in x for q in QUIET))
    tl["bar"] = bt_last
    today = datetime.now(dt.scanner.KST).strftime("%Y-%m-%d")
    D = st.get("tlday") or {}
    if D.get("date") != today:
        D = dict(date=today, scans=0, watch=0, sig=0, fail=0, btcOff=0, coins=0)
    D["scans"] += 1
    D["fail"] += fail
    D["coins"] = ok
    D["btcOff"] += 0 if btcup.get(bt_last) else 1
    D["watch"] += sum("👀 하락 추세선" in x for x in mine)
    D["sig"] += sum("추세선 진입 신호" in x for x in mine)
    D["cancel"] = D.get("cancel", 0) + sum(("❌ 가짜 돌파" in x) or ("⌛ 돌파 뒤" in x) for x in mine)
    st["tlday"] = D
    tl["lastScan"] = dict(bar=bt_last, coins=ok, fail=fail, btcUp=bool(btcup.get(bt_last)), at=datetime.now(dt.scanner.KST).strftime("%m-%d %H:%M"))
    print(f"추세선 검사 ({bt_last} 4시간봉): 코인 {ok}개 · 실패 {fail} · 비트 4시간 50EMA {'위' if btcup.get(bt_last) else '아래(돌파 신호 안 냄)'} · "
          f"감시 중 {len(tl.get('watch', []))} · 모의 보유 {len(tl.get('pos', []))}")
    if fail and fail >= max(3, ok // 5):
        msgs.append(f"⚠️ 📐 추세선 검사 중 시세를 못 받은 코인이 {fail}개예요 (받은 코인 {ok}개) — 이번 4시간봉 신호가 빠졌을 수 있어요")
    push_data(st)


# ───────── 스캐너(Render) 화면: 지금 검사 + 봇 기록 ─────────
SCAN_DEFAULTS = dict(minValue=1e9, near=3.0)


def scan_params(body):
    p = dict(SCAN_DEFAULTS)
    for k in p:
        if k in (body or {}):
            try:
                p[k] = float(body[k])
            except (TypeError, ValueError):
                pass
    return p


def _near(cs, i):
    """마지막 봉 기준: 아직 돌파 전이지만 터치 조건 맞는 하락 추세선 아래 몇 % 거리인지"""
    if i < W + 1:
        return None
    h = [x["h"] for x in cs]
    a = max(range(i - W, i - L), key=lambda k: h[k])
    if a > i - 12 or h[a] != max(h[max(0, a - L):a + L + 1]):
        return None
    s, b = max(((h[j] - h[a]) / (j - a), j) for j in range(a + 1, i + 1))
    if s >= 0 or b - a < 6:
        return None
    line = h[a] + s * (i + 1 - a)                  # 다음 봉 자리의 선 가격
    tch, lastt = 0, -99
    for j in range(a, i + 1):
        if h[j] >= (h[a] + s * (j - a)) * 0.99 and j - lastt >= 3:
            tch += 1
            lastt = j
    depth = (min(x["l"] for x in cs[a:i + 1]) / h[a] - 1) * 100
    return dict(line=line, tch=tch, depth=depth, gap=(line / cs[i]["c"] - 1) * 100)


def scan(p, progress=lambda *a: None):
    use_live()
    progress(0, 0, "비트코인 4시간봉 확인 중")
    btc = dt.fetch("KRW-BTC", 240, 300)
    btcup = btc_up_map(btc)
    bt_last = btc[-1]["t"] if btc else None
    pool, names, val = dt._pool(dict(minValue=p["minValue"], topN=9999), progress)
    watch, sig, recent, near = [], [], [], []
    ok = fail = 0
    for n, m in enumerate(pool):
        progress(n, len(pool), f"{names.get(m, m)} 확인 중")
        try:
            cs = dt.fetch(m, 240, BARS)
            if len(cs) < W + 30:
                continue
            tl = {"last": {m: cs[-(WAITB + 3)]["t"]}}
            process(tl, m, names.get(m, m), cs, btcup, [])
            ok += 1
        except Exception as e:
            fail += 1
            print("추세선 스캔", m, type(e).__name__)
            continue
        last = cs[-1]
        base = dict(market=m, symbol=m[4:], name=names.get(m, m), close=last["c"], val24=val.get(m))
        for w in tl.get("watch", []):
            ki = next(k for k, x in enumerate(cs) if x["t"] == w["ti"])
            ka = next(k for k, x in enumerate(cs) if x["t"] == w["ta"])
            ln = w["sha"] + w["s"] * (len(cs) - ka)   # 다음 봉 자리의 선 가격
            watch.append(dict(base, since=len(cs) - 1 - ki, left=WAITB - (len(cs) - 1 - ki), line=ln, zone=ln * 1.01, tch=w["tch"], vr=w["vr"],
                              depth=w.get("depth"), t=w["ti"]))
        for q in tl.get("pos", []):
            ago = len(cs) - 1 - next(k for k, x in enumerate(cs) if x["t"] == q["tj"])
            row = dict(base, ago=ago, t=q["tj"], tch=q["tch"], ref=next(x["c"] for x in cs if x["t"] == q["tj"]))
            row.update(stop=row["ref"] * (1 - STOP / 100), tp=row["ref"] * (1 + TP / 100),
                       lockAt=row["ref"] * (1 + LOCK[0] / 100) if LOCK else None, lockTo=row["ref"] * (1 + LOCK[1] / 100) if LOCK else None)
            (sig if ago == 0 else recent).append(row)
        nr = _near(cs, len(cs) - 1)
        if nr and nr["tch"] >= TOUCH and nr["depth"] > DEPTH and 0 < nr["gap"] <= p["near"] and not any(w["market"] == m for w in watch):
            near.append(dict(base, **{k: round(v, 3) for k, v in nr.items()}))
    near.sort(key=lambda r: r["gap"])
    bot = pull_data()
    return dict(params=p, rule=LIVE, stop=STOP, tp=TP, lock=list(LOCK) if LOCK else None, bar=bt_last, btcUp=bool(btcup.get(bt_last)), checked=ok, fail=fail, pool=len(pool),
                sig=sig, recent=recent, watch=watch, near=near[:15], bot=bot)
