"""정각 사이 (들고 있으면 1분마다, 없으면 10분마다): 자동매매로 들고 있는 코인의 손절·지키는 선만 확인 (매수·나머지 판단은 매시간 alerts.py)"""
import alerts
import coin_trade
import tl_trade


def main():
    st = alerts.load()
    if not any(it.get("state") in ("hold", "buy") for it in st.get("auto", [])) and not tl_trade.active(st):
        return 3          # 들고 있는 코인 없음 → 워크플로가 10분 쉬었다 다시 봄
    msgs = []
    try:
        coin_trade.guard(st, msgs)
        tl_trade.guard(st, msgs)            # 12/26: 📐 추세선 실전 (손절 -3% · +5%→+2% · 10일)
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
    if coin_trade.LIVE and not coin_trade.UP and any(k in m for m in msgs for k in ("💸", "✅ 매수 체결", "🎉")):
        try:                      # 12/22: 사고팔았으면 바로 잠금 백업도 새로 (다음 실행이 예전 기록을 불러와도 정확히 되살리게)
            import live_record
            live_record.main()
        except Exception as e:
            print("백업 건너뜀", type(e).__name__)
    print(f"1분 확인: 정리 {len(msgs)}개")
    return 0


if __name__ == "__main__":
    raise SystemExit(main() or 0)
