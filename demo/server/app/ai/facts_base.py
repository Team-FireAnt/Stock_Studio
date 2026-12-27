"""사실을 담는 모양과, 저장된 하루 기록을 읽는 법. 주제마다의 사실(facts_*.py)이 모두 이것을 쓴다."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date
from typing import TYPE_CHECKING, Any

from ..alchemy.korean import josa
from ..market import rules
from ..market.memo import Memo
from ..market.quotes import MARKET_NAMES, pct
from .facts_words import MEASURES, Row, day_name, day_names, moved

if TYPE_CHECKING:
    from ..services import Services

_ALL_DAYS = 10_000  # 한 번에 읽을 일봉의 수. 40년치다


@dataclass(frozen=True, slots=True)
class Line:
    """사실 하나. 출처와 링크에는 기사 제목이 들어 있을 수 있어서 text 와 따로 둔다. AI 모델에는 text 만 보낸다."""

    text: str
    link: str = ""
    symbol: str = ""
    source: str = ""

    def out(self) -> dict[str, str]:
        text = f"{self.text} 출처: {self.source}." if self.source else self.text
        return {key: value for key, value in (("text", text), ("link", self.link), ("symbol", self.symbol)) if value}


@dataclass(frozen=True, slots=True)
class Block:
    """답의 한 묶음."""

    title: str
    lines: tuple[Line, ...]

    def out(self) -> dict[str, Any]:
        return {"title": self.title, "lines": [line.out() for line in self.lines]}


@dataclass(frozen=True, slots=True)
class Span:
    """날이나 기간. 하루면 두 날이 같다."""

    since: date
    until: date

    @classmethod
    def of(cls, day: date) -> Span:
        return cls(day, day)

    @property
    def one_day(self) -> bool:
        return self.since == self.until

    def __contains__(self, day: date) -> bool:
        return self.since <= day <= self.until

    def __str__(self) -> str:
        if self.one_day:
            return day_name(self.since)
        since, until = day_names(self.since, self.until)
        return f"{day_name(self.until)}까지" if self.since == date.min else f"{since}부터 {until}까지"


@dataclass(frozen=True, slots=True)
class Threshold:
    """종목을 골라 달라고 한 크기. by 는 MEASURES 의 이름이고, above 면 그보다 큰 것이다. 등락률이 0 이면 오르거나 내린 것 모두다."""

    by: str
    value: float
    above: bool

    def passes(self, value: float | None) -> bool:
        if value is None or not self.value and not value:
            return False
        return value >= self.value if self.above else value <= self.value

    def __str__(self) -> str:
        """ "5% 이상 오른"이나 "내린", "시가총액이 1조 원 이상인"."""
        if self.by == "change_pct":
            return f"{f'{abs(self.value):g}% 이상 ' if self.value else ''}{'오른' if self.above else '내린'}"
        label, told = MEASURES[self.by]
        return f"{josa(label, '이/가')} {told(self.value)} {'이상' if self.above else '이하'}인"


class Stored:
    """저장된 시세를 읽는 곳. 여러 주제가 함께 쓰는 것만 둔다."""

    def __init__(self, svc: Services):
        self._market, self._graph, self._book, self._universe = svc.market, svc.graph, svc.book, svc.universe
        self.has = svc.store.has  # 읽는 시세에 무엇이 들어 있는지. 파일에는 1분봉만 있다
        self._older = Memo(200, seconds=600)  # 종목마다의 오래된 하루 기록
        self._whole = Memo(200, seconds=1)  # 거기에 요즘의 것까지 더한 것. 물음 하나에 답하면서 여러 번 읽는다

    @property
    def day(self) -> date:
        """시세로 답하는 날. 화면에 보이는 날과 같다."""
        return self._market.day

    @property
    def closed(self) -> bool:
        """화면에 보이는 날의 정규장이 끝났는지."""
        return rules.now() >= rules.at(self.day, rules.REGULAR_DATA_END)

    def named(self, block: Block, stock: str, page: str) -> Block:
        """지금 보는 종목(page)이 아니면 어느 회사의 사실인지 제목에 적는다."""
        return block if stock == page else replace(block, title=f"{self._name(stock)}: {block.title}")

    def paired(self, block: Block, a: str, b: str, page: str) -> Block:
        """지금 보는 종목이 끼지 않은 두 회사의 사이면 누구와 누구인지 제목에 적는다."""
        if page in (a, b):
            return block
        return replace(block, title=f"{josa(self._name(a), '과/와')} {self._name(b)}: {block.title}")

    def stored(self, symbol: str, span: Span | None = None) -> Span | None:
        """이 종목의 하루 기록이 저장된 기간. span 을 주면 그 안에서만 본다. 하루도 없으면 None."""
        rows = self._rows(symbol, span)
        return period_of(rows) if rows else None

    def recent(self, symbol: str) -> Span | None:
        """체결까지 저장된 기간. 그 앞의 날은 하루의 기록만 있고, 시각마다의 시세와 공시, 기사는 없다."""
        rows = self._recent(symbol)
        return period_of(rows) if rows else None

    def only_day(self, symbol: str) -> bool:
        """저장된 거래일이 지금 보여 주는 하루뿐인지. 그러면 평소와 견줄 수 없다."""
        return self.stored(symbol) == Span.of(self.day)

    def unopened(self, symbol: str) -> bool:
        """저장된 첫날의 정규장이 아직 열리지 않았는지. 그러면 보이는 가격은 전날 종가이고, 오늘의 것은 정규장 밖의 가격뿐이다."""
        quote = self._market.quote(symbol)
        return bool(quote) and quote["price"] is not None and quote["open"] is None

    def eve(self, symbol: str) -> tuple[date, int] | None:
        """저장된 첫날의 바로 앞 거래일과 그 종가. 등락률을 세려고 첫날과 함께 온 값이라서, 그날의 다른 기록은 없다."""
        rows = self._rows(symbol)
        first = date.fromisoformat(rows[-1]["day"]) if rows else self.day if self.unopened(symbol) else None
        close = self._market.pages.prev_close(symbol, first) if first else None
        return (rules.prev_trading_day(first), close) if close else None

    def _name(self, symbol: str) -> str:
        return self._universe.name(symbol)

    def _not_collected(self, symbol: str) -> Line:
        return Line(f"{self._name(symbol)}의 시세는 모으지 않고 있어요.", symbol=symbol)

    def _too_few(self, symbol: str, to: str = "셀") -> Line:
        return Line(f"{self._name(symbol)}의 시세가 모자라서 {to} 수 없어요.")

    # ---- 하루의 기록, 언제나 최신부터 -------------------------------------------------

    def _recent(self, symbol: str) -> list[Row]:
        """체결까지 저장된 날들. "하루에 보통 얼마나 움직여?"처럼 요즘을 묻는 말은 이 날들로 답한다."""
        return self._market.pages.daily(symbol) if self._market.has_data(symbol) else []

    def _rows(self, symbol: str, span: Span | None = None) -> list[Row]:
        """차트에 있는 날 모두. span 을 주면 그 안의 것만이다."""
        rows = self._whole.get(symbol, lambda: self._recent(symbol) + self._earlier(symbol))
        if not span:
            return rows
        since, until = span.since.isoformat(), span.until.isoformat()
        return [r for r in rows if since <= r["day"] <= until]

    def _earlier(self, symbol: str) -> list[Row]:
        """체결을 모으기 전의 날들. 하루의 기록만 있다."""
        recent = self._recent(symbol)
        if not recent:
            return []
        first = date.fromisoformat(recent[-1]["day"])

        def read() -> list[Row]:
            bars = self._market.pages.candles(symbol, "1d", _ALL_DAYS, rules.at(first, rules.REGULAR_OPEN))["bars"]
            rows, eve = [], None
            for t, start, high, low, close, volume, value in bars:
                if (day := rules.day_of(t)) < first:
                    rows.append({"day": day.isoformat(), "open": start, "high": high, "low": low, "close": close,
                                 "change_pct": pct(close, eve), "volume": volume, "value": value})
                    eve = close
            return rows[::-1]

        return self._older.get((symbol, first), read)

    def _changes(self, symbol: str, span: Span | None = None) -> list[Row]:
        """등락률을 아는 날. 저장된 첫날은 전날 종가를 모를 수 있다."""
        return [r for r in self._rows(symbol, span) if r["change_pct"] is not None]

    def _among(self, symbol: str, rows: list[Row], span: Span | None) -> str:
        """ "저장된 22일". 언제부터인지 물음이 말하지 않았으면 그것도 적는다. 무엇을 묻느냐에 따라 보는 날이 다르기 때문이다."""
        said = span and span != self.recent(symbol) or not self._earlier(symbol)
        return f"{'' if said else day_name(rows[-1]['day']) + '부터 '}저장된 {len(rows):,}일"

    def _finished(self, rows: list[Row]) -> list[Row]:
        """평균을 낼 날. 장이 끝나지 않은 날은 하루치가 다 차지 않아서 뺀다. 그날뿐이면 그대로 둔다."""
        return [r for r in rows if self.closed or r["day"] != self.day.isoformat()] or rows

    def _so_far(self, rows: list[Row]) -> str:
        """장이 끝나지 않은 날도 셌으면, 그날은 종가가 아니라 지금 가격으로 셌다는 말."""
        counted = not self.closed and any(r["day"] == self.day.isoformat() for r in rows)
        return f" {day_name(self.day)}은 아직 장이 끝나지 않아서 지금 가격으로 셌어요." if counted else ""

    def _ends(self, symbol: str, span: Span) -> tuple[Row, Row]:
        """기간의 등락을 잴 두 날. 기간의 앞 거래일과 마지막 날이다. 앞 거래일이 저장되어 있지 않으면 기간의 첫날부터 잰다."""
        inside = self._rows(symbol, span)
        before = [r for r in self._rows(symbol) if r["day"] < inside[-1]["day"]]
        return (before or inside[-1:])[0], inside[0]

    def _measured(self, symbol: str, by: str, span: Span | None = None) -> float | None:
        """견줄 값 하나(MEASURES). span 을 비우면 화면에 보이는 날의 것이고, 기간이면 등락률은 그동안의 것, 나머지는 합이다. 모르면 None."""
        if span is None:
            return self._market.quote(symbol)[by] if by == "market_cap" or self._market.has_data(symbol) else None
        inside = self._rows(symbol, span)
        if by != "change_pct" or not inside:
            return sum(r[by] for r in inside) if inside else None
        first, last = self._ends(symbol, span)
        return pct(last["close"], first["close"])

    def _cap_from(self, symbol: str) -> tuple[str, str]:
        """시가총액이 보이는 날의 가격으로 센 것이 아니면 (그런 종목들을 부르는 말, 무엇인지). 그날의 것이면 둘 다 빈 글이다."""
        if self.unopened(symbol):
            return "정규장에서 아직 거래되지 않은 종목", "전날 종가로 센 값"
        if self._market.quote(symbol)["price"] is None:
            return "시세를 모으지 않는 종목", f"{day_name(self._universe.as_of)} 종목 목록의 값"
        return "", ""

    def _caps_from(self, stocks: Iterable[str], by: str) -> list[Line]:
        """견준 시가총액 가운데 보이는 날의 것이 아닌 값이 있으면 무엇인지."""
        found = dict.fromkeys(map(self._cap_from, stocks)) if by == "market_cap" else {}
        return [Line(f"{who}의 시가총액은 {josa(source, '이에요/예요')}.") for who, source in found if who]

    def _dated(self, by: str, stocks: Iterable[str]) -> str:
        """보이는 날을 앞에 붙인 값(MEASURES)의 이름. 시가총액이 하나도 그날의 것이 아니면 날짜를 붙이지 않는다."""
        old = by == "market_cap" and all(who for who, _ in map(self._cap_from, stocks))
        return MEASURES[by][0] if old else f"{day_name(self.day)} {MEASURES[by][0]}"

    def _index(self, market: str, at: int | None = None) -> list[Line]:
        """같은 날 시장이 얼마나 움직였는지. 모르면 빈 목록."""
        change = self._market.index_pct(at).get(market)
        text = f"같은 날 {MARKET_NAMES[market]} 지수는 수집한 종목으로 계산하면"
        return [] if change is None else [Line(f"{text} {moved(change)}.")]

    def _end_of(self, day: date) -> int:
        """지난 날의 체결과 공시가 모두 도착한 때."""
        return rules.at(rules.next_trading_day(day), rules.REGULAR_OPEN) - 1


def period_of(rows: list[Row]) -> Span:
    """하루 기록들의 첫날부터 마지막 날까지. rows 는 최신부터다."""
    return Span(date.fromisoformat(rows[-1]["day"]), date.fromisoformat(rows[0]["day"]))
