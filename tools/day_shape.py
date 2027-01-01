"""1/1 엉아: 단타 3년 신호 봉 + 직전 5개 봉 모양 뽑기 (분석만 · 매매 안 함)"""
import base64, json, os, sys, zlib
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
SIG = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "day3_sig.json")))
C, OUT = {}, []
for m, t in SIG:
    if m not in C:
        got, _ = dt._cload(m, 60)
        C[m] = [dt._conv(x) for _, x in sorted(got.items())]
    cs = C[m]
    ix = next((k for k, x in enumerate(cs) if x["t"][:13] == t), None)
    if ix is None or ix < 30:
        OUT.append(None)
        continue
    bars = [[x["o"], x["h"], x["l"], x["c"], x["v"]] for x in cs[ix - 24:ix + 1]]   # 신호 봉까지 25개 (미래 안 봄)
    OUT.append(bars)
print("찾음", sum(1 for x in OUT if x), "/", len(OUT), flush=True)
_z = base64.b64encode(zlib.compress(json.dumps(OUT).encode(), 9)).decode()
for _i in range(0, len(_z), 30000):
    print(f"Z8 0 {_i // 30000} {_z[_i:_i + 30000]}")
print("===== 결과 =====\n끝", flush=True)
