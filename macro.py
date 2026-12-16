"""미국 큰 지표 발표 시각 (한국 시간). 빗썸 급등주: 발표 24시간 전~6시간 후 새로 안 사고, 1시간 전에 들고 있으면 정리.
12/16 1년 백테스트(지표 C): 승률 43.6→46.2%, 총 손익 +122.9만→+139.1만, 최대 손실 구간 -12.3만→-10.8만, 4구간 모두 플러스.
일정 출처: 미국 노동통계국(CPI·고용보고서), 연준(FOMC). 2028년 일정은 나오면 추가해야 함.
"""
from datetime import datetime, timedelta

CPI = ("2025-12-18 2026-01-13 2026-02-13 2026-03-11 2026-04-10 2026-05-12 2026-06-10 2026-07-14 2026-08-12 2026-09-11 2026-10-14 2026-11-10 2026-12-10 "
       "2027-01-13 2027-02-11 2027-03-10 2027-04-13 2027-05-12 2027-06-10 2027-07-14 2027-08-11 2027-09-14 2027-10-14 2027-11-10 2027-12-10")
JOBS = ("2025-12-16 2026-01-09 2026-02-11 2026-03-06 2026-04-03 2026-05-08 2026-06-05 2026-07-02 2026-08-07 2026-09-04 2026-10-02 2026-11-06 2026-12-04 "
        "2027-01-08 2027-02-05 2027-03-05 2027-04-02 2027-05-07 2027-06-04 2027-07-02 2027-08-06 2027-09-03 2027-10-08 2027-11-05 2027-12-03")
# FOMC 결정일(미국 날짜). 2027-10-27 회의는 정책 결정 없음 → 뺌
FOMC = ("2026-01-28 2026-03-18 2026-04-29 2026-06-17 2026-07-29 2026-09-16 2026-10-28 2026-12-09 "
        "2027-01-27 2027-03-17 2027-04-28 2027-06-09 2027-07-28 2027-09-15 2027-11-17")
PRE, POST = 24, 6          # 새로 안 사는 구간 (발표 기준 시간)
NAME = {"CPI": "미국 CPI(물가)", "고용": "미국 고용보고서", "FOMC": "FOMC 금리 결정"}


def _dst(d):
    """미국 서머타임: 3월 둘째 일요일 ~ 11월 첫째 일요일"""
    m = datetime(d.year, 3, 8)
    m += timedelta(days=(6 - m.weekday()) % 7)
    n = datetime(d.year, 11, 1)
    n += timedelta(days=(6 - n.weekday()) % 7)
    return m <= d < n


def _build():
    ev = []
    for k, ds in (("CPI", CPI), ("고용", JOBS)):
        for d in ds.split():
            t = datetime.strptime(d, "%Y-%m-%d")
            ev.append((k, t + timedelta(hours=21 if _dst(t) else 22, minutes=30)))
    for d in FOMC.split():
        t = datetime.strptime(d, "%Y-%m-%d")
        ev.append(("FOMC", t + timedelta(days=1, hours=3 if _dst(t) else 4)))
    return sorted(ev, key=lambda x: x[1])


EVENTS = _build()


def near(t, kinds=("CPI", "고용", "FOMC"), pre=PRE, post=POST):
    """t(한국 시간)가 발표 pre시간 전 ~ post시간 후 사이면 (종류, 발표 시각), 아니면 None"""
    for k, e in EVENTS:
        if k in kinds and e - timedelta(hours=pre) <= t <= e + timedelta(hours=post):
            return k, e
    return None


def close_bar(te, kinds=("CPI", "고용", "FOMC")):
    """te = 1시간봉이 마감된 시각. 발표 1시간쯤 전에 마감되는 봉이면 (종류, 발표 시각)"""
    for k, e in EVENTS:
        if k in kinds and e - timedelta(hours=1, minutes=30) < te <= e - timedelta(minutes=30):
            return k, e
    return None


def label(k, e):
    return f"{NAME[k]} {e.month}/{e.day} {e:%H:%M}"
