"""12/28 엉아: 오늘 오른 코인(사하라에이아이 · 비쓰리 · 엑시스로보틱스)에 윗꼬리 → 재돌파 모양이 있었나 15분봉으로 확인"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daytrade as dt  # noqa: E402

mk = dict(dt.scanner.krw_markets())
want = ["사하라", "비쓰리", "엑시스"]
found = {m: n for m, n in mk.items() if any(w in n for w in want)}
out = ["[빗썸] 오늘 오른 코인 윗꼬리 확인 (15분봉 · 최근 3일)", "찾은 코인: " + ", ".join(f"{n}({m})" for m, n in found.items())]
for m, name in found.items():
    cs = dt.fetch(m, 15, 300)
    vo = [x["v"] for x in cs]
    out.append(f"\n■ {name} {m} · 3일 전 {cs[0]['o']:g} → 지금 {cs[-1]['c']:g} ({cs[-1]['c'] / cs[0]['o'] * 100 - 100:+.1f}%) · 최고 {max(x['h'] for x in cs):g}")
    for k in range(21, len(cs)):
        c = cs[k]
        rng = c["h"] - c["l"]
        bt, bb = max(c["o"], c["c"]), min(c["o"], c["c"])
        wick = c["h"] - bt
        av = sum(vo[k - 20:k]) / 20
        if rng <= 0 or av <= 0 or wick < rng * 0.5 or wick < (bt - bb) * 2:
            continue
        wp, vm = wick / bt * 100, vo[k] / av
        if wp < 3 or vm < 3:
            continue
        rb = next((j for j in range(k + 1, min(len(cs), k + 33)) if cs[j]["c"] > c["h"]), None)
        brk = next((j for j in range(k + 1, min(len(cs), k + 33)) if cs[j]["l"] < bb), None)
        line = f"· {c['t'][5:16]} 윗꼬리 {wp:.1f}% · 거래량 {vm:.0f}배 · 꼬리 끝 {c['h']:g}"
        if rb is not None and (brk is None or rb < brk):
            e = cs[rb + 1]["o"] if rb + 1 < len(cs) else cs[rb]["c"]
            hi = max(x["h"] for x in cs[rb + 1:rb + 33]) if rb + 1 < len(cs) else e
            line += f" → {cs[rb]['t'][11:16]} 다시 뚫고 마감 · 산 값 {e:g} → 그 뒤 8시간 최고 {hi / e * 100 - 100:+.1f}%"
        elif brk is not None:
            line += f" → {cs[brk]['t'][11:16]} 몸통 아래로 깨짐 (재돌파 없음)"
        else:
            line += " → 아직 재돌파 없음"
        out.append(line)
print("===== 결과 =====\n" + "\n".join(out))
