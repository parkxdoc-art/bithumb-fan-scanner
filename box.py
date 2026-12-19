"""박스(가격대) 자동 계산 — 4시간봉 기준

정해진 규칙으로만 선을 긋기 때문에 사람 감에 따라 흔들리지 않아요.

1. 최근 look개 4시간봉(기본 90개 = 15일)만 봐요. 진행 중인 봉은 빼요.
2. 꼬리 말고 **몸통**(시가·종가 중 큰 값 / 작은 값)으로 고점·저점을 찾아요.
   양옆 pv개 봉보다 몸통 위끝이 높으면 '고점', 몸통 아래끝이 낮으면 '저점'.
3. 고점들 중에서 서로 tol% 안에 가장 많이 모인 무리 = 천장 구간,
   저점들 중에서 가장 많이 모인 무리 = 바닥 구간. (동점이면 천장은 더 높은 쪽, 바닥은 더 낮은 쪽)
   천장 후보는 구간 중간값보다 위, 바닥 후보는 아래에서만 골라요.
4. 천장·바닥 모두 minTouch번 이상 닿아야 박스로 인정. 폭이 maxWidth%보다 넓으면 박스 아님.
5. 현재 위치: 이탈 / 바닥권 / 중간 / 천장권 / 돌파(거래량 있음·없음)
6. 손절·목표·빗썸 '자동' 주문값
   - 박스 안 매수: 손절 = 바닥 구간 아래끝 -stopPad%, 목표 = 천장 구간 아래끝
   - 돌파 매수:    손절 = 천장 구간 아래끝 -stopPad%, 목표 = 천장 위끝 + 박스 높이
   - 자동주문: 감시가 = 손절가, 주문가 = 손절가 -orderPad% (급락 때도 체결되게)
"""
import scanner

DEFAULTS = dict(
    tf=240,          # 봉 단위(분): 240 = 4시간봉
    look=90,         # 볼 봉 수 (90 × 4시간 = 15일)
    pv=3,            # 고점·저점 판정: 양옆 몇 개 봉보다 높/낮아야 하나
    tol=2.0,         # 같은 가격대로 묶는 범위(%)
    minTouch=2,      # 천장·바닥 최소 닿은 횟수
    maxWidth=35.0,   # 박스 최대 폭(%) — 넘으면 추세 중으로 봄
    edge=25.0,       # 박스 아래/위 몇 %까지를 바닥권/천장권으로 볼지
    volLen=20,       # 거래량 평균 기간
    volMult=1.5,     # 돌파 때 필요한 거래량 배수
    stopPad=1.0,     # 손절: 구간 아래끝에서 몇 % 더 아래
    orderPad=1.0,    # 자동주문: 감시가에서 몇 % 아래로 주문
)


def params(body=None):
    return scanner.params(body, DEFAULTS)


def _tick(p):
    """호가 단위 — 실제 호가보다 같거나 큰 단위로 잡아서 어느 거래소에서도 주문이 들어가게 함"""
    for lim, t in ((1, 0.0001), (10, 0.01), (100, 0.1), (1000, 1), (10000, 5),
                   (50000, 10), (100000, 50), (500000, 100), (1000000, 500)):
        if p < lim:
            return t
    return 1000


def _floor_tick(p):
    t = _tick(p)
    return round(int(p / t) * t, 6)


def _pivots(vals, pv, hi):
    out = []
    for i in range(pv, len(vals) - pv):
        side = vals[i - pv:i] + vals[i + 1:i + 1 + pv]
        if (hi and vals[i] >= max(side)) or (not hi and vals[i] <= min(side)):
            out.append((i, vals[i]))
    return out


def _cluster(points, tol, prefer_high):
    """서로 tol% 안에 가장 많이 모인 가격 무리 찾기"""
    best = None
    for _, base in points:
        grp = [(i, v) for i, v in points if abs(v - base) <= base * tol / 100]
        # 같은 봉 근처 중복 터치(연속 봉)는 1번으로 셈: 3봉 이상 떨어진 것만
        idx = sorted(i for i, _ in grp)
        touches = 0
        lastI = -99
        for i in idx:
            if i - lastI >= 3:
                touches += 1
                lastI = i
        vs = [v for _, v in grp]
        key = (touches, base if prefer_high else -base)
        if best is None or key > best[0]:
            best = (key, touches, min(vs), max(vs))
    if not best:
        return None
    return dict(touches=best[1], lo=best[2], hi=best[3])


def analyze(rows, p):
    """rows: 오래된→최근 순 마감봉 (o,h,l,c,v,t)"""
    rows = rows[-p["look"]:]
    if len(rows) < p["pv"] * 2 + 10:
        return dict(ok=False, why="봉 데이터가 부족해요")
    tops = [max(r["o"], r["c"]) for r in rows]
    bots = [min(r["o"], r["c"]) for r in rows]
    closes = sorted(r["c"] for r in rows)
    mid = closes[len(closes) // 2]
    ph = [x for x in _pivots(tops, p["pv"], True) if x[1] >= mid]
    pl = [x for x in _pivots(bots, p["pv"], False) if x[1] <= mid]
    ceil = _cluster(ph, p["tol"], True)
    floor = _cluster(pl, p["tol"], False)
    last = rows[-1]
    price = last["c"]
    base = dict(price=price, t=last["t"], bars=len(rows))
    if not ceil or not floor or ceil["touches"] < p["minTouch"] or floor["touches"] < p["minTouch"]:
        return dict(base, ok=False, why=f"천장·바닥이 {p['minTouch']}번 이상 닿은 가격대가 없어요 (박스가 아직 안 만들어짐 / 추세 중)",
                    ceil=ceil, floor=floor)
    top, bot = ceil["hi"], floor["lo"]
    height = top - bot
    width = height / bot * 100
    if ceil["lo"] <= floor["hi"] or width > p["maxWidth"]:
        return dict(base, ok=False, why=f"박스 폭이 {width:.0f}%라 박스로 보기 어려워요 (추세 중)", ceil=ceil, floor=floor)

    vols = [r["v"] for r in rows[-p["volLen"] - 1:-1]]
    vavg = sum(vols) / len(vols) if vols else 0
    vx = last["v"] / vavg if vavg else 0
    posPct = (price - bot) / height * 100

    if price > top:
        strong = vx >= p["volMult"]
        zone = "돌파" if strong else "약한돌파"
        desc = (f"천장({_f(top)}) 위에서 마감 · 거래량 평균의 {vx:.1f}배 " +
                ("→ 거래량 실린 돌파예요. 천장 구간까지 눌렸다가 지지받으면 좋은 자리" if strong
                 else f"→ 거래량이 {p['volMult']}배가 안 돼서 가짜 돌파일 수 있어요. 다음 봉도 천장 위인지 확인"))
    elif price < bot:
        zone, desc = "이탈", f"바닥({_f(bot)}) 아래로 마감 — 박스가 깨졌어요. 들고 있으면 손절 기준"
    elif posPct <= p["edge"]:
        zone, desc = "바닥권", "박스 바닥 근처 — 지지받는지(아래꼬리·다음 봉 양봉) 확인하고 사는 자리"
    elif posPct >= 100 - p["edge"]:
        zone, desc = "천장권", "박스 천장 근처 — 새로 사기보다 들고 있으면 익절 고려, 돌파 확인 전 추격 금지"
    else:
        zone, desc = "중간", "박스 가운데 — 손익비가 애매한 자리, 바닥권까지 기다리기"

    def plan(entry, stop, target, name):
        st = _floor_tick(stop)
        od = _floor_tick(stop * (1 - p["orderPad"] / 100))
        risk = (entry - st) / entry * 100
        reward = (target - entry) / entry * 100
        return dict(name=name, entry=entry, stop=st, target=target, riskPct=risk, rewardPct=reward,
                    rr=(reward / risk) if risk > 0 else None, watch=st, order=od)

    if zone in ("돌파", "약한돌파"):
        inbox = plan(price, ceil["lo"] * (1 - p["stopPad"] / 100), top + height, "지금 사면 (돌파 매수)")
    elif zone == "이탈":
        inbox = None
    else:
        inbox = plan(price, bot * (1 - p["stopPad"] / 100), ceil["lo"], "지금 사면 (박스 안 매수)")
    # 바닥에서 샀다면 (참고)
    atFloor = plan(floor["hi"], bot * (1 - p["stopPad"] / 100), ceil["lo"], "바닥권에서 샀다면")
    return dict(base, ok=True, zone=zone, desc=desc, ceil=ceil, floor=floor, top=top, bot=bot,
                height=height, widthPct=width, posPct=posPct, volX=vx,
                breakTarget=top + height, now=inbox, floorPlan=atFloor)


def _f(v):
    return f"{v:,.6g}" if v < 100 else f"{v:,.0f}"


def lookup(sym, body=None):
    p = params(body)
    sym = str(sym or "").strip().upper().replace("KRW-", "").replace("-KRW", "")
    if not sym:
        return dict(ok=False, why="코인 이름(예: CT)을 넣어주세요")
    market = "KRW-" + sym
    names = dict(scanner.krw_markets())
    if market not in names:
        hit = [m for m, n in names.items() if n == sym or n.replace(" ", "") == sym.replace(" ", "")]
        if not hit:
            return dict(ok=False, why=f"{scanner.EX_NAME} 원화마켓에서 '{sym}'를 못 찾았어요")
        market = hit[0]
    rows = scanner.candles(market, p["tf"], min(200, p["look"] + 30))
    r = analyze(rows, p)
    r.update(market=market, name=names.get(market, market), tf=p["tf"])
    return r
