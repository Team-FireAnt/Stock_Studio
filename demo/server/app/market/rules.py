"""한국 주식시장 규칙. 숫자가 바뀌면 여기만 고친다.

- 호가 단위: 2023-01-25 개편 이후 유가증권·코스닥 공통
- 가격제한폭: 기준가의 ±30%. 새로 상장한 첫날에는 기준가(공모가)의 60~400% (2023-06-26 시행)
- 증권거래세(매도할 때만): 2026년 0.20% (코스피는 거래세 0.05% + 농어촌특별세 0.15%), 2025년 0.15%
- 거래시간: 정규장 09:00~15:30, KRX 애프터마켓 16:00~20:00 (2026-09-14 시행), NXT 08:00~20:00

시세는 KRX 와 NXT 를 합친 것이다. 정규장의 체결은 KRX 의 09:00~15:30 과 NXT 의 09:00~15:20 이다. NXT 는 15:20 에 멈췄다가 15:40 에
애프터마켓으로 다시 열리므로, 그날의 종가는 언제나 KRX 의 종가 단일가다.
"""
from __future__ import annotations

import os
import time as clock
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")

# ---- 호가 단위 -------------------------------------------------------------

_TICK_BANDS = ((2_000, 1), (5_000, 5), (20_000, 10), (50_000, 50), (200_000, 100), (500_000, 500))


def tick_size(price: float) -> int:
    """이 가격에서 쓰는 호가 단위(원)."""
    for top, tick in _TICK_BANDS:
        if price < top:
            return tick
    return 1_000


def floor_tick(price: float) -> int:
    """price 이하에서 가장 가까운 호가."""
    t = tick_size(price)
    return int(price // t) * t


def ceil_tick(price: float) -> int:
    """price 이상에서 가장 가까운 호가."""
    t = tick_size(price)
    return int(-(-price // t)) * t


def is_valid_price(price: int) -> bool:
    return price > 0 and price % tick_size(price) == 0


def next_tick(price: int, steps: int = 1) -> int:
    """호가를 steps 칸 옮긴다. 가격대가 바뀌는 지점에서 단위가 달라지는 것까지 따른다."""
    p = price
    for _ in range(abs(steps)):
        if steps > 0:
            p = floor_tick(p) + tick_size(p)
        else:
            p = ceil_tick(p) - tick_size(ceil_tick(p) - 1)
    return p


def price_limits(base_price: int, *, listing_day: bool = False) -> tuple[int, int]:
    """(하한가, 상한가). 기준가의 30%를 호가 단위 미만에서 버린 폭을 더하고 뺀다."""
    if listing_day:
        return ceil_tick(base_price * 0.6), floor_tick(base_price * 4)
    width = floor_to(base_price * 0.3, tick_size(base_price))
    return ceil_tick(base_price - width), floor_tick(base_price + width)


def limits_of_day(base_price: int | None, low: int | None, high: int | None, *,
                  listing_day: bool) -> tuple[int, int] | None:
    """그날의 (하한가, 상한가). low 와 high 는 그날 체결된 가장 낮은 가격과 높은 가격이고, 체결이 없으면 None 이다.

    기준가를 모르거나 체결이 이 폭을 벗어났으면 None. 정리매매처럼 가격제한폭이 없는 날이 있는데, 틀린 가격으로 주문을 막는
    것보다 모른다고 하는 편이 낫다.
    """
    if not base_price:
        return None
    lower, upper = price_limits(base_price, listing_day=listing_day)
    return None if low and high and not lower <= low <= high <= upper else (lower, upper)


def floor_to(value: float, unit: int) -> int:
    return int(value // unit) * unit


# ---- 비용 ------------------------------------------------------------------

DEFAULT_FEE_RATE = 0.00015  # 매수·매도 수수료 0.015%


def sell_tax_rate(day: date) -> float:
    """매도 대금에 붙는 세금(증권거래세 + 농어촌특별세). 코스피와 코스닥의 합계 세율이 같다."""
    if day.year >= 2026:
        return 0.0020
    if day.year == 2025:
        return 0.0015
    if day.year == 2024:
        return 0.0018
    return 0.0020


# ---- 시간 ------------------------------------------------------------------

REGULAR_OPEN = time(9, 0)
REGULAR_CLOSE = time(15, 30)
CLOSING_AUCTION = time(15, 20)  # 이때부터 동시호가. 전략은 새로 사지 않는다
REGULAR_DATA_END = time(15, 31)  # 종가 단일가 체결은 15:30 대에 찍힌다
NXT_OPEN = time(8, 0)  # 하루의 첫 체결이 나오는 때
NXT_PAUSE = time(8, 50)  # 이때부터 09:00 까지는 체결이 없다. 시가를 정할 주문만 모은다
NXT_REOPEN = time(15, 40)  # 정규장 뒤의 첫 체결이 나오는 때
AFTER_CLOSE = time(20, 0)
ALL_DATA_END = time(20, 1)  # 마지막 체결은 20:00 대에 찍힌다

# 주말 말고 쉬는 날. 공휴일과 12월의 마지막 평일이다. 2027년은 월력요항(2026-06-29 발표)에서 옮겼고, 임시공휴일은 정해지면 더한다.
# 새해 첫 거래일(10:00 시작)과 수능일(10:00~16:30)도 평소 시간으로 다룬다.
HOLIDAYS = frozenset(
    date.fromisoformat(d)
    for d in (
        "2026-01-01", "2026-02-16", "2026-02-17", "2026-02-18", "2026-03-02", "2026-05-01", "2026-05-05",
        "2026-05-25", "2026-06-03", "2026-07-17", "2026-08-17", "2026-09-24", "2026-09-25", "2026-10-05",
        "2026-10-09", "2026-12-25", "2026-12-31",
        "2027-01-01", "2027-02-08", "2027-02-09", "2027-03-01", "2027-05-03", "2027-05-05", "2027-05-13",
        "2027-07-19", "2027-08-16", "2027-09-14", "2027-09-15", "2027-09-16", "2027-10-04", "2027-10-11",
        "2027-12-27", "2027-12-31",
    )
)


# 파일에 담긴 날로 돌아가 장중처럼 볼 때만 시계를 옮긴다(run.sh live). 보통은 0 이다.
CLOCK_SHIFT_S = int(os.environ.get("DEMO_CLOCK_SHIFT") or 0)


def now() -> float:
    """지금 시각(epoch 초). 시세나 주문의 시각과 견주는 곳에서는 time.time() 대신 이것을 쓴다."""
    return clock.time() + CLOCK_SHIFT_S


def now_kst() -> datetime:
    return datetime.fromtimestamp(now(), KST)


def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d not in HOLIDAYS


def next_trading_day(d: date) -> date:
    d += timedelta(days=1)
    while not is_trading_day(d):
        d += timedelta(days=1)
    return d


def prev_trading_day(d: date) -> date:
    d -= timedelta(days=1)
    while not is_trading_day(d):
        d -= timedelta(days=1)
    return d


def day_start(d: date) -> int:
    """그날 0시(한국 시간)의 epoch 초."""
    return int(datetime(d.year, d.month, d.day, tzinfo=KST).timestamp())


def at(d: date, t: time) -> int:
    """그날 그 시각(한국 시간)의 epoch 초."""
    return int(datetime.combine(d, t, tzinfo=KST).timestamp())


def kst(epoch_s: float) -> datetime:
    return datetime.fromtimestamp(epoch_s, KST)


def day_of(epoch_s: float) -> date:
    return kst(epoch_s).date()


def part_of_day(epoch_s: float) -> str:
    """그 시각이 정규장(regular)인지, 그 앞(pre)이나 뒤(after)인지. 종가 단일가가 찍히는 15:30 대까지 정규장이다."""
    clock = kst(epoch_s).time()
    return "pre" if clock < REGULAR_OPEN else "regular" if clock < REGULAR_DATA_END else "after"


PHASE_LABELS = {
    "pre": "장 시작 전", "nxt_pre": "장 시작 전 거래", "regular": "정규장", "auction": "종가 동시호가",
    "break": "장 마감", "after": "장 마감 뒤 거래", "closed": "장 닫힘", "holiday": "휴장일",
}


def phase_label(now: datetime) -> str:
    """화면에 적을 지금 단계의 이름."""
    found = phase(now)
    return "시가 동시호가" if found == "nxt_pre" and now.astimezone(KST).time() >= NXT_PAUSE else PHASE_LABELS[found]


def phase(now: datetime) -> str:
    """지금 시장이 어느 단계인지. PHASE_LABELS 의 키."""
    now = now.astimezone(KST)
    if not is_trading_day(now.date()):
        return "holiday"
    t = now.time()
    if t < NXT_OPEN:
        return "pre"
    if t < REGULAR_OPEN:
        return "nxt_pre"
    if t < CLOSING_AUCTION:
        return "regular"
    if t < REGULAR_CLOSE:
        return "auction"
    if t < NXT_REOPEN:
        return "break"
    if t < AFTER_CLOSE:
        return "after"
    return "closed"
