"""1/2 엉아: 지금 단타 3년 매매가 산 순간 어느 칸이었나 (밴드 폭 · 시간 · 이평 붙음 · 눌림 · 추격 · 긴 데드크로스 · 골든크로스 등) — 분석만"""
import base64, json, os, sys, zlib
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
from scanner import ema, sma  # noqa: E402
SIG = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "day3_sig.json")))
C, OUT = {}, []


def prep(m):
    got, _ = dt._cload(m, 60)
    cs = [dt._conv(x) for _, x in sorted(got.items())]
    c = [x["c"] for x in cs]
    S = {n: sma(c, n) for n in (5, 10, 20, 50, 60, 100, 120, 200, 240)}
    E = {n: ema(c, n) for n in (12, 26, 80)}
    mac = [a - b for a, b in zip(E[12], E[26])]
    return cs, c, S, E, mac


for m, t in SIG:
    if m not in C:
        C[m] = prep(m)
    cs, c, S, E, mac = C[m]
    i = next((k for k, x in enumerate(cs) if x["t"][:13] == t), None)
    if i is None or i < 260:
        OUT.append(None)
        continue
    w = c[i - 19:i + 1]; mu = sum(w) / 20; sd = (sum((x - mu) ** 2 for x in w) / 20) ** 0.5
    h24 = max(x["h"] for x in cs[i - 23:i + 1]); l24 = min(x["l"] for x in cs[i - 23:i + 1])

    def cross(f, s_, dead, back=24):
        for k in range(i - back + 1, i + 1):
            if f[k - 1] and s_[k - 1] and f[k] and s_[k]:
                if (not dead and f[k - 1] <= s_[k - 1] and f[k] > s_[k]) or (dead and f[k - 1] >= s_[k - 1] and f[k] < s_[k]):
                    return True
        return False
    near = any(abs(c[i] / S[n][i] - 1) <= 0.005 for n in (20, 60, 120) if S[n][i])
    OUT.append(dict(
        bw=round(4 * sd / mu * 100, 2), rg24=round((h24 / l24 - 1) * 100, 2), hr=(cs[i]["ts"].hour + 1) % 24,
        d20=round((c[i] / S[20][i] - 1) * 100, 2), d80=round((c[i] / E[80][i] - 1) * 100, 2), r4=round((c[i] / c[i - 4] - 1) * 100, 2),
        near=near, s20up=S[20][i] > S[20][i - 3], mac0=mac[i] > 0,
        gc520=cross(S[5], S[20], False, 3), gc1020=cross(S[10], S[20], False, 3),
        dcshort=cross(S[5], S[20], True, 3) or cross(S[10], S[20], True, 3),
        dclong=cross(S[50], S[100], True) or cross(S[60], S[120], True) or cross(S[100], S[200], True) or cross(S[120], S[240], True),
        below_long=c[i] < S[120][i] and S[120][i] < S[120][i - 3]))
print("찾음", sum(1 for x in OUT if x), "/", len(OUT), flush=True)
_z = base64.b64encode(zlib.compress(json.dumps(OUT).encode(), 9)).decode()
for _i in range(0, len(_z), 30000):
    print(f"Z8 0 {_i // 30000} {_z[_i:_i + 30000]}")
print("===== 결과 =====\n끝", flush=True)
