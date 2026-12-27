"""하루 가운데의 때: 몇 시의 가격, 가장 비쌌던 시각, 장이 열리는 날과 시간."""
from __future__ import annotations

from datetime import date, time

from ..alchemy.korean import josa
from ..market import rules
from ..market.quotes import pct
from .facts_base import Block, Line, Span, Stored
from .facts_words import MEASURES, beside, clock_of, day_name, from_to, moved, spoken, ten_minutes, than

_KNOWN_YEARS = {day.year for day in rules.HOLIDAYS}  # 쉬는 날을 아는 해
_REGULAR = "정규장은 9시부터 오후 3시 30분까지예요."
_ENDED = "정규장이 끝났어요"
_PHASES = {"pre": "아직 장이 시작하지 않았어요", "nxt_pre": "아직 정규장이 시작하지 않았어요", "regular": "지금은 정규장이 열려 있어요",
           "auction": "지금은 종가를 정하는 동시호가 시간이에요"}  # rules.phase 의 단계마다 지금을 부르는 말. 나머지는 정규장이 끝난 뒤다


class Hours(Stored):

    # ---- 시각을 말한 물음 ----------------------------------------------------------

    def clock(self, symbol: str, day: date, clock: time) -> Line:
        """그날 그 시각의 가격. 15시 30분이면 종가다. 종가를 정하는 거래는 그 1분 안에 찍힌다."""
        if clock <= rules.REGULAR_OPEN:
            return self._opening(symbol, day)
        until = rules.REGULAR_DATA_END if clock >= rules.REGULAR_CLOSE else clock
        quote, when = self._market.quote(symbol, rules.at(day, until)), f"{day_name(day)} {spoken(clock)}"
        if quote["open"] is None:
            return Line(f"{when}까지 체결된 기록은 저장되어 있지 않아요.")
        change = f" {than('전날', quote['change_pct'])}." if quote["change_pct"] is not None else ""
        return Line(f"{when}에는 {quote['price']:,}원이었어요.{change}")

    def _opening(self, symbol: str, day: date) -> Line:
        """그날의 시가."""
        quote, when = self._market.quote(symbol, rules.at(day, rules.REGULAR_CLOSE)), day_name(day)
        if quote["open"] is None:
            return Line(f"{when} 정규장에서 체결된 기록은 저장되어 있지 않아요.")
        change = f" 전날 종가{beside(quote['open'], quote['prev_close'])}." if quote["prev_close"] else ""
        return Line(f"{when} 시가는 {quote['open']:,}원이에요.{change}")

    def stretch(self, symbol: str, day: date, since: time, until: time | None = None, eve: bool = False) -> Line:
        """그날 since 부터 until 까지 얼마나 움직였는지. 장이 시작할 때는 시가로, 끝난 뒤는 종가로 본다. until 을 비우면 지금까지다.

        eve 면 끝의 가격을 전날 종가와도 견준다.
        """
        start = self._at(symbol, day, since) if self.stored(symbol, Span.of(day)) else None
        end = self._at(symbol, day, until) if until else (self._last(self.day), self._market.quote(symbol)["price"])
        if not start or not end:
            return Line(f"{day_name(day)} {spoken(until if start and until else since)}까지 체결된 기록은 저장되어 있지 않아요.")
        if not until and day != self.day and self.closed:  # "지금"이면 어느 날인지 적지 않아도 안다
            end = (f"{day_name(self.day)} {end[0]}", end[1])
        before = self._market.quote(symbol, rules.at(day, rules.REGULAR_CLOSE))["prev_close"] if eve else None
        last = "종가는" if end[0].endswith("종가") else f"{end[0]} 가격은"
        beyond = f" {last} 전날 종가{beside(end[1], before)}." if before else ""
        return Line(f"{day_name(day)} {from_to(*start, *end)}{beyond}")

    def traded(self, symbol: str, day: date, since: time, until: time, by: str = "volume") -> Line:
        """그날 since 부터 until 까지의 거래량이나 거래대금. 두 시각이 같으면 장이 시작한 뒤 그때까지다. 체결강도(strength)는 늘 그렇다."""
        (label, told), first = MEASURES[by], since if since < until and by != "strength" else rules.REGULAR_OPEN
        if until <= rules.REGULAR_OPEN:
            return Line(f"{day_name(day)} 정규장은 {spoken(rules.REGULAR_OPEN)}에 열려서, 그때까지의 {josa(label, '은/는')} 없어요.")
        [row] = self._rows(symbol, Span.of(day))

        def counted(clock: time) -> float | None:
            if clock >= rules.REGULAR_CLOSE and by in row:  # 종가를 정하는 거래까지 넣는다
                return row[by]
            return self._market.quote(symbol, rules.at(day, clock))[by]

        value = counted(until)
        if value and first > rules.REGULAR_OPEN:
            value -= counted(first) or 0
        last = "지금" if rules.at(day, until) > rules.now() else spoken(until)
        when = f"{day_name(day)} {spoken(first)}부터 {last}까지 {josa(label, '은/는')}"
        if not value:
            return Line(f"{when} {'알 수 없어요' if value is None else '없어요'}.")
        if by in row and row[by] and (day != self.day or self.closed):  # 끝나지 않은 날은 하루의 몇 %인지 모른다
            return Line(f"{when} {told(value)}이고, 하루 전체의 {value / row[by]:.0%}예요.")
        return Line(f"{when} {josa(told(value), '이에요/예요')}.")

    def _at(self, symbol: str, day: date, clock: time) -> tuple[str, int] | None:
        """그 시각을 부르는 말과 그때의 가격. 그때까지 체결이 없었으면 None."""
        [row] = self._rows(symbol, Span.of(day))
        if clock <= rules.REGULAR_OPEN:
            return "시가", row["open"]
        if clock >= rules.REGULAR_CLOSE or rules.at(day, clock) > rules.now():
            return self._last(day), row["close"]
        quote = self._market.quote(symbol, rules.at(day, clock))
        return None if quote["open"] is None else (spoken(clock), quote["price"])

    def _last(self, day: date) -> str:
        """그날의 마지막 가격을 부르는 말."""
        return "지금" if day == self.day and not self.closed else "종가"

    # ---- 시각을 찾는 물음 ----------------------------------------------------------

    def by_hour(self, symbol: str, day: date) -> Line:
        """한 시간마다의 가격."""
        bars = self._bars(symbol, day, "60m")
        if not bars:
            return self._no_bars(symbol, day)
        ends = [spoken(clock_of(bar[0] + 3_600)) for bar in bars[:-1]] + [self._last(day)]
        each = [f"시가 {bars[0][1]:,}원", *(f"{end} {bar[4]:,}원" for end, bar in zip(ends, bars))]
        return Line(f"{day_name(day)} {', '.join(each)}이에요.")

    def peak_times(self, symbol: str, day: date) -> Line:
        """그날의 고가와 저가가 처음 나온 시각."""
        bars = self._bars(symbol, day, "1m")
        if not bars:
            return self._no_bars(symbol, day)
        high, low = max(bars, key=lambda b: b[2]), min(bars, key=lambda b: b[3])  # 값이 같으면 먼저 나온 것이다
        return Line(f"{day_name(day)} 고가 {high[2]:,}원은 {spoken(clock_of(high[0]))}에, 저가 {low[3]:,}원은 "
                    f"{spoken(clock_of(low[0]))}에 처음 나왔어요.")

    def peaks_between(self, symbol: str, day: date, since: time, until: time | None = None) -> Line:
        """그날 since 부터 until 까지 가장 높았던 값과 가장 낮았던 값. until 을 비웠거나 아직 오지 않았으면 지금까지다."""
        start, end = rules.at(day, since), rules.at(day, until if until and until < rules.REGULAR_CLOSE else rules.REGULAR_DATA_END)
        bars = [bar for bar in self._bars(symbol, day, "1m") if start <= bar[0] < end]
        if not bars:
            return Line(f"{day_name(day)} {spoken(since)}부터는 저장된 시세가 {'없어요' if self.closed or day != self.day else '아직 없어요'}.")
        last = spoken(until) if until and rules.at(day, until) <= rules.now() else "종가" if self.closed or day != self.day else "지금"
        return Line(f"{day_name(day)} {spoken(since)}부터 {last}까지 가장 높은 값은 {max(b[2] for b in bars):,}원, "
                    f"가장 낮은 값은 {min(b[3] for b in bars):,}원이에요.")

    def first_at(self, symbol: str, day: date, amount: int, above: bool = True) -> Line:
        """그날 가격이 처음 amount 이상이 된 시각. above 가 아니면 이하가 된 시각이다."""
        bars, (became, was) = self._bars(symbol, day, "1m"), ("이상이", "이상이었") if above else ("이하가", "이하였")
        if not bars:
            return self._no_bars(symbol, day)
        top, low, start = max(b[2] for b in bars), min(b[3] for b in bars), bars[0][1]
        if (top < amount) if above else (low > amount):
            most = f"고가는 {top:,}원" if above else f"저가는 {low:,}원"
            return Line(f"{day_name(day)}에는 {amount:,}원 {became} 된 적이 없어요. {most}이에요.")
        if (start >= amount) if above else (start <= amount):
            return Line(f"{day_name(day)}에는 장이 시작할 때부터 {amount:,}원 {was}어요. 시가는 {start:,}원이에요.")
        first = next(b for b in bars if (b[2] >= amount if above else b[3] <= amount))
        return Line(f"{day_name(day)} {spoken(clock_of(first[0]))}에 처음 {amount:,}원 {became} 되었어요.")

    def busy_times(self, symbol: str, day: date) -> Line:
        """그날 거래량이 가장 많았던 10분과 그다음."""
        bars = self._bars(symbol, day, "10m")
        if not bars:
            return self._no_bars(symbol, day)
        most, whole = sorted(bars, key=lambda b: -b[5])[:2], sum(b[5] for b in bars)
        told = [f"{ten_minutes(clock_of(bar[0]))}에 {bar[5]:,}주({bar[5] / whole:.0%})" for bar in most]
        return Line(f"{day_name(day)} 거래량을 10분씩 나누어 보면 {told[0]}로 가장 많았어요."
                    + (f" 그다음은 {told[1]}예요." if len(told) > 1 else ""))

    def steepest(self, symbol: str, day: date, up: bool) -> Line:
        """그날 가장 많이 오르거나(up) 내린 10분. 바로 앞 10분의 끝 가격과 견준다. 첫 10분은 시가와 견준다."""
        bars, way = self._bars(symbol, day, "10m"), "올랐" if up else "내렸"
        if not bars:
            return self._no_bars(symbol, day)
        starts = [bars[0][1], *(bar[4] for bar in bars[:-1])]
        moves = [(pct(bar[4], start), start, bar) for start, bar in zip(starts, bars)]
        change, start, bar = (max if up else min)(moves, key=lambda move: move[0])  # 같으면 먼저 움직인 때다
        each = f"{josa(day_name(day), '을/를')} 10분씩 나누어 보면"
        if (change > 0) != up or not change:
            return Line(f"{each} {'오른' if up else '내린'} 때가 없어요.")
        return Line(f"{each} {ten_minutes(clock_of(bar[0]))}에 가장 많이 {way}어요. {start:,}원에서 {bar[4]:,}원으로 {moved(change)}.")

    def _bars(self, symbol: str, day: date, tf: str) -> list[tuple[int, ...]]:
        """그날 정규장의 봉: (시각, 시가, 고가, 저가, 종가, 거래량, 거래대금). 오래된 것부터다."""
        bars = self._market.pages.candles(symbol, tf, 400, rules.at(day, rules.REGULAR_DATA_END))["bars"]
        return [bar for bar in bars if rules.day_of(bar[0]) == day]

    def _no_bars(self, symbol: str, day: date) -> Line:
        return Line(f"{day_name(day)} {self._name(symbol)}의 시각마다의 시세는 저장되어 있지 않아요.")

    # ---- 장이 열리는 날과 시간 ------------------------------------------------------

    def session(self) -> str:
        """지금 정규장이 열려 있지 않으면 그렇다는 말. 열려 있으면 빈 글."""
        phase = rules.phase(rules.now_kst())
        return "" if phase in ("regular", "auction") else f"{_PHASES.get(phase, _ENDED)}. {_REGULAR}"

    def hours(self, day: date, auction: bool = False, outside: bool = False) -> Block:
        """그날 장이 열리는지. 오늘이면 지금 열려 있는지도 말한다. auction 이면 동시호가, outside 면 정규장 밖의 시각도 적는다."""
        now = rules.now_kst()
        if rules.is_trading_day(day) and day.year not in _KNOWN_YEARS:
            text = f"{day_name(day, False)}이 쉬는 날이었는지는 알 수 없어요. {day.year}년의 휴장일은 저장되어 있지 않아요. {_REGULAR}"
        elif not rules.is_trading_day(day):
            coming = day_name(rules.next_trading_day(day))
            text = f"{day_name(day)}은 장이 열리지 않는 날이에요. 다음에 열리는 날은 {coming}이에요. {_REGULAR}"
        else:
            phase = f" {_PHASES.get(rules.phase(now), _ENDED)}." if day == now.date() else ""
            text = f"{day_name(day)}은 장이 열리는 날이에요.{phase} {_REGULAR}"
        lines = [text]
        if auction:
            lines.append("종가를 정하는 동시호가는 오후 3시 20분부터 3시 30분까지예요.")
        if outside:
            before, after, end = map(spoken, (rules.NXT_OPEN, rules.NXT_REOPEN, rules.AFTER_CLOSE))
            lines.append(f"정규장 앞에는 {before}부터, 뒤에는 {after}부터 {end}까지도 거래돼요.")
        return Block("장이 열리는 날과 시간", tuple(map(Line, lines)))
