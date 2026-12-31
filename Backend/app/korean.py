"""사람에게 보여 줄 문장을 만드는 도우미."""

from __future__ import annotations

from shared import clock, market_calendar

_DIGITS_WITH_FINAL = "013678"  # 영, 일, 삼, 육, 칠, 팔은 받침이 있다


def particle(word: str, with_final: str, without_final: str) -> str:
    """받침에 맞는 조사를 붙인다. particle("전자", "이", "가") → "전자가" """
    last = word[-1:] or " "
    if "가" <= last <= "힣":
        final = (ord(last) - ord("가")) % 28
        # '로/으로'는 ㄹ 받침 뒤에서 '로'다.
        has_final = final != 0 and not (with_final == "으로" and final == 8)
    elif last.isdigit():
        has_final = last in _DIGITS_WITH_FINAL
    else:
        has_final = last.lower() in "lmnr"
    return word + (with_final if has_final else without_final)


def won(amount: float) -> str:
    return f"{round(amount):,}원"


def clock_text(seconds: float) -> str:
    return clock.to_kst(seconds).strftime("%H:%M")


def day_text(day) -> str:
    return f"{day.month}월 {day.day}일"


def closed_reason(now: float) -> str:
    """주문을 받지 않는 까닭과 다시 받는 때."""
    next_open = clock.to_kst(market_calendar.next_open(now))
    name = market_calendar.holiday_name(clock.to_kst(now).date())
    today = clock.to_kst(now).date()
    when = "오늘 08:00" if next_open.date() == today else f"{day_text(next_open)} 08:00"
    why = f"오늘은 장이 쉬는 날({name})이라" if name else "주문은 08:00부터 20:00까지만 받아서"
    return f"{why} 지금은 주문할 수 없으니 {when}부터 다시 주문해 주세요."
