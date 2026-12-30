"""정각 사이 (들고 있으면 1분마다, 없으면 10분마다): 자동매매로 들고 있는 코인의 손절·지키는 선만 확인 (매수·나머지 판단은 매시간 alerts.py)"""
import time

import alerts
import coin_trade
import mine
import tl_trade
import day_trade
import swing_trade


def _backup(msgs):
    """지키미 등록·해제·매도가 있었으면 잠금 백업도 바로 새로 (기록이 날아가도 지키미 목록을 되살리게)"""
    if coin_trade.LIVE and not coin_trade.UP and any(k in m for m in msgs for k in ("관리 시작", "관리 해제", "관리 끝", "관리를 끝냈", "손절선을 평단")):
        try:
            import live_record
            live_record.main()
        except Exception as e:
            print("백업 건너뜀", type(e).__name__)


def _near(st):
    """12/29: 들고 있는 코인 중 정리선(손절·지키는 선) 1.5% 위 안쪽까지 온 게 있나 — 있으면 10초마다 다시 확인"""
    lines = []
    for it in st.get("auto", []):
        if it.get("state") == "hold" and it.get("entry"):
            e = float(it["entry"])
            pk = max(float(it.get("peakPx") or e), e)
            la, lp_ = (float(it.get("lockAt") or 5), float(it.get("lockPct") or 2)) if it.get("bear") else (7.0, 3.0)
            st_ = (e + float(it["p2"])) / 2 * 0.95 if it.get("bear") and it.get("p2") and not it.get("b2Done") else e * 0.95
            lines.append((it["market"], e * (1 + (lp_ + 1) / 100) if (not coin_trade.UP and pk >= e * (1 + la / 100)) else st_))
            if it.get("b2Id") and it.get("p2"):
                lines.append((it["market"], float(it["p2"])))  # 🐻 나머지 반 사질 자리 근처면 빨리 확인
            if it.get("lockId"):
                lines.append((it["market"], 9e18))      # +3% 지정가 걸어둔 중 → 계속 빨리
    for it in st.get("tlauto", []):
        if it.get("state") == "hold" and it.get("entry"):
            e = float(it["entry"])
            pk = max(float(it.get("peakPx") or e), e)
            lines.append((it["market"], e * (1 + tl_trade.LOCK_TO / 100) if pk >= e * (1 + tl_trade.LOCK_AT / 100) else e * (1 - tl_trade.STOP / 100)))
    for it in st.get("dayauto", []):
        if it.get("state") == "hold" and it.get("stopPx"):
            lines.append((it["market"], float(it["stopPx"])))
    for it in st.get("swauto", []):
        if it.get("state") == "hold" and it.get("entry"):
            lines.append((it["market"], swing_trade.line_of(it)[0]))
    if not lines:
        return False
    try:
        px = coin_trade._prices(sorted({m for m, _ in lines}))
    except Exception:
        return False
    return any(px.get(m) and px[m] <= ln * 1.015 for m, ln in lines)


def _pass(st, msgs):
    coin_trade.guard(st, msgs)
    tl_trade.guard(st, msgs)            # 12/26: 📐 추세선 실전 (손절 -3% · +5%→+2% · 10일)
    day_trade.guard(st, msgs)           # 12/27: ⚡ 단타 실전 (손절가 · 16시간)
    swing_trade.guard(st, msgs)         # 12/28: 📈 스윙 실전 (손절 · +8% 본절 · 최고가 -15% · 20일)


def main():
    st = alerts.load()
    msgs = []
    try:                  # 12/26: 내 코인 지키미 — 텔레그램 명령(관리·목록·해제) 읽기 + 등록한 코인 손절·본전·목표 확인
        mine.commands(st, msgs)
        mine.guard(st, msgs)
    except Exception as e:
        print("지키미 확인 실패", type(e).__name__, str(e)[:100])
    if not any(it.get("state") in ("hold", "buy") for it in st.get("auto", [])) and not tl_trade.active(st) and not day_trade.active(st) \
            and not swing_trade.active(st):
        if msgs or st.get("mine") or st.get("minePending"):
            alerts.save(st)
        for m in msgs:
            alerts.send(m)
        _backup(msgs)
        return 0 if mine.ON else 3   # 지키미가 켜져 있으면 1분마다 (명령에 빨리 답하게) · 꺼져 있고 봇 코인도 없으면 10분 쉼
    try:
        _pass(st, msgs)
        # 12/29 엉아: 정리선 근처면 1분 기다리지 않고 10초마다 5번 더 확인 (급하게 빠질 때 덜 밀려서 팔리게)
        for _ in range(5):
            if not _near(st):
                break
            time.sleep(10)
            _pass(st, msgs)
        st["guardErr"] = 0
    except Exception as e:
        print("1분 확인 실패", type(e).__name__)
        st["guardErr"] = int(st.get("guardErr") or 0) + 1
        if st["guardErr"] == 10:      # 10분 넘게 현재가 확인이 안 되면 한 번 알림 (매시 3분 확인은 따로 계속 돎)
            msgs.append(f"⚠️ {coin_trade.TAG}\n10분째 현재가 확인이 안 돼요 ({type(e).__name__}) · 매시 3분 확인은 계속 돌아요\n"
                        "들고 있는 코인이 많이 빠지고 있으면 앱에서 직접 확인해 주세요")
    alerts.save(st)
    for m in msgs:
        alerts.send(m + f"\n\n<a href=\"{alerts.APP}\">스캐너 열기</a>")
    if coin_trade.LIVE and not coin_trade.UP and any(k in m for m in msgs for k in ("💸", "✅ 매수 체결", "🎉", "관리 시작", "관리 해제", "관리 끝", "관리를 끝냈")):
        try:                      # 12/22: 사고팔았으면 바로 잠금 백업도 새로 (다음 실행이 예전 기록을 불러와도 정확히 되살리게)
            import live_record
            live_record.main()
        except Exception as e:
            print("백업 건너뜀", type(e).__name__)
    print(f"1분 확인: 정리 {len(msgs)}개")
    return 0


if __name__ == "__main__":
    raise SystemExit(main() or 0)
