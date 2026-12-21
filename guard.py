"""정각 사이 10분마다: 자동매매로 들고 있는 코인의 손절·지키는 선만 확인 (매수·나머지 판단은 매시간 alerts.py)"""
import alerts
import coin_trade


def main():
    st = alerts.load()
    if not any(it.get("state") == "hold" for it in st.get("auto", [])):
        return
    msgs = []
    try:
        coin_trade.guard(st, msgs)
    except Exception as e:
        print("10분 확인 실패", type(e).__name__)
        return
    alerts.save(st)
    for m in msgs:
        alerts.send(m + f"\n\n<a href=\"{alerts.APP}\">스캐너 열기</a>")
    print(f"10분 확인: 정리 {len(msgs)}개")


if __name__ == "__main__":
    main()
