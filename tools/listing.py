"""12/29 엉아: 업비트 원화 상장 공지가 뜬 시각 + 그때 빗썸 가격은 어떻게 움직였나 (1년)
- 공지: 업비트 공지사항(거래 카테고리) 중 'KRW 마켓 디지털 자산 추가' · 시각은 처음 올라온 시각
- 빗썸에 이미 있던 코인만 · 빗썸 1분봉/1시간봉으로: 공지 24시간 전부터 오른 폭 · 공지 뒤 5분/30분/3시간 최고 · 1분/5분 늦게 샀을 때 1시간·3시간·24시간 뒤 · 익절 +10%/손절 -5%"""
import os
import re
import sys
import time
from datetime import datetime, timedelta

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import scanner  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}


def notices(days=365):
    out, cut = [], datetime.now() - timedelta(days=days)
    for page in range(1, 60):
        try:
            r = requests.get("https://api-manager.upbit.com/api/v1/announcements",
                             params=dict(os="web", page=page, per_page=20, category="trade"), headers=UA, timeout=15)
            js = r.json()
        except Exception as e:
            print("공지 불러오기 실패", page, e, flush=True)
            break
        ns = (js.get("data") or {}).get("notices") or []
        if not ns:
            break
        old = False
        for n in ns:
            t = n.get("first_listed_at") or n.get("listed_at")
            dt_ = datetime.fromisoformat(t[:19])
            if dt_ < cut:
                old = True
                continue
            title = n.get("title") or ""
            if "추가" in title and "KRW" in title:
                syms = re.findall(r"\(([A-Z0-9]{2,12})\)", title)
                out.append(dict(t=dt_, title=title, syms=syms))
        if old:
            break
        time.sleep(0.3)
    return out


def bars(market, unit, to, count):
    raw = scanner._get(f"/candles/minutes/{unit}", {"market": market, "count": count, "to": to.strftime("%Y-%m-%d %H:%M:%S")})   # 빗썸: KST 'yyyy-MM-dd HH:mm:ss'
    if not isinstance(raw, list):
        raise RuntimeError(str(raw)[:80])
    return [dict(o=float(x["opening_price"]), h=float(x["high_price"]), l=float(x["low_price"]), c=float(x["trade_price"]),
                 t=datetime.fromisoformat(x["candle_date_time_kst"][:19])) for x in reversed(raw)]


def sim(cs, k0, e, tp=10, sl=5):
    for c in cs[k0:]:
        if c["l"] <= e * (1 - sl / 100):
            return -sl
        if c["h"] >= e * (1 + tp / 100):
            return tp
    return cs[-1]["c"] / e * 100 - 100


def upbit_get(path, params):
    """업비트 공개 시세 API (공식)"""
    for k in range(4):
        r = requests.get("https://api.upbit.com/v1" + path, params=params, timeout=15)
        if r.status_code == 429:
            time.sleep(1 + k)
            continue
        return r.json()
    return []


def guess_notices(days=365):
    """공지 기록을 못 받으면: 업비트 원화 마켓 첫 거래 시각을 공식 시세 API로 찾고, 그 전 빗썸 1분봉이 처음 +3% 튄 시각을 '공지 추정'으로"""
    ups = [m["market"] for m in upbit_get("/market/all", {"isDetails": "false"}) if m["market"].startswith("KRW-")]
    cut = datetime.now() - timedelta(days=days)
    res = []
    for m in ups:
        d = upbit_get("/candles/days", {"market": m, "count": 200})
        time.sleep(0.12)
        if not d:
            continue
        if len(d) >= 200:
            d2 = upbit_get("/candles/days", {"market": m, "count": 200, "to": d[-1]["candle_date_time_utc"][:19] + "Z"})
            time.sleep(0.12)
            if not d2 or len(d2) >= 200:
                continue
            d = d2
        day = min(datetime.fromisoformat(x["candle_date_time_kst"][:19]) for x in d)
        if day < cut:
            continue
        mm = upbit_get("/candles/minutes/1", {"market": m, "count": 200, "to": (day + timedelta(hours=15)).strftime("%Y-%m-%dT%H:%M:%SZ")})
        time.sleep(0.12)
        if not mm:
            continue
        t_open = min(datetime.fromisoformat(x["candle_date_time_kst"][:19]) for x in mm)
        res.append(dict(t_open=t_open, title=f"(업비트 첫 거래 {t_open:%m-%d %H:%M})", syms=[m[4:]]))
    return res


def events():
    global GUESS
    ns = notices()
    GUESS = not ns
    if GUESS:
        print("공지 기록을 못 받아서 업비트 첫 거래 시각 + 빗썸 1분봉 첫 급등으로 공지 시각을 추정해요", flush=True)
        ns = guess_notices()
    mk = dict(scanner.krw_markets())
    print("업비트 원화 상장 공지", len(ns), "개", flush=True)
    rows, skip = [], []
    for n in ns:
        for s in n["syms"]:
            m = f"KRW-{s}"
            if m not in mk:
                skip.append(f"{s}(빗썸에 없음)")
                continue
            if GUESS:
                try:
                    w = []
                    for back in (0, 200, 400):                  # 업비트 첫 거래 전 약 10시간 빗썸 1분봉
                        w = bars(m, 1, n["t_open"] - timedelta(minutes=back), 200) + w
                except Exception as e:
                    skip.append(f"{s}(오류 {str(e)[:40]})")
                    continue
                best = next((k for k in range(1, len(w)) if w[k]["h"] / w[k - 1]["c"] - 1 >= 0.03), None)
                if best is None:
                    skip.append(f"{s}(공지 시각 못 찾음)")
                    continue
                n = dict(n, t=w[best]["t"])
            try:
                one = bars(m, 1, n["t"] + timedelta(minutes=185), 200)       # 공지 15분 전 ~ 3시간 5분 뒤
                hr = bars(m, 60, n["t"] + timedelta(hours=26), 52)           # 공지 하루 전 ~ 하루 뒤
            except Exception as e:
                skip.append(f"{s}(오류 {str(e)[:40]})")
                continue
            pre = [c for c in one if c["t"] < n["t"].replace(second=0)]
            post = [c for c in one if c["t"] >= n["t"].replace(second=0)]
            if not pre or len(post) < 10 or pre[0]["t"] > n["t"] - timedelta(minutes=5):
                skip.append(f"{s}(그때 빗썸 거래 없음)")
                continue
            p0 = pre[-1]["c"]
            h_before = [c for c in hr if c["t"] <= n["t"] - timedelta(hours=24)]
            p24b = h_before[-1]["c"] if h_before else None
            mx = lambda mins: max(c["h"] for c in post if c["t"] < n["t"] + timedelta(minutes=mins)) / p0 * 100 - 100
            after24 = [c for c in hr if c["t"] <= n["t"] + timedelta(hours=24)]
            r = dict(t=n["t"], s=s, name=mk[m], p0=p0, pre=(p0 / p24b * 100 - 100) if p24b else None,
                     m5=mx(5), m30=mx(30), m180=mx(180))
            for lag in (1, 5):
                k = lag if lag < len(post) else len(post) - 1
                e = post[k]["o"]
                r[f"e{lag}"] = e / p0 * 100 - 100
                hcl = lambda mins: next((c["c"] for c in post if c["t"] >= n["t"] + timedelta(minutes=mins)), post[-1]["c"]) / e * 100 - 100
                r[f"h1_{lag}"], r[f"h3_{lag}"] = hcl(60), hcl(180)
                r[f"d1_{lag}"] = after24[-1]["c"] / e * 100 - 100 if after24 and after24[-1]["t"] > n["t"] + timedelta(hours=20) else None
                r[f"tp_{lag}"] = sim(post, k, e)
            rows.append(r)
            time.sleep(0.15)

    return ns, rows, skip


GUESS = False
if __name__ == "__main__":
    ns, rows, skip = events()
    avg = lambda xs: sum(xs) / len(xs) if xs else 0
    out = [f"[빗썸] 업비트 원화 상장 공지 뒤 빗썸 가격 (1년 · 공지 {len(ns)}개 · 빗썸에 있던 코인 {len(rows)}개)"
           + (" ⚠️ 공지 기록을 못 받아서 '업비트 첫 거래 전 빗썸 1분봉이 처음 +3% 튄 시각'을 공지 시각으로 추정" if GUESS else ""),
           "공지 시각 | 코인 | 공지 전 24h | 공지 때 가격 | 5분 최고 | 30분 최고 | 3시간 최고 | 1분 늦게 산 값 → 1h / 3h / 24h | 5분 늦게 → 1h / 3h / 24h"]
    f = lambda v: "-" if v is None else f"{v:+.1f}%"
    for r in sorted(rows, key=lambda r: r["t"]):
        out.append(f"{r['t']:%y-%m-%d %H:%M} ({'월화수목금토일'[r['t'].weekday()]}) | {r['name']}({r['s']}) | {f(r['pre'])} | {r['p0']:g} | {f(r['m5'])} | {f(r['m30'])} | {f(r['m180'])} | "
                   f"{f(r['e1'])} → {f(r['h1_1'])} / {f(r['h3_1'])} / {f(r['d1_1'])} | {f(r['e5'])} → {f(r['h1_5'])} / {f(r['h3_5'])} / {f(r['d1_5'])}")
    if rows:
        out.append("\n■ 평균")
        out.append(f"공지 전 24시간 이미 오른 폭 {avg([r['pre'] for r in rows if r['pre'] is not None]):+.1f}% · 5분 최고 {avg([r['m5'] for r in rows]):+.1f}% · 30분 최고 {avg([r['m30'] for r in rows]):+.1f}% · 3시간 최고 {avg([r['m180'] for r in rows]):+.1f}%")
        for lag in (1, 5):
            d1 = [r[f"d1_{lag}"] for r in rows if r[f"d1_{lag}"] is not None]
            tp = [r[f"tp_{lag}"] for r in rows]
            out.append(f"{lag}분 늦게 사면: 산 값이 공지 때보다 평균 {avg([r[f'e{lag}'] for r in rows]):+.1f}% 위 · 1시간 뒤 {avg([r[f'h1_{lag}'] for r in rows]):+.1f}% · "
                       f"3시간 뒤 {avg([r[f'h3_{lag}'] for r in rows]):+.1f}% · 24시간 뒤 {avg(d1):+.1f}% · "
                       f"익절+10%/손절-5%(3시간 안): 승률 {sum(v > 0 for v in tp) / len(tp) * 100:.0f}% · 평균 {avg(tp):+.2f}%")
        hrs = sorted({r["t"].hour for r in rows})
        out.append("공지 뜬 시각(시): " + ", ".join(f"{h}시 {sum(1 for r in rows if r['t'].hour == h)}번" for h in hrs))
    out.append("뺀 것: " + ", ".join(skip[:40]))
    print("===== 결과 =====\n" + "\n".join(out))
