"""12/23 시험: 📈(크게 밀림)과 🚀(급등 후 눌림)이 같은 날 같은 종목에 같이 뜬 경우, 사고 나서 최고 얼마까지 갔나 + 익절을 높이면?
(편향 뺀 8년: 전 종목 + 그날 거래대금 순위 · 자리 제한 없이 신호 하나하나 계산)"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests  # noqa: E402
import krx  # noqa: E402

(nE, kE, xE, oE), (nP, kP, xP, oP) = krx.FINSET
TPS = [3, 5, 7, 10, None]
VL = [(f"E{t}", "E", "R", {**oE, "tp": t}) for t in TPS] + [(f"P{t}", "P", "R", {**oP, "tp": t}) for t in TPS]
krx.SETS["both"] = VL
krx.COMBOS["both"] = []
t0 = time.time()
CAP = {}
orig = krx._bt_coin


def wrap(*a, **k):
    r = orig(*a, **k)
    for vi, ts in r.items():
        CAP.setdefault(vi, []).extend(ts)
    return r


krx._bt_coin = wrap
last = [0]


def prog(m):
    if time.time() - last[0] > 30:
        last[0] = time.time()
        print(f"[{int(time.time() - t0)}초] {m}", flush=True)


krx.backtest({"set": "both", "hist": True}, prog)
key = lambda t: (t["code"], str(t["buy"])[:10])
E = {key(t): t for t in CAP.get(0, [])}
P = {key(t): t for t in CAP.get(len(TPS), [])}
both = set(E) & set(P)
groups = {"둘 다 뜬 날 (📈+🚀 겹침)": both, "📈만": set(E) - both, "🚀만": set(P) - both}
out = [f"[국장] 🧪 📈+🚀 같이 뜬 신호 시험 (편향 뺀 8년 · 신호 하나하나 · 비용 0.25% 뺌)"]
for gname, ks in groups.items():
    if not ks:
        continue
    out.append(f"\n<b>{gname}</b> · {len(ks)}번")
    base = 0 if gname != "🚀만" else len(TPS)
    if gname.startswith("둘"):
        base = 0          # 겹친 날은 📈 규칙(-4% 지정가·손절 12%)으로 산 걸로 계산 (실제로 먼저 뽑히는 쪽)
    # 최고가 (익절 없이 들고 갔을 때 정리 전까지 최고 몇 %)
    nt = {key(t): t for t in CAP.get(base + len(TPS) - 1, [])}
    pk = sorted(nt[k]["peak"] for k in ks if k in nt)
    if pk:
        reach = lambda x: sum(1 for v in pk if v >= x) / len(pk) * 100
        out.append(f"· 사고 나서 최고: 중간값 +{pk[len(pk) // 2]:.1f}% · +3% 닿음 {reach(3):.0f}% · +5% {reach(5):.0f}% · +7% {reach(7):.0f}% · +10% {reach(10):.0f}%")
    for ti, tp in enumerate(TPS):
        m = {key(t): t for t in CAP.get(base + ti, [])}
        ps = [m[k]["pct"] for k in ks if k in m]
        if not ps:
            continue
        w = [x for x in ps if x > 0]
        l = [x for x in ps if x <= 0]
        pf = sum(w) / max(1e-9, -sum(l))
        out.append(f"· 익절 {'+' + str(tp) + '%' if tp else '없음(RSI2·5일만)'}: 한 번 평균 {sum(ps) / len(ps):+.2f}% · 승률 {len(w) / len(ps) * 100:.0f}% · 번돈/잃은돈 {pf:.2f}")
txt = "\n".join(out)
print("===== 결과 =====\n" + txt + f"\n({(time.time() - t0) / 60:.0f}분)")
tok, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
if tok and chat:
    requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", data=dict(chat_id=chat, text=txt, parse_mode="HTML"), timeout=10)
