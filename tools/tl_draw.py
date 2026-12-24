"""12/24 예시 그림: 4시간봉 추세선 돌파 → 되돌림 확인 → 진입 (실제로 찾은 신호 하나를 그려서 텔레그램으로)"""
import os
import subprocess
import sys

subprocess.run([sys.executable, "-m", "pip", "install", "-q", "matplotlib", "koreanize-matplotlib"], check=False)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests  # noqa: E402
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
subprocess.run("sudo apt-get install -y -qq fonts-nanum >/dev/null 2>&1", shell=True)
from matplotlib import font_manager as _fm  # noqa: E402
_fp = "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"
if os.path.exists(_fp):
    _fm.fontManager.addfont(_fp)
    plt.rcParams["font.family"] = _fm.FontProperties(fname=_fp).get_name()
plt.rcParams["axes.unicode_minus"] = False
print("글꼴", plt.rcParams["font.family"])
import daytrade as dt  # noqa: E402

EX = dt.scanner.EXCHANGE
COINS = ["KRW-ETH", "KRW-XRP", "KRW-SOL", "KRW-DOGE", "KRW-ADA", "KRW-LINK", "KRW-AVAX", "KRW-SUI", "KRW-TRX", "KRW-DOT"]
L, W, DIV = 3, 180, 40


def rsi(c, n=14):
    out = [None] * len(c)
    g = l = 0.0
    for i in range(1, len(c)):
        d = c[i] - c[i - 1]
        up, dn = max(d, 0), max(-d, 0)
        if i <= n:
            g += up / n
            l += dn / n
            if i == n:
                out[i] = 100 - 100 / (1 + g / l) if l else 100
        else:
            g = (g * (n - 1) + up) / n
            l = (l * (n - 1) + dn) / n
            out[i] = 100 - 100 / (1 + g / l) if l else 100
    return out


found = []
for m in COINS:
    try:
        cs = dt.fetch(m, 240, 2400)
    except Exception:
        continue
    o = [x["o"] for x in cs]
    h = [x["h"] for x in cs]
    lo = [x["l"] for x in cs]
    c = [x["c"] for x in cs]
    R = rsi(c)
    piv = [i for i in range(L, len(cs) - L) if lo[i] == min(lo[i - L:i + L + 1])]
    busy = -1
    for i in range(W, len(cs) - 40):
        if i <= busy:
            continue
        a = max(range(i - W, i - L), key=lambda k: h[k])
        if a > i - 12 or h[a] != max(h[max(0, a - L):a + L + 1]):
            continue
        s, b = max(((h[j] - h[a]) / (j - a), j) for j in range(a + 1, i))
        if s >= 0 or b - a < 6 or c[i] <= h[a] + s * (i - a):
            continue
        pl = [k for k in piv if a < k <= i - L and k >= i - DIV]
        ok = None
        for k2 in reversed(pl):
            for k1 in reversed([k for k in piv if a < k < k2 - 4 and k >= k2 - 40]):
                if lo[k2] < lo[k1] and R[k2] and R[k1] and R[k2] > R[k1] and R[k1] < 30:
                    ok = (k1, k2)
                    break
            if ok:
                break
        if not ok:
            continue
        j0 = None
        for j in range(i + 1, i + 13):
            ln = h[a] + s * (j - a)
            if c[j] < ln * 0.99:
                break
            if lo[j] <= ln * 1.01 and c[j] >= ln:
                j0 = j
                break
        if j0 is None:
            continue
        e = o[j0 + 1]
        stop = min(lo[j0], h[a] + s * (j0 - a)) * 0.99
        rr = e - stop
        tp = e + 1.5 * rr
        ex, jx, why = None, None, None
        for jj in range(j0 + 1, min(len(cs), j0 + 61)):
            if lo[jj] <= stop:
                ex, jx, why = stop, jj, "손절"
                break
            if h[jj] >= tp:
                ex, jx, why = tp, jj, "익절"
                break
        if ex is None:
            jx = min(len(cs) - 1, j0 + 60)
            ex, why = c[jx], "10일 정리"
        found.append(dict(m=m, cs=cs, R=R, a=a, b=b, s=s, i=i, k=ok, j0=j0, e=e, stop=stop, tp=tp, ex=ex, jx=jx, why=why,
                          pct=(ex / e - 1) * 100 - 0.25))
        busy = jx
print("찾은 신호", len(found), [(f["m"], f["cs"][f["i"]]["t"][:10], f["why"], round(f["pct"], 1)) for f in found][-10:])
wins = [f for f in found if f["why"] == "익절"]
f = (wins or found)[-1]
cs, R = f["cs"], f["R"]
x0, x1 = max(0, f["a"] - 15), min(len(cs) - 1, f["jx"] + 12)
xs = list(range(x0, x1 + 1))
fig, (ax, ar) = plt.subplots(2, 1, figsize=(12, 8), sharex=True, gridspec_kw=dict(height_ratios=[3, 1]))
fig.patch.set_facecolor("white")
for k in xs:
    b = cs[k]
    col = "#d9534f" if b["c"] >= b["o"] else "#2a6fdb"     # 한국식: 오르면 빨강 · 내리면 파랑
    ax.vlines(k, b["l"], b["h"], color=col, lw=0.8)
    ax.add_patch(plt.Rectangle((k - 0.35, min(b["o"], b["c"])), 0.7, abs(b["c"] - b["o"]) or b["c"] * 0.0005, color=col))
a, s = f["a"], f["s"]
ax.plot([a, f["j0"] + 6], [cs[a]["h"], cs[a]["h"] + s * (f["j0"] + 6 - a)], color="black", lw=1.6, label="하락 추세선 (고점 A·B 연결)")
ax.scatter([a, f["b"]], [cs[a]["h"], cs[f["b"]]["h"]], color="black", zorder=5)
ax.annotate("A", (a, cs[a]["h"]), xytext=(0, 8), textcoords="offset points", ha="center", fontsize=12, weight="bold")
ax.annotate("B", (f["b"], cs[f["b"]]["h"]), xytext=(0, 8), textcoords="offset points", ha="center", fontsize=12, weight="bold")
k1, k2 = f["k"]
ax.plot([k1, k2], [cs[k1]["l"], cs[k2]["l"]], color="#2a6fdb", lw=1.5, ls="--")
ar.plot([k1, k2], [R[k1], R[k2]], color="#d9534f", lw=1.5, ls="--")
ax.annotate("가격 저점은 더 낮게", ((k1 + k2) / 2, min(cs[k1]["l"], cs[k2]["l"])), xytext=(0, -22), textcoords="offset points", ha="center", color="#2a6fdb")
ar.annotate("RSI 저점은 더 높게 → 상승 다이버전스", ((k1 + k2) / 2, min(R[k1], R[k2])), xytext=(0, -16), textcoords="offset points", ha="center", color="#d9534f", fontsize=9)
ax.annotate("① 돌파 마감", (f["i"], cs[f["i"]]["c"]), xytext=(-40, 40), textcoords="offset points", arrowprops=dict(arrowstyle="->"), fontsize=11)
ax.annotate("② 선까지 되돌림 확인", (f["j0"], cs[f["j0"]]["l"]), xytext=(-10, -50), textcoords="offset points", arrowprops=dict(arrowstyle="->"), fontsize=11)
ax.scatter([f["j0"] + 1], [f["e"]], marker="^", s=120, color="green", zorder=6, label=f"③ 진입 {f['e']:,.6g}원")
ax.hlines(f["stop"], f["j0"] + 1, f["jx"], colors="#2a6fdb", linestyles=":", label=f"손절 (선 바로 아래) {f['stop']:,.6g}원")
ax.hlines(f["tp"], f["j0"] + 1, f["jx"], colors="green", linestyles=":", label=f"익절 1.5R {f['tp']:,.6g}원")
ax.scatter([f["jx"]], [f["ex"]], marker="x", s=100, color="black", zorder=6, label=f"결과: {f['why']} {f['pct']:+.1f}%")
ax.legend(loc="upper right", fontsize=9)
ax.set_title(f"[{'업비트' if EX == 'upbit' else '빗썸'}] {f['m'][4:]} 4시간봉 · {cs[f['i']]['t'][:10]} 신호 예시 (꼬리로 그은 선 · 되돌림 확인 진입)", fontsize=13)
ax.grid(alpha=0.2)
ar.plot(xs, [R[k] for k in xs], color="#7a4fd0", lw=1)
ar.axhline(30, color="gray", ls=":", lw=0.8)
ar.axhline(70, color="gray", ls=":", lw=0.8)
ar.set_ylabel("RSI(14)")
ar.grid(alpha=0.2)
ticks = xs[::max(1, len(xs) // 8)]
ar.set_xticks(ticks)
ar.set_xticklabels([cs[k]["t"][5:10] for k in ticks])
plt.tight_layout()
os.makedirs("bt_out", exist_ok=True)
path = "bt_out/trendline_example.png"
plt.savefig(path, dpi=110)
print("===== 결과 =====", path, f["m"], f["why"], round(f["pct"], 2))
import base64  # noqa: E402
b64 = base64.b64encode(open(path, "rb").read()).decode()
print("===== PNG 시작 =====")
for z in range(0, len(b64), 3000):
    print(b64[z:z + 3000])
print("===== PNG 끝 =====")
tok, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
if tok and chat:
    with open(path, "rb") as fh:
        if os.environ.get("NO_TG") != "1" and False:
          requests.post(f"https://api.telegram.org/bot{tok}/sendPhoto", data=dict(chat_id=chat, caption=f"추세선 돌파 예시 · {f['m'][4:]} · {f['why']} {f['pct']:+.1f}%"), files=dict(photo=fh), timeout=20)
