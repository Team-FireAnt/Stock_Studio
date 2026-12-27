"""견주기: 한 종목의 때끼리, 말한 종목끼리, 관계가 있는 종목끼리."""
from __future__ import annotations

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from ..alchemy.korean import josa
from ..market.quotes import MARKET_NAMES
from .facts_base import Block, Line, Span, Threshold, period_of
from .facts_relations import Relations
from .facts_words import MEASURES, OVER_DAYS, PRICES, SHOWN, average, day_name, in_order, more, moved, than


class Compared(Relations):

    # ---- 한 종목의 때끼리 ----------------------------------------------------------

    def days(self, symbol: str, by: str, spans: Sequence[Span]) -> Block:
        """때마다의 값 하나. 큰 것부터 적고, 둘이면 나중 것이 앞의 것과 얼마나 다른지도 적는다. 기간의 거래량과 거래대금은 하루 평균이다."""
        label, told = PRICES.get(by) or MEASURES[by]
        values = {span: self._mean(symbol, by, span) for span in spans}
        order = sorted(values, key=lambda span: values[span], reverse=True)
        end = "." if by == "change_pct" else ""
        each = {span: "하루 평균 " for span in spans if by in ("volume", "value") and not span.one_day}
        lines = [Line(f"{span}: {each.get(span, '')}{told(values[span])}{end}") for span in order]
        if len(order) == 2 and by != "change_pct":
            old, new = sorted(order, key=lambda span: span.since)
            times, gap = values[new] / values[old], values[new] - values[old]
            if by in PRICES and gap:
                apart = f"{old}보다 {abs(gap):,}원({abs(times - 1) * 100:.1f}%) {'높아요' if gap > 0 else '낮아요'}"
            else:
                apart = f"{old}의 {times:.1f}배예요" if times >= 1.5 else than(str(old), (times - 1) * 100, more)
            lines.append(Line(f"{josa(str(new), '이/가')} {apart}."))
        if any(self.day in span for span in spans) and not self.closed:
            lines.append(Line(f"{day_name(self.day)}은 아직 장이 끝나지 않아서 지금까지의 값이에요."))
        return Block(f"{label} 견주기", tuple(lines))

    def _mean(self, symbol: str, by: str, span: Span) -> float:
        """그 기간의 값 하나. 종가는 마지막 날의 것, 등락률은 그 기간의 등락, 거래량과 거래대금은 하루 평균이다."""
        if by == "change_pct":
            return self._measured(symbol, by, span) or 0.0
        whole = {"open": lambda v: v[-1], "high": max, "low": min, "close": lambda v: v[0]}  # 최신부터 늘어선 값에서 고른다
        return whole.get(by, lambda v: round(sum(v) / len(v)))([r[by] for r in self._rows(symbol, span)])

    def before(self, symbol: str, span: Span) -> Span | None:
        """span 의 앞에 저장된 며칠(SHOWN)의 기간. 평소와 견줄 때 쓴다. 하루도 없으면 None."""
        rows = [r for r in self._rows(symbol) if r["day"] < span.since.isoformat()][:SHOWN]
        return period_of(rows) if rows else None

    def change(self, symbol: str, span: Span) -> float | None:
        """그날이나 그 기간의 등락률(%). 저장되어 있지 않으면 None."""
        return self._measured(symbol, "change_pct", None if span == Span.of(self.day) else span)

    # ---- 종목끼리 -----------------------------------------------------------------

    def compared(self, stocks: Sequence[str], by: str = "change_pct", span: Span | None = None,
                 gap: bool = False, share: bool = False) -> Block:
        """말한 종목들을 한 값으로 견준다. 큰 것부터 적는다.

        gap 이면 두 종목의 차이와 몇 배인지도, share 면 작은 쪽이 큰 쪽의 몇 %인지도 적는다.
        """
        title, lines = self._sorted(stocks, by, span)
        told = dict.fromkeys(line.symbol for line in lines)
        if gap and len(lines) == 2:
            lines.append(self._gap(lines[0].symbol, lines[1].symbol, by, span, share))
        for s in stocks:
            if s not in told and self._market.has_data(s):  # 모으고 있지만 그때 체결이 없던 종목
                lines.append(Line(f"{self._name(s)}: 알 수 없어요.", symbol=s))
            elif s not in told:
                lines.append(self._not_collected(s))
        return Block(title, (*lines, *self._caps_from(told, by)))

    def _gap(self, first: str, second: str, by: str, span: Span | None, share: bool) -> Line:
        """큰 쪽(first)과 작은 쪽의 차이."""
        high, low = (self._measured(s, by, span if by in OVER_DAYS else None) for s in (first, second))
        if high == low:
            return Line("둘이 같아요.")
        if by in ("change_pct", "strength"):
            return Line(f"둘의 차이는 {high - low:.1f}%포인트예요.")
        times = f" {josa(self._name(first), '이/가')} {self._name(second)}의 {high / low:.1f}배예요." if low else ""
        part = f" {josa(self._name(second), '은/는')} {self._name(first)}의 {low / high:.1%}예요." if share else times
        return Line(f"둘의 차이는 {josa(MEASURES[by][1](high - low), '이에요/예요')}.{part}")

    def beside_market(self, symbol: str, markets: Sequence[str]) -> Block:
        """이 종목과 물은 시장(MARKET_NAMES)의 지수가 그날 얼마나 움직였는지."""
        block, known = self.compared([symbol]), self._market.index_pct()
        index = [Line(f"{MARKET_NAMES[m]} 지수: {moved(known[m])}.") for m in markets if known.get(m) is not None]
        note = Line("지수는 수집한 종목으로 계산한 값이에요." if index else "그날의 지수는 알 수 없어요.")
        return replace(block, lines=(*block.lines, *index, note))

    def ranked(self, symbol: str, side: str, by: str = "change_pct", span: Span | None = None,
               falling: bool = False, limit: int = SHOWN, least: Threshold | None = None) -> Block:
        """관계가 있는 종목(_group 의 side)을 한 값의 차례로 적는다. falling 이면 많이 내린 것이나 값이 작은 것부터다.

        least 를 주면 거기에 드는 종목만 적는다.
        """
        who, stocks = self._group(symbol, side)
        title, lines = self._sorted(stocks, by, span, falling)
        if not lines:
            why = f"{who} 가운데 시세를 모으는 곳이 없어요" if stocks else f"{josa(who, '은/는')} 저장된 자료에 없어요"
            return Block(title, (Line(f"{why}."),))
        read = f"{who} 가운데 {'시가총액을 아는' if by == 'market_cap' else '시세를 모으는'}"
        if least:
            kept = [line for line in lines if least.passes(self._measured(line.symbol, by, span))]
            found = f"{len(kept)}곳이에요" if kept else "없어요"
            only = f" {limit}곳만 적었어요." if len(kept) > limit else ""
            head = f"{read} 곳은 {len(lines)}곳이고, 그 가운데 {least} 곳은 {found}.{only}"
            return Block(title, (Line(head), *kept[:limit], *self._caps_from((line.symbol for line in kept[:limit]), by)))
        if len(lines) == 1:
            return Block(title, (Line(f"{read} 곳은 1곳이에요."), *lines, *self._caps_from([lines[0].symbol], by)))
        first, moves = f"{josa(MEASURES[by][0], '이/가')} {'작은' if falling else '큰'}", ""
        if by == "change_pct":
            values = [self._measured(line.symbol, by, span) for line in lines]
            (first, many), mean = in_order(values, falling, "곳"), sum(values) / len(values)
            moves = f" {many}, {f'평균은 {moved(mean)}.' if span else average(mean)}"
        only = f"{limit}곳만 " if len(lines) > limit else ""
        head = f"{read} {len(lines)}곳을 견주어 {first} 것부터 {only}적었어요.{moves}"
        return Block(title, (Line(head), *lines[:limit], *self._caps_from((line.symbol for line in lines[:limit]), by)))

    def _sorted(self, stocks: Sequence[str], by: str, span: Span | None,
                falling: bool = False) -> tuple[str, list[Line]]:
        """언제의 무슨 값인지 적은 제목과, 값을 아는 종목을 차례로 적은 줄."""
        (label, told), span = MEASURES[by], span if by in OVER_DAYS else None
        if span and len(stocks) > 2:  # 하루 기록은 처음 읽을 때 종목마다 0.1초가 넘는다. 하나씩 읽으면 답이 몇 초 걸린다
            with ThreadPoolExecutor(8) as pool:
                list(pool.map(self._rows, stocks))
        known = {s: value for s in stocks if (value := self._measured(s, by, span)) is not None}
        order = sorted(known, key=lambda s: known[s], reverse=not falling)
        when = self.stored(order[0], span) if order and span else span
        end = "." if by == "change_pct" else ""
        return f"{when} {label}" if when else self._dated(by, order), [Line(f"{self._name(s)}: {told(known[s])}{end}", symbol=s) for s in order]
