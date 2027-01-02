"""1/2 엉아: 단타 매매를 15분봉으로 다시 보기 — 산 순간(체결 봉) 모양 · 산 뒤 15분·30분·1시간·2시간 흐름 (분석만)"""
import base64, json, os, sys, zlib
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402
IN = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "day15_in.json")))
C, OUT = {}, []
for m, et, e, st, tg, xt in IN:
    if m not in C:
        got, _ = dt._cload(m, 15)
        C[m] = [dt._conv(x) for _, x in sorted(got.items())]
    cs = C[m]
    if not cs:
        OUT.append(None); continue
    idx = {x["t"][:16]: k for k, x in enumerate(cs)}
    k0 = next((idx.get(f"{et}:{mm:02d}") for mm in (0, 15, 30, 45) if idx.get(f"{et}:{mm:02d}") is not None), None)
    if k0 is None or k0 < 8:
        OUT.append(None); continue
    f = None
    for k in range(k0, min(k0 + 4, len(cs))):
        if cs[k]["l"] <= e:
            f = k; break
    if f is None or f + 9 >= len(cs):
        OUT.append(None); continue
    R = e - st if e > st else e * 0.02
    b = cs[f]
    rg = b["h"] - b["l"] or 1e-12
    pre = cs[f - 4:f]
    row = dict(slot=f - k0, fc=round((b["c"] / e - 1) * 100, 3), fcR=round((b["c"] - e) / R, 3),
               flw=round((min(b["o"], b["c"]) - b["l"]) / rg, 2), fbody=round((b["c"] - b["o"]) / b["o"] * 100, 3),
               fdip=round((b["l"] - e) / R, 3), fv=round(b["v"] / (sum(x["v"] for x in pre) / 4 or 1e-12), 2),
               pre4=round((cs[f - 1]["c"] / cs[f - 4]["o"] - 1) * 100, 3),
               pregreen=sum(1 for x in pre if x["c"] > x["o"]))
    for n in (1, 2, 4, 8):
        seg = cs[f + 1:f + 1 + n]
        row[f"c{n}"] = round((seg[-1]["c"] - e) / R, 3)
        row[f"hi{n}"] = round((max(x["h"] for x in seg) - e) / R, 3)
        row[f"lo{n}"] = round((min(x["l"] for x in seg) - e) / R, 3)
        row[f"g{n}"] = sum(1 for x in seg if x["c"] > x["o"])
    OUT.append(row)
print("찾음", sum(1 for x in OUT if x), "/", len(OUT), flush=True)
_z = base64.b64encode(zlib.compress(json.dumps(OUT).encode(), 9)).decode()
for _i in range(0, len(_z), 30000):
    print(f"Z8 0 {_i // 30000} {_z[_i:_i + 30000]}")
print("===== 결과 =====\n끝", flush=True)
