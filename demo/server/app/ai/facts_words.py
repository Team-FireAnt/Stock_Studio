"""날짜와 시각, 금액, 등락을 말로 옮기는 법. 저장된 것은 읽지 않고, 받은 값을 글로 바꾸기만 한다."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date, datetime, time, timedelta
from typing import Any

from ..alchemy.korean import josa
from ..market import rules
from ..market.quotes import pct

SHOWN = 5  # 한 묶음에 보여 주는 줄 수
SAME = 0.05  # 등락률이 이보다 작으면 반올림해서 0.0% 가 되므로 같다고 말한다

Row = dict[str, Any]  # 하루의 기록 한 줄(StockPages.daily)

# ---- 날짜와 시각 -------------------------------------------------------------------


def without_year(month: int, day: int, today: date) -> date | None:
    """해를 말하지 않은 "3월 5일"이 가리키는 날. 앞으로 한 달 안에 올 날이 아니면 지나간 날로 본다. 없는 날이면 None."""
    for year in (today.year + 1, today.year, today.year - 1):
        try:
            found = date(year, month, day)
        except ValueError:
            continue
        if found <= today + timedelta(31):
            return found
    return None


def as_day(day: date | str) -> date:
    return date.fromisoformat(day) if isinstance(day, str) else day


def day_name(day: date | str, with_year: bool | None = None) -> str:
    """ "12월 23일". 해를 빼면 다른 해로 읽힐 날에만 해를 적는다. with_year 를 주면 그대로 따른다."""
    day = as_day(day)
    if with_year is None:
        with_year = day != without_year(day.month, day.day, rules.now_kst().date())
    return f"{day.year}년 {day.month}월 {day.day}일" if with_year else f"{day.month}월 {day.day}일"


def day_names(*days: date | str) -> list[str]:
    """한 문장에 이어 적을 날들. 해를 적은 다음에는 해가 바뀔 때만 다시 적는다: "2025년 1월 2일", "12월 30일", "2026년 1월 2일"."""
    names, year = [], None  # year 는 마지막으로 적은 해
    for day in map(as_day, days):
        name = day_name(day) if year is None else day_name(day, day.year != year)
        year = day.year if name != day_name(day, False) else year
        names.append(name)
    return names


def clock_of(t: int) -> time:
    return rules.kst(t).time()


def spoken(clock: time) -> str:
    """시각을 말로: "9시 30분", "오후 2시"."""
    half, hour = ("오후 ", clock.hour - 12) if clock.hour > 12 else ("", clock.hour)
    return f"{half}{hour}시" + (f" {clock.minute}분" if clock.minute else "")


def ten_minutes(start: time) -> str:
    """10분 하나를 부르는 말. 마지막 하나에는 종가를 정하는 거래만 있다."""
    if start >= rules.REGULAR_CLOSE:
        return f"종가가 정해진 {spoken(start)}"
    end = (datetime.combine(date.min, start) + timedelta(minutes=10)).time()
    return f"{spoken(start)}부터 {spoken(end)} 사이"


def lasted(seconds: float) -> str:
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes}분" + (f" {rest}초" if rest else "") if minutes else f"{rest}초"


# ---- 금액과 등락 -------------------------------------------------------------------


def won(amount: float) -> str:
    """큰 금액은 조와 억으로 적는다. 3,516,638,088,000 → "3조 5,166억 원"."""
    trillions, rest = divmod(round(amount / 100_000_000), 10_000)
    words = [f"{n:,}{unit}" for n, unit in ((trillions, "조"), (rest, "억")) if n]
    return f"{' '.join(words)} 원" if words else f"{amount:,}원"


def moved(change: float) -> str:
    """ "3.7% 올랐어요"."""
    if abs(change) < SAME:
        return "거의 같아요" if change else "같아요"
    return f"{abs(change):.1f}% {'올랐어요' if change > 0 else '내렸어요'}"


def higher(change: float) -> str:
    """ "3.7% 높아요"."""
    return moved(change) if abs(change) < SAME else f"{abs(change):.1f}% {'높아요' if change > 0 else '낮아요'}"


def more(change: float) -> str:
    """ "3.7% 많아요"."""
    return moved(change) if abs(change) < SAME else f"{abs(change):.1f}% {'많아요' if change > 0 else '적어요'}"


def than(what: str, change: float, told: Callable[[float], str] = moved) -> str:
    """what 과 견준 말: "전날보다 3.7% 올랐어요", "전날과 거의 같아요"."""
    return f"{josa(what, '과/와') if abs(change) < SAME else what + '보다'} {told(change)}"


def average(change: float) -> str:
    return f"평균은 {'전날과 ' if abs(change) < SAME else ''}{moved(change)}."


def beside(price: int, base: int, each: str = "") -> str:
    """base 뒤에 붙여 견주는 말: "보다 44,000원(3.7%) 높아요", "과 같아요"."""
    if price == base:
        return "과 같아요"
    return f"보다 {each}{abs(price - base):,}원({abs(pct(price, base)):.1f}%) {'높아요' if price > base else '낮아요'}"


def beside_usual(ratio: float | None, days: int, until: str = "") -> str:
    """거래량 뒤에 붙여, 그 앞 며칠의 평균과 견준 말. ratio 를 모르면 견주지 않는다."""
    before = f"로, 그 앞 {days}거래일{until} 평균"
    return "예요" if ratio is None else f"{before}과 비슷해요" if 0.95 <= ratio < 1.05 else f"{before}의 {ratio:.1f}배예요"


def from_to(start: str, before: int, end: str, after: int) -> str:
    """ "9시 30분 1,182,000원에서 10시 1,234,000원으로 4.4% 올랐어요.". 거의 같으면 그렇게 적는다."""
    change = pct(after, before)
    if abs(change) < SAME:
        return f"{start} {before:,}원, {end} {after:,}원으로 {moved(change)}."
    return f"{start} {before:,}원에서 {end} {after:,}원으로 {moved(change)}."


def in_order(changes: Sequence[float], falling: bool, unit: str) -> tuple[str, str]:
    """등락률의 차례를 꾸미는 말과 그쪽으로 움직인 수: ("많이 오른", "7종목 가운데 6종목이 올랐고"). falling 이면 내린 쪽이다.

    그쪽으로 움직인 것이 하나도 없으면 그렇다고 한다: ("적게 오른", "7종목 가운데 내린 종목은 없고").
    """
    there, back = ("내린", "오른") if falling else ("오른", "내린")
    whole, many = f"{len(changes)}{unit}", sum(change < 0 if falling else change > 0 for change in changes)
    if not many:
        return f"적게 {back}", f"{whole} 가운데 {there} {josa(unit, '은/는')} 없고"
    who = f"{josa(whole, '이/가')} 모두" if many == len(changes) else f"{whole} 가운데 {many}{josa(unit, '이/가')}"
    return f"많이 {there}", f"{who} {'내렸고' if falling else '올랐고'}"


# ---- 하루의 기록 -------------------------------------------------------------------


def swing(row: Row) -> float:
    """그날 고가가 저가보다 몇 % 높았는지."""
    return pct(row["high"], row["low"]) or 0.0


def prices_of(row: Row) -> str:
    return f"시가는 {row['open']:,}원, 고가는 {row['high']:,}원, 저가는 {row['low']:,}원"


def day_by_day(rows: Sequence[Row], closes: bool) -> str:
    """날마다의 등락률을 오래된 날부터. closes 면 종가도 함께 적는다. rows 는 최신부터이고, 많으면 마지막 며칠만 적는다."""
    told = "{} {:,}원({:+.1f}%)" if closes else "{0} {2:+.1f}%"
    last = [r for r in rows[SHOWN - 1::-1] if r["change_pct"] is not None]
    each = [told.format(name, r["close"], r["change_pct"]) for name, r in zip(day_names(*(r["day"] for r in last)), last)]
    days = f"마지막 {SHOWN}거래일의" if len(rows) > SHOWN else "하루하루의"
    return f"{f'{days} 종가는' if closes else '하루하루는'} {', '.join(each)}예요."


def with_next_day(row: Row, rows: list[Row], closed: bool) -> str:
    """하루의 등락과 그다음 거래일의 등락. rows 는 최신부터다. 맨 앞의 날은 장이 끝났을 때만(closed) 다음 날로 쓴다."""
    text, n = f"{day_name(row['day'])}: {moved(row['change_pct'])}.", rows.index(row)
    if n > (0 if closed else 1) and (after := rows[n - 1]["change_pct"]) is not None:
        text += f" 다음 거래일에는 {moved(after)}."
    return text


# ---- 견줄 수 있는 값: (이름, 글로 적는 법) ------------------------------------------------

MEASURES: dict[str, tuple[str, Callable[[float], str]]] = {  # 종목끼리
    "change_pct": ("등락률", moved), "value": ("거래대금", won), "volume": ("거래량", lambda v: f"{v:,}주"),
    "market_cap": ("시가총액", won), "price": ("가격", won), "strength": ("체결강도", lambda v: f"{v:.1f}%"),
    "swing": ("하루 변동폭", lambda v: f"{v:.1f}%"),
}
PRICES: dict[str, tuple[str, Callable[[float], str]]] = {  # 한 종목의 날끼리
    key: (label, lambda v: f"{v:,}원")
    for key, label in (("open", "시가"), ("high", "고가"), ("low", "저가"), ("close", "종가"))}
OVER_DAYS = ("change_pct", "value", "volume")  # 여러 날을 합쳐서 잴 수 있는 값
