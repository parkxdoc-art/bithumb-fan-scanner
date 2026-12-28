"""빗썸 스캐너 웹 앱 (폰 화면) — 스윙 / 단타 / 백테스트

PC:     python3 app.py  →  브라우저에서 http://localhost:5000
Render: Start Command = gunicorn -w 1 --threads 4 -b 0.0.0.0:$PORT app:app
"""
import hashlib
import json
import csv
import io
import os
import threading
import time

import requests

from flask import Flask, Response, jsonify, request, send_from_directory

import box
import gap
import daytrade
import pump
import superpump
import paper
import sizing
import swing
import tl_alert
import scanner

HERE = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=None)

KINDS = {
    "swing": (swing.live, swing.live_params, swing.LIVE_DEFAULTS),
    "day": (daytrade.scan, daytrade.params, daytrade.DEFAULTS),
    "bt": (daytrade.backtest, daytrade.params, daytrade.DEFAULTS),
    "pump": (pump.study, pump.params, pump.DEFAULTS),
    "pumpscan": (pump.live, pump.live_params, pump.LIVE_DEFAULTS),
    "pumpbt": (pump.backtest, pump.bt_params, pump.BT_DEFAULTS),
    "compare": (pump.compare, pump.cmp_params, pump.CMP_DEFAULTS),
    "superbt": (superpump.backtest, superpump.params, superpump.DEFAULTS),
    "sizing": (sizing.backtest, sizing.params, sizing.DEFAULTS),
    "swingbt": (swing.backtest, swing.bt_params, swing.BT_DEFAULTS),
    "tlscan": (tl_alert.scan, tl_alert.scan_params, tl_alert.SCAN_DEFAULTS),
    "gapbt": (gap.backtest, gap.params, gap.DEFAULTS),
}
JOBS = {k: {"running": False, "done": 0, "total": 0, "msg": "대기", "error": None, "result": None} for k in KINDS}
LOCK = threading.Lock()


def _keepalive(st):
    """검색이 도는 동안 4분마다 자기 주소를 호출해서 무료 서버가 잠들지 않게 함"""
    url = os.environ.get("RENDER_EXTERNAL_URL")
    if not url:
        return
    while st["running"]:
        time.sleep(240)
        try:
            requests.get(url.rstrip("/") + "/api/ping", timeout=10)
        except Exception:
            pass


def _run(kind, body):
    st = JOBS[kind]
    threading.Thread(target=_keepalive, args=(st,), daemon=True).start()

    def prog(done, total, msg):
        st.update(done=done, total=total, msg=msg)
    try:
        fn, mk, _ = KINDS[kind]
        st["result"] = fn(mk(body), progress=prog) if kind in ("swing", "bt", "pump", "pumpscan", "pumpbt", "compare", "superbt", "sizing", "swingbt", "tlscan", "gapbt") else fn(mk(body))
        st.update(msg="완료", error=None)
    except Exception as e:
        st.update(msg="오류", error=str(e))
    finally:
        st["running"] = False


@app.get("/api/ping")
def ping():
    return jsonify(ok=True)


@app.get("/api/box")
def box_lookup():
    """코인 하나의 4시간봉 박스(천장·바닥)·현재 위치·손절/목표·자동주문값"""
    try:
        return jsonify(box.lookup(request.args.get("sym"), request.args.to_dict()))
    except Exception as e:
        return jsonify(ok=False, why="불러오기 실패: " + str(e))


@app.get("/")
def index():
    if not scanner.UPBIT:
        return send_from_directory(HERE, "index.html")
    return Response(_upbit_page(), mimetype="text/html")


TL_TAB = '  <button role="tab" data-k="tlscan" aria-selected="false">추세선</button>\n'
LIVE_LINK = '<p class="sub"><a href="/static/live.html" style="font-weight:700">🤖 실전매매 대시보드 →</a></p>\n'


def _upbit_page():
    """같은 화면을 업비트용으로: 이름·색·앱 바로가기만 바꿈"""
    with open(os.path.join(HERE, "index.html"), encoding="utf-8") as f:
        h = f.read()
    h = h.replace(LIVE_LINK, "")                         # 실전 대시보드는 빗썸 앱에만
    h = h.replace(TL_TAB, "")                            # 📐 추세선은 빗썸만 (12/25)
    h = h.replace("com.btckorea.bithumb", "com.dunamu.exchange")
    h = h.replace("https://m.bithumb.com/react/trade/order/${encodeURIComponent(String(sym || \"\").replace(/^KRW-/, \"\"))}-KRW",
                  "https://m.upbit.com/exchange?code=CRIX.UPBIT.KRW-${encodeURIComponent(String(sym || \"\").replace(/^KRW-/, \"\"))}")
    h = h.replace("빗썸", "업비트").replace("빗각 스캐너", "업비트 빗각 스캐너").replace("업비트 업비트", "업비트")
    h = h.replace("--g:#2f6b4f", "--g:#093687").replace("--gl:#eaf4ee", "--gl:#e8eef9")
    h = h.replace('content="#2f6b4f"', 'content="#093687"')
    h = h.replace("/static/icon-", "/static/upbit-icon-")
    h = h.replace("<b>급등주 최종 규칙</b> — 거래대금 7일 평균 2배↑ + RSI 60↑ + 경고 없음 + <b>24h 거래대금 30억↑</b>인 코인을 <b>지정가 종가 -2%</b>(눌릴 때)로 사요.",
                  "<b>급등주 업비트 규칙 (12/21 X6)</b> — 거래대금 7일 평균 2배↑ + RSI 60↑ + 경고 없음 + <b>24h 거래대금 50억↑</b> + 볼린저폭 12% 미만 + "
                  "<b>비트코인이 1시간 EMA 위 · 20일선 위</b>(하락장엔 쉼) + <b>3시간 안에 6%↑ 이미 오른 건 안 삼</b>. <b>지정가 종가 -2%</b>(눌릴 때)로 사요. 금액은 보통 50만 원, RSI 70↑ 강한 신호는 100만 원. <b>+10%에서 절반 팔고</b>, 나머지는 산 가격 아래로 오면 정리 · +15%에 나머지 익절. "
                  "1년 백테스트(12/21, 그때 거래대금 상위 60위 기준): 118번 · 승률 51% · +122만 · 최대 손실 구간 -19만 · 번돈/잃은돈 2.23 (모의로 확인 중).", 1)
    h = h.replace("· 최근 6시간 거래량이 하루 평균의 0.8배 미만이면(힘 빠지는 중) 안 사요<br>· 미국 CPI·고용보고서·FOMC 발표 24시간 전~6시간 후엔 안 사고, 발표 1시간 전에 들고 있으면 정리해요<br>· 한 번 <b>150만 원</b>, 동시에 <b>2개</b>까지 사요<br>· 🔒 <b>+7%까지 오르면</b> 그 뒤엔 <b>+3% 아래로 오면 정리</b> (수익 지키기) · +15%면 익절<br>· 1년 백테스트(12/21, 그때 거래대금 상위 60위 기준 · 150만×2 · 12~15시도): 95번, 승률 48%, +256만 원, 가장 크게 잃은 구간 -40만 원, 4구간 모두 플러스 (모의·소액 실전으로 확인 중)", "· 미국 CPI·고용보고서·FOMC 발표 24시간 전~6시간 후엔 안 사고, 발표 1시간 전에 들고 있으면 정리해요 (업비트 1년: 최대 손실 구간 -60만→-45만, 수익은 +118만→+119만)")
    h = h.replace("1년 백테스트(12/21): 95번, 승률 약 48%, +256만 원 (150만 원 × 2칸 · 지정가 -2% · 30억↑ · 12~15시도 · +7% 넘으면 +3% 지키기)", "업비트 1년 백테스트(12/21 X6): 118번, 승률 약 51%, +122만 원 (비트 상승 흐름일 때만 · +10% 절반 · 나머지 본전 지키며 +15%)")
    h = h.replace("const PUMP_AMT = 1500000, PUMP_BIG = 1500000, PUMP_MAX = 2;", "const PUMP_AMT = 500000, PUMP_BIG = 1000000, PUMP_MAX = 99;").replace("const PUMP_MIDREST = false;", "const PUMP_MIDREST = true;").replace("const DAY_TO = 23;", "const DAY_TO = 19;").replace("· 평일 <b>6~23시</b>에 사요 (12/21: 낮 12~15시도 삼 · 주말은 쉼)", "· 평일 <b>6~12시, 15~23시</b>에만 사요").replace("12시간 +3% 확인 · 익절 +15%대로 가요", "12시간 +3% 확인 · +10%에서 절반 · 익절 +15%대로 가요")
    h = h
    h = h.replace("주문유형 '자동'</b>", "주문유형 '예약-지정가'</b>")  # 박스 탭: 업비트 손절 예약 주문 이름
    # 스윙: 업비트 규칙 12/21 S9c (빗썸 승률형 + 비트 20일선 위 + 다음 날 확인 + +5% 본절)
    h = h.replace("비트코인이 50일선보다 <b>0~10% 위</b>", "비트코인이 50일선보다 <b>0~10% 위</b> + <b>20일선 위</b> · 신호 <b>다음 날 종가가 더 높게 마감</b>해야 그다음 날 주문 (업비트 규칙)", 1)
    h = h.replace("· 정리: 산 뒤 <b>+8% 가면 손절선을 산 가격으로</b> 올리고, <b>최고가 대비 -15%</b> 또는 <b>20일째</b> 마감에 정리<br>· 2년 백테스트(코인 150개): 42번, 승률 79% (진짜 수익 26 · 본전 7 · 손실 9), +159만 원, 가장 크게 잃은 구간 -15만 원 (한 번 50만 원)",
                  "· 정리: 산 뒤 <b>+5% 가면 손절선을 산 가격으로</b> 올리고, <b>최고가 대비 -15%</b> 또는 <b>20일째</b> 마감에 정리<br>· 업비트 2년 백테스트(12/21, 그때 거래대금 순위 기준): 37번, 승률 78%, +76만 원, 가장 크게 잃은 구간 -18만 원 (한 번 50만 원) · 기회가 적어요(한 달 1~2번) · 모의로 확인 중", 1)
    h = h.replace('desc: "한 번 50만 · 기본형 + 산 뒤 +8% 가면 손절선을 산 가격으로 · 복리", base: 500000, big: 500000, be: 8}',
                  'desc: "한 번 50만 · 기본형 + 산 뒤 +5% 가면 손절선을 산 가격으로 · 복리 (업비트 규칙)", base: 500000, big: 500000, be: 5}', 1)
    h = h.replace('<section data-p="day">\n<div class="card">',
                  '<section data-p="day">\n<div class="card">\n  <p class="note" style="margin-top:0"><b>단타 업비트 규칙</b> — 빗썸 단타 규칙 + '
                  '<b>낮 12~16시 알림은 비트코인 1시간봉이 EMA20보다 2% 이상 위일 때만</b> 사요. '
                  '업비트 1년: 67번 · 승률 70% · +53만 원 · 가장 크게 잃은 구간 -4.8만 원 (한 번 50만 원)</p>', 1)
    note = ('<div class="card" style="border-color:#093687;background:#e8eef9"><b style="color:#093687">업비트 버전 (시험 중)</b>'
            '<p class="note" style="margin:6px 0 0"><b>급등주</b>는 업비트 데이터로 다시 맞춘 규칙(종가 -2% 지정가 + 볼린저폭 12 미만)이에요. '
            '<b>단타</b>는 빗썸 규칙에 업비트용 낮 시간 조건(12~16시는 비트코인이 강할 때만)을 더했어요. <b>스윙</b>은 업비트용(12/21: 비트 20일선 위 + 다음 날 확인 + +5% 본절)이에요. '
            '2~4주 동안은 실제 매수 말고 <b>모의매수</b>로만 지켜봐요.</p></div>')
    h = h.replace('<div class="seg" role="tablist">', note + '\n<div class="seg" role="tablist">', 1)
    return h


@app.get("/static/<path:name>")
def static_file(name):
    if name == "manifest.json" and scanner.UPBIT:
        with open(os.path.join(HERE, "static", name), encoding="utf-8") as f:
            m = json.load(f)
        m.update(name="업비트 빗각 스캐너", short_name="업비트스캐너", theme_color="#093687")
        for ic in m.get("icons", []):
            ic["src"] = ic["src"].replace("/static/icon-", "/static/upbit-icon-")
        return Response(json.dumps(m, ensure_ascii=False), mimetype="application/manifest+json")
    return send_from_directory(os.path.join(HERE, "static"), name)


@app.get("/sw.js")
def service_worker():
    r = send_from_directory(os.path.join(HERE, "static"), "sw.js")
    r.headers["Service-Worker-Allowed"] = "/"
    return r


@app.post("/api/run/<kind>")
def run(kind):
    if kind not in KINDS:
        return jsonify(ok=False, msg="알 수 없는 작업"), 404
    with LOCK:
        if any(j["running"] for j in JOBS.values()):
            return jsonify(ok=False, msg="다른 검색이 진행 중이에요. 끝난 뒤 다시 눌러주세요."), 409
        JOBS[kind].update(running=True, done=0, total=0, msg="시작", error=None)
    body = request.get_json(silent=True) or {}
    threading.Thread(target=_run, args=(kind, body), daemon=True).start()
    return jsonify(ok=True)


@app.get("/api/status/<kind>")
def status(kind):
    if kind not in KINDS:
        return jsonify(ok=False), 404
    j = JOBS[kind]
    return jsonify({**j, "result": None if j["running"] else j["result"]})


@app.post("/api/paper/check")
def paper_check():
    body = request.get_json(silent=True) or {}
    try:
        return jsonify(paper.check(body.get("trades") or []))
    except Exception as e:
        return jsonify(error=str(e), results=[]), 500


@app.get("/api/defaults/<kind>")
def defaults(kind):
    if kind not in KINDS:
        return jsonify(ok=False), 404
    d = dict(KINDS[kind][2])
    d["_ver"] = hashlib.sha1(json.dumps(d, sort_keys=True, default=str).encode()).hexdigest()[:10]
    return jsonify(d)


@app.after_request
def no_cache(resp):
    resp.headers["Cache-Control"] = "no-store"     # 폰 브라우저가 옛 화면·옛 기본값을 쓰지 않게
    return resp


def settings_line(p, coins=None, data_from=None):
    if not p:
        return []
    on = lambda k: "켬" if p.get(k) else "끔"
    return [f"설정: 한 번 {int(p.get('invest') or 0):,}원 · {p.get('tf')}분봉 · 기간 {p.get('days')}일 · 상위 {p.get('topN')}개 · 손익비 {p.get('rr')} · 최대보유 {p.get('maxBars')}봉"
            f" · 손절 {'봉저점-ATR×' + str(p.get('stopAtr', 0)) if p.get('barStop') else 'ATR×' + str(p.get('atrMult'))} · 돌파진입 {on('breakEntry')}"
            f" · 저녁제외 {on('skipEvening')} · 수수료 {p.get('feePct')}% · 슬리피지 {p.get('slipPct')}%"
            f" · 신호 돌파 {on('useBreak')}/빗각 {on('useFan')}/VWAP {on('useVwap')} · BTC필터 {on('useBtc1h')}"
            f" · 좋은차트 {int(p.get('investBig') or 0):,}원(BTC1시간 EMA+{p.get('bigBtcGap')}%) · 총투자금 {int(p.get('capital') or 0):,}원 · BTC1시간 EMA {p.get('minBtcGap')}% 이상만 · 추격제외 {p.get('maxRsBtc')}%p · 일봉과열 {p.get('maxDGap') or '끔'} · 4시간과열 {p.get('maxH4Gap') or '끔'} · 거래량식음 {p.get('minVolTrend') or '끔'} · 피보눌림 {str(p.get('fibLook')) + '봉 ' + str(p.get('fibMin')) + '~' + str(p.get('fibMax')) if p.get('fibLook') else '끔'} · 피보목표 {p.get('fibTarget') or '끔'} · 5일선 {'켬' if p.get('useSma5D') else '끔'} · 코인거래대금 {p.get('minVolRatio') or '끔'}배↑ · 비트강도대체 {p.get('altVolRatio') or '끔'}배↑ · 급등추종 {('켬(거래대금 ' + str(p.get('momoVol')) + '배·RSI ' + str(p.get('momoRsi')) + '·손절 ' + str(p.get('momoStop')) + '%·추적 ' + str(p.get('momoTrail')) + '%)') if p.get('useMomo') else '끔'} · 매수 {('지정가 +' + str(p.get('limitBuffer')) + '%') if p.get('limitEntry') else '시장가'} · 같은시각 {p.get('maxPerBar') or '제한없음'} · 하루손절중단 {p.get('dayStops') or '끔'} · 매매시간 {p.get('hourFrom')}~{p.get('hourTo')}시 · 주말 {'쉼' if p.get('weekendOff') else '매매'} · 밤정리 {str(p.get('flatHour')) + '시' if p.get('flatHour') else '끔'} · 동시보유 {p.get('maxOpen') or '제한없음'}"
            f" · VWAP 시작 후 {p.get('vwapWarm')}시간 쉼 · 24h 변동폭 {p.get('minRange24')}% 이상 · BTC일봉필터 {on('useBtcD')} · 코인일봉필터 {on('useCoinD')}"
            f" · 실제 검사 코인 {coins}개 · 매매 가능 시작 {data_from}"]


def _csv(header, rows, name, top=None, pre=None):
    buf = io.StringIO()
    w = csv.writer(buf)
    if top:
        w.writerow(top)
    if pre:                      # 앞에 붙이는 요약 표 (예: 단타 실험 비교)
        w.writerows(pre)
        w.writerow([])
    w.writerow(header)
    w.writerows(rows)
    return Response("﻿" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={name}"})


CMP_HEAD = ["실험(청산 방식)", "매매", "이긴 비율%", "총 손익(원)", "가장 크게 잃은 구간(원)", "번돈/잃은돈",
            "앞쪽 절반(원)", "뒤쪽 절반(원)", "큰 수익 5번 빼면(원)", "체결 0.25% 더 나쁘면(원)",
            "1구간 3달(원)", "2구간 3달(원)", "3구간 3달(원)", "4구간 3달(원)"]


def _cmp_rows(res):
    v = res.get("exitCompare") or []
    if not v:
        return None
    return [CMP_HEAD] + [[x["name"], x["trades"], round(x["winRate"], 1), round(x["totalWon"]), round(x["maxDDWon"]),
                          _r(x["pfWon"]), round(x["firstWon"]), round(x["secondWon"]),
                          round(x.get("noTop5", 0)), round(x.get("stressWon", 0))] + list(x.get("quarters", []))
                         for x in v]


def _r(v, n=2):
    return "" if v is None else round(v, n)


@app.get("/api/csv/<kind>")
def csv_out(kind):
    if kind == "pump":
        res = (JOBS.get("pump") or {}).get("result") or {}
        p = res.get("params") or {}
        top = [f"급등 분석: 기간 {p.get('days')}일 · 코인 {res.get('coins')}개 · 급등 = {p.get('pumpHours')}시간 안에 +{p.get('pumpPct')}% (그 전 -{p.get('maxDrop')}% 안 깨짐)"
               f" · 표본 {res.get('samples')}개 · 평소 급등 확률 {_r(res.get('baseRate'))}% (앞 {_r(res.get('baseA'))}% / 뒤 {_r(res.get('baseB'))}%) · 평소 급락 확률 {_r(res.get('dumpRate'))}% · 급등 {res.get('eventCount')}번"]
        rows = [[t["feature"], t["bin"], t["samples"], t["pumps"], _r(t["rate"]), _r(t["lift"]), _r(t["liftA"]), _r(t["liftB"]),
                 t.get("dumps", ""), _r(t.get("dumpRate")), _r(t.get("edge")), _r(t.get("edgeA")), _r(t.get("edgeB"))]
                for t in res.get("combos", []) + res.get("table", [])]
        rows.append([])
        rows.append(["급등 목록(큰 순)", "코인", "시작 시각", "최고 상승%", "그 전 최대 하락%", "걸린 시간"])
        for e in res.get("events", []):
            rows.append(["", e["name"], e["time"], _r(e["gain"]), _r(e["dip"]), e["hours"]])
        return _csv(["특징", "구간", "표본", "급등", "급등확률%", "배수", "앞쪽 배수", "뒤쪽 배수",
                     "급락", "급락확률%", "방향점수(%p)", "앞쪽 방향점수", "뒤쪽 방향점수"], rows, "pump_study.csv", top)
    if kind == "sizing":
        res = (JOBS.get("sizing") or {}).get("result") or {}
        p = res.get("params") or {}
        top = [f"금액 나누기 백테스트 (단타+급등주 한 통장): 기간 {p.get('days')}일 · 총 {int(p.get('capital') or 0):,}원 · 기본 {int(p.get('base') or 0):,}원 · 좋은 신호 {int(p.get('big') or 0):,}원 · 남은 돈이 모자라면 남은 만큼만(5만 원 미만이면 안 삼) · 단리와 복리(손익을 통장에 더하고 금액을 통장에 비례해 조정) 둘 다 · 앞뒤 기준일 {res.get('mid')}"]
        rows = [[("[복리] " if v.get("compound") else "[단리] ") + v["name"], v["trades"], v["goodTrades"], v["partial"], v["skipped"], round(v["winRate"], 1), round(v["totalWon"]), _r(v["retPct"]),
                 round(v.get("finalBank", 0)), round(v["maxDDWon"]), _r(v.get("maxDDPct")), round(v["firstWon"]), round(v["secondWon"]), v["dayTrades"], round(v["dayWon"]), v["pumpTrades"], round(v["pumpWon"]), round(v["avgAmount"])]
                for v in res.get("plans", []) + res.get("plansC", [])]
        return _csv(["금액 방식", "매매", "좋은 신호(큰 금액)", "남은 돈만 산 매매", "못 산 신호", "이긴 비율%", "총 손익(원)", "300만 원 대비%", "1년 뒤 통장(원)",
                     "가장 크게 잃은 구간(원)", "그때 통장 대비%", "앞쪽 절반(원)", "뒤쪽 절반(원)", "단타 매매", "단타 손익(원)", "급등주 매매", "급등주 손익(원)", "평균 매수 금액(원)"],
                    rows, "sizing_backtest.csv", top)
    if kind == "swingbt":
        res = (JOBS.get("swingbt") or {}).get("result") or {}
        p = res.get("params") or {}
        top = [f"스윙 백테스트 (일봉): 기간 {p.get('days')}일 · {res.get('poolNote') or ''} · 신호는 그날 거래대금 상위 {p.get('topN')}위 안만 · 코인 {res.get('coins')}개 · 신호 날 거래대금 {int((p.get('minVal') or 0) / 1e8)}억↑"
               f" · 지정가 종가+{p.get('limitBuffer')}% {p.get('limitWait')}일 유지 · 손절 = 최근 {p.get('lowLook')}일 최저가 -{p.get('lowBuf')}% (매수가에서 {p.get('maxStop')}%보다 멀면 안 삼)"
               f" · 익절 없음 · 최대 {p.get('maxHold')}일 · 한 번 {int(p.get('invest') or 0):,}원 · 총 {int(p.get('capital') or 0):,}원 · 수수료 {p.get('feePct')}% · 슬리피지 {p.get('slipPct')}% · 재매수 대기 {p.get('cooldown')}일 · 앞뒤 기준일 {res.get('mid')}"]
        rows = [[v["name"], v["trades"], round(v["winRate"], 1), round(v["totalWon"]), round(v["maxDDWon"]), _r(v["pfWon"]),
                 round(v["firstWon"]), round(v["secondWon"]), v["misses"], " / ".join(f"{k} {n}" for k, n in v["exits"].items()),
                 round(v.get("noTop5", 0)), round(v.get("stressWon", 0)), v.get("avgDays"), _r(v.get("avgWinPct")), _r(v.get("avgLossPct")), _r(v.get("bestPct")), _r(v.get("retDD"))]
                + list(v.get("quarters", [])) for v in res.get("variants", [])]
        rows.append([])
        for k2, v2 in list((res.get("entries") or {}).items()) + list((res.get("exitNames") or {}).items()):
            rows.append([v2])
        rows.append([])
        ls = res.get("lossStudy") or {}
        rows.append([f"손절 원인 찾기: {ls.get('name')} · 매매 {ls.get('trades')}번 · 총 {round(ls.get('total') or 0)}원 (앞 {round(ls.get('a') or 0)} / 뒤 {round(ls.get('b') or 0)})"])
        rows.append(["안 샀다면 (빠지는 매매가 앞·뒤 모두 손해였던 것)", "빠지는 매매", "빠지는 매매 승률%", "빠지는 매매 손익(원)",
                     "남는 매매", "남는 총 손익(원)", "앞쪽(원)", "뒤쪽(원)"])
        for c in ls.get("cuts", []):
            rows.append([c["rule"], c["removed"], _r(c["removedWin"], 1), round(c["removedWon"]), c["left"],
                         round(c["total"]), round(c["a"]), round(c["b"])])
        rows.append([])
        rows.append(["특징별 구간", "구간", "매매", "승률%", "손익(원)", "앞쪽(원)", "뒤쪽(원)"])
        for b in ls.get("bins", []):
            rows.append([b["feature"], b["bin"], b["n"], _r(b["win"], 1), round(b["won"]), round(b["a"]), round(b["b"])])
        rows.append([])
        fk = list(swing.SW_EDGES)
        rows.append([f"매매 기록: {res.get('tradesName')}", "신호일", "산 날", "판 날", "산 가격", "판 가격", "손절선", "결과", "보유(일)",
                     "수익률%", "손익(원)", "보유중 최고%"] + fk)
        for t in res.get("trades", []):
            ft = t.get("feat") or {}
            rows.append([t["name"], t["signalTime"], t["entryTime"], t["exitTime"], t["entry"], round(t["exit"], 8), round(t["stop"], 8), t["why"], t["bars"],
                         _r(t["pct"]), round(t["won"]), _r(t["peakPct"])] + [_r(ft.get(k)) for k in fk])
        return _csv(["사는 방법 · 파는 방법", "매매", "이긴 비율%", "총 손익(원)", "가장 크게 잃은 구간(원)", "번돈/잃은돈",
                     "앞쪽 절반(원)", "뒤쪽 절반(원)", "지정가 취소", "청산 종류", "큰 수익 5번 빼면(원)", "체결 1% 더 나쁘면(원)",
                     "평균 보유(일)", "이긴 매매 평균%", "진 매매 평균%", "최고 수익%", "총손익÷최대손실"]
                    + [f"{q} 구간(원)" for q in res.get("quarterNames", [])], rows, "swing_backtest.csv", top)
    if kind in ("pumpbt", "superbt"):
        res = (JOBS.get(kind) or {}).get("result") or {}
        p = res.get("params") or {}
        top = [f"{'초급등' if kind == 'superbt' else '급등주 기준'} 백테스트: 기간 {p.get('days')}일 · {res.get('poolNote') or ''} 중 코인 {res.get('coins')}개{(' (큰 코인 ' + str(res.get('skipped')) + '개는 일봉으로 먼저 제외)') if res.get('skipped') else ''} · {'바닥에서 거래량 폭발 + 양봉 · 슬리피지 ' + str(p.get('slipPct')) + '% · 신호 때 24h 거래대금 ' + str(int((p.get('minVal24') or 0) / 1e4)) + '만원↑' if kind == 'superbt' else '거래대금 2배↑+RSI 60↑+경고 없음'} · 지정가·시간 등은 각 방법 이름의 규칙대로 (지정가 {p.get('limitWait')}시간 유지)"
               f" · 한 번 {int(p.get('invest') or 0):,}원 · 총 {int(p.get('capital') or 0):,}원 · 수수료 {p.get('feePct')}% · 평일 {p.get('hourFrom')}~{p.get('hourTo')}시 · 주말은 쉼(W 시험만 주말 포함) · 같은 코인 {p.get('cooldown')}시간 쉼 · 앞뒤 기준일 {res.get('mid')}"]
        rows = [[v["name"], v["trades"], round(v["winRate"], 1), round(v["totalWon"]), round(v["maxDDWon"]), _r(v["pfWon"]),
                 round(v["firstWon"]), round(v["secondWon"]), v["misses"], " / ".join(f"{k} {n}" for k, n in v["exits"].items()),
                 round(v.get("noTop5", 0)), round(v.get("stressWon", 0))] + list(v.get("quarters", []))
                for v in res.get("variants", [])]
        rows.append([])
        ls = res.get("lossStudy") or {}
        if kind == "superbt":
            fk = list(pump.EDGES) + list(pump.EXTRA_EDGES) + list(superpump.SP_EDGES)
            vs = res.get("variants", [])
            rows = [r + [v.get("bigWins")] for r, v in zip(rows, vs)]
            rows.append([])
            rows.append([f"손절 원인 찾기: {ls.get('name')} · 매매 {ls.get('trades')}번 · 총 {round(ls.get('total') or 0)}원 (앞 {round(ls.get('a') or 0)} / 뒤 {round(ls.get('b') or 0)})"])
            rows.append(["안 샀다면 (빠지는 매매가 앞·뒤 모두 손해였던 것)", "빠지는 매매", "빠지는 매매 승률%", "빠지는 매매 손익(원)",
                         "남는 매매", "남는 총 손익(원)", "앞쪽(원)", "뒤쪽(원)"])
            for c in ls.get("cuts", []):
                rows.append([c["rule"], c["removed"], _r(c["removedWin"], 1), round(c["removedWon"]), c["left"],
                             round(c["total"]), round(c["a"]), round(c["b"])])
            rows.append([])
            rows.append(["특징별 구간", "구간", "매매", "승률%", "손익(원)", "앞쪽(원)", "뒤쪽(원)"])
            for b in ls.get("bins", []):
                rows.append([b["feature"], b["bin"], b["n"], _r(b["win"], 1), round(b["won"]), round(b["a"]), round(b["b"])])
            rows.append([])
            rows.append([f"매매 기록: {res.get('tradesName')}", "신호봉", "산 시각", "판 시각", "산 가격", "판 가격", "결과", "보유(시간)",
                         "수익률%", "손익(원)", "보유중 최고%"] + fk)
            for t in res.get("trades", []):
                ft = t.get("feat") or {}
                rows.append([t["name"], t["signalTime"], t["entryTime"], t["exitTime"], t["entry"], round(t["exit"], 8), t["why"], t["bars"],
                             _r(t["pct"]), round(t["won"]), _r(t["peakPct"])] + [_r(ft.get(k)) for k in fk])
            return _csv(["파는 방법", "매매", "이긴 비율%", "총 손익(원)", "가장 크게 잃은 구간(원)", "번돈/잃은돈",
                         "앞쪽 절반(원)", "뒤쪽 절반(원)", "지정가 취소", "청산 종류", "큰 수익 5번 빼면(원)", "체결 1% 더 나쁘면(원)"]
                        + [f"{q} 구간(원)" for q in res.get("quarterNames", [])] + ["+20%↑ 매매 수"],
                        rows, "superpump_backtest.csv", top)
        rows.append([])
        rows.append([f"손절 원인 찾기: {ls.get('name')} · 매매 {ls.get('trades')}번 · 총 {round(ls.get('total') or 0)}원 (앞 {round(ls.get('a') or 0)} / 뒤 {round(ls.get('b') or 0)})"])
        rows.append(["안 샀다면 (빠지는 매매가 앞·뒤 모두 손해였던 것)", "빠지는 매매", "빠지는 매매 승률%", "빠지는 매매 손익(원)",
                     "남는 매매", "남는 총 손익(원)", "앞쪽(원)", "뒤쪽(원)"])
        for c in ls.get("cuts", []):
            rows.append([c["rule"], c["removed"], _r(c["removedWin"], 1), round(c["removedWon"]), c["left"],
                         round(c["total"]), round(c["a"]), round(c["b"])])
        rows.append([])
        rows.append(["특징별 구간", "구간", "매매", "승률%", "손익(원)", "앞쪽(원)", "뒤쪽(원)"])
        for b in ls.get("bins", []):
            rows.append([b["feature"], b["bin"], b["n"], _r(b["win"], 1), round(b["won"]), round(b["a"]), round(b["b"])])
        rows.append([])
        fk = list(pump.EDGES) + list(pump.EXTRA_EDGES)
        rows.append([f"매매 기록: {res.get('tradesName') or res.get('bestName')}", "신호봉", "산 시각", "판 시각", "산 가격", "판 가격", "결과", "보유(시간)",
                     "수익률%", "손익(원)", "거래대금배수", "RSI", "보유중 최고%", "판 뒤 24시간 최고%(산 값 기준)", "판 뒤 3일 최고%(산 값 기준)"] + fk)
        for t in res.get("trades", []):
            ft = t.get("feat") or {}
            rows.append([t["name"], t["signalTime"], t["entryTime"], t["exitTime"], t["entry"], round(t["exit"], 8), t["why"], t["bars"],
                         _r(t["pct"]), round(t["won"]), _r(t["volRatio"]), _r(t["rsi"], 1), _r(t["peakPct"]),
                         _r(t.get("aft24")) if t.get("aft24") is not None else "", _r(t.get("aft72")) if t.get("aft72") is not None else ""]
                        + [_r(ft.get(k)) for k in fk])
        return _csv(["파는 방법", "매매", "이긴 비율%", "총 손익(원)", "가장 크게 잃은 구간(원)", "번돈/잃은돈",
                     "앞쪽 절반(원)", "뒤쪽 절반(원)", "지정가 취소", "청산 종류", "큰 수익 5번 빼면(원)", "체결 0.25% 더 나쁘면(원)"]
                    + [f"{q} 3달(원)" for q in res.get("quarterNames", [])], rows, "pump_backtest.csv", top)
    if kind == "btexits":
        res = (JOBS.get("bt") or {}).get("result") or {}
        rows = [[v["name"], v["trades"], round(v["winRate"], 1), round(v["totalWon"]), round(v["maxDDWon"]),
                 _r(v["pfWon"]), round(v["firstWon"]), round(v["secondWon"]),
                 round(v.get("noTop5", 0)), round(v.get("stressWon", 0))] + list(v.get("quarters", []))
                for v in res.get("exitCompare", [])]
        top = settings_line(res.get("params"), res.get("coins"), res.get("dataFrom"))
        if res.get("poolNote"):
            top = [f"코인 후보: {res['poolNote']} · 신호는 전날 거래대금 상위 {(res.get('params') or {}).get('topN')}위 안만 (지금 순위 편향 제거)"] + top
        rows.append([])
        rows.append(["시간대·요일 (시간·요일·비트강도 제한 없이 돌린 결과)", "매매", "10만원당 평균(원)", "총 손익(원)",
                     "비트코인 1시간 평균 등락%", "비트코인 오른 비율%"])
        for v in res.get("hourTable", []) + res.get("dayTable", []):
            rows.append([v["label"], v["trades"], _r(v["per100k"], 0), round(v["won"]), _r(v["btcAvg"], 3), _r(v["btcUp"], 1)])
        return _csv(["청산 방식", "매매", "이긴 비율%", "총 손익(원)", "가장 크게 잃은 구간(원)", "번돈/잃은돈",
                     "앞쪽 절반(원)", "뒤쪽 절반(원)", "큰 수익 5번 빼면(원)", "체결 0.25% 더 나쁘면(원)",
                     "1구간 3달(원)", "2구간 3달(원)", "3구간 3달(원)", "4구간 3달(원)"], rows, "exit_compare.csv", top)
    job = JOBS.get(kind) or {}
    res = job.get("result") or {}
    if not res:
        why = ("아직 검색 중이에요. 끝난 뒤 다시 저장해주세요." if job.get("running") else
               "저장된 결과가 없어요. 서버가 잠들었거나 다시 배포돼서 결과가 지워졌을 수 있어요. 다시 실행해주세요.")
        return _csv([why], [], f"{kind}_empty.csv")
    if kind == "swing":
        return _csv(["검색시각", "신호일", "코인", "심볼", "최종 규칙 통과", "남은 주문일", "신호날 종가", "지정가(진입가)", "손절가", "손절%",
                     "거래량배수", "20일선거리%", "7일등락%", "거래대금(억)", "RSI", "지금가", "못 맞춘 조건"],
                    [[res.get("time"), r["signalTime"], r["name"], r["symbol"], "통과" if r["ok"] else "", r["daysLeft"], r["close"],
                      round(r["limit"], 8), round(r["stop"], 8), _r(r["stopPct"]), _r(r["volRatio"]), _r(r["gap20"]), _r(r["chg7"]),
                      round(r["value"] / 1e8), _r(r["rsi"], 1), r.get("now") or "",
                      " / ".join(c["text"] for c in r["checks"] if not c["ok"])] for r in res.get("rows", [])], "swing_scan.csv")
    if kind == "day":
        return _csv(["검색시각", "신호", "신호봉", "코인", "심볼", "종가", "VWAP", "VWAP거리%", "거래량배수",
                     "RSI", "ATR", "매수금액", "손절가", "목표가"],
                    [[res.get("time"), r["status"] or "관망", r["signalTime"] or "", r["name"], r["symbol"],
                      r["close"], r["vwap"], _r(r["vwapDist"]), _r(r["rvol"]), _r(r["rsi"], 1), r["atr"],
                      r.get("amount") or "", r["stop"], r["target"]] for r in res.get("rows", [])], "day_scan.csv")
    if kind == "bt":
        yn = lambda v: "" if v is None else ("상승" if v else "하락")
        return _csv(["코인", "신호", "신호봉", "진입시각", "청산시각", "진입가", "손절가", "목표가", "청산가",
                     "결과", "보유봉", "수익률%", "손익(원)", "수수료빼기전(원)", "R", "비용전R",
                     "BTC일봉", "BTC일봉EMA거리%", "BTC1시간", "BTC1시간EMA거리%", "코인일봉", "코인일봉EMA거리%",
                     "코인4시간", "코인4시간EMA거리%", "거래량배수", "RSI", "VWAP거리%", "EMA9-20거리%",
                     "ATR%", "손절폭%", "빗각이탈횟수", "빗각거리%", "24h등락%", "24h변동폭%", "신호시각(시)", "보유중최고R", "보유중최저R", "청산후24봉최고R", "청산후24봉최저R", "투자금(원)", "좋은차트", "요일", "알림시각(시)", "비트코인대비강도%", "시장폭%", "볼린저폭%", "20봉고점거리%", "거래량추세"],
                    [[t["name"], t["setup"], t["signalTime"], t["entryTime"], t["exitTime"], t["entry"],
                      t["stop"], t["target"], t["exit"], t["why"], t["bars"], _r(t["pct"], 3), round(t.get("won", 0)), round(t.get("grossWon", 0)),
                      _r(t["r"]), _r(t.get("grossR")),
                      yn(t.get("btcDUp")), _r(t.get("btcDGap")), yn(t.get("btcH1Up")), _r(t.get("btcH1Gap")),
                      yn(t.get("coinDUp")), _r(t.get("coinDGap")), yn(t.get("coinH4Up")), _r(t.get("coinH4Gap")),
                      _r(t.get("rvol")), _r(t.get("rsi"), 1), _r(t.get("vwapGap")), _r(t.get("emaGap"), 3),
                      _r(t.get("atrPct"), 3), _r(t.get("stopPct")), t.get("fanBreaks", ""), _r(t.get("fanGap")),
                      _r(t.get("chg24h")), _r(t.get("range24h")), t.get("hour", ""),
                      _r(t.get("mfe")), _r(t.get("mae")), _r(t.get("aftHi")), _r(t.get("aftLo")),
                      round(t.get("amount", 0)), "예" if t.get("big") else "",
                      t.get("weekday", ""), t.get("alertHour", ""), _r(t.get("rsBtc")), _r(t.get("breadth"), 1),
                      _r(t.get("bbWidth")), _r(t.get("toHigh20")), _r(t.get("volTrend"))]
                     for t in res.get("trades", [])], "backtest_trades.csv",
                    settings_line(res.get("params"), res.get("coins"), res.get("dataFrom")), pre=_cmp_rows(res))
    return jsonify(ok=False), 404


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
