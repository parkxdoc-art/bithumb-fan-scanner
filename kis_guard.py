"""국장 정각 사이 1분 확인 (12/22): 한투 자동매매로 산 종목이 체결되면 바로 +3% 익절 주문, 손절선은 1분마다 확인
- 평일 9:00~15:20, 그날 매시 3분 확인이 장 열림을 확인한 뒤에만 · 들고 있는 종목이나 체결 기다리는 주문이 없으면 3을 돌려줌(워크플로가 10분 쉼)
- 사는 것·내일 계획·15시 정리는 매시 3분 krx_alerts.py가 함
"""
from datetime import datetime

import kis_trade
import krx
import krx_alerts


def main():
    now = datetime.now(krx.KST).replace(tzinfo=None)
    st = krx_alerts.load()
    rc = kis_trade.guard(st, now)
    if rc != 3:
        krx_alerts.save(st)
        try:                  # 12/22: 체결·매도로 기록이 바뀌었으면 잠금 백업도 새로
            import kis_backup
            kis_backup.push(st)
            krx_alerts.save(st)
        except Exception as e:
            print("한투 백업 건너뜀", type(e).__name__)
    print(f"{now:%H:%M} 한투 1분 확인 {'쉼' if rc == 3 else '함'}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main() or 0)
