"""하루나 기간의 시세: 지금, 지난 하루, 지난 기간, 가장 높았던 값."""
from __future__ import annotations

from collections.abc import Collection
from datetime import date

from ..alchemy.korean import josa
from ..market import rules
from ..market.quotes import pct
from .facts_base import Block, Line, Span, period_of
from .facts_papers import Papers
from .facts_words import SHOWN, beside_usual, day_by_day, day_name, day_names, from_to, higher, prices_of, than, won

# 하루의 기록에서 골라 적을 수 있는 줄: 가격, 시가와 고가와 저가, 거래량, 함께 있던 일
DAY_LINES = frozenset({"price", "range", "volume", "around"})
_A_MONTH = 23  # 한 달의 거래일은 이보다 많지 않다


class Prices(Papers):

    def today(self, symbol: str, prices: bool = False, only: Collection[str] = (), last: bool = False) -> Block:
        """지금 시세, 시장, 테마, 공시. prices 면 시가와 고가, 저가도 말한다. only 를 주면 그 줄만 적는다(DAY_LINES).

        last 면 정규장이 끝난 뒤에 체결된 가격도 적는다.
        """
        quote, name = self._market.quote(symbol), self._name(symbol)
        if not quote or quote["price"] is None:
            return Block("확인된 사실", (self._not_collected(symbol),))
        parts, lines = only or DAY_LINES - (set() if prices else {"range"}), []
        if self.unopened(symbol):
            # 1분봉은 끝나야 읽는다. 그래서 9시부터 1분 동안은 거래되었어도 알지 못한다
            waits = not self.has.trades and rules.now() < rules.at(self.day, rules.REGULAR_OPEN) + 60
            yet = "정규장의 시세가 아직 없어요. 첫 1분봉이 끝나는 9시 1분부터 알 수 있어요" if waits else "정규장에서 아직 거래되지 않았어요"
            before = f"{josa(name, '은/는')} {day_name(self.day)} {yet}. 전날 종가는"
            lines.append(Line(f"{before} {quote['price']:,}원이에요.", symbol=symbol))
            if self._market.pages.detail(symbol)["off_hours"]:
                lines.append(self.outside(symbol))
        elif "price" in parts:
            change = f" {than('전날', quote['change_pct'])}." if quote["change_pct"] is not None else ""
            price = f"{day_name(self.day)} {josa(name, '은/는')} {quote['price']:,}원이에요."
            lines.append(Line(price + change, symbol=symbol))
            if last and self.closed and self._market.pages.detail(symbol)["off_hours"]:
                lines.append(self.outside(symbol))
        if "range" in parts and quote["open"] is not None:
            lines.append(Line(f"이날 {prices_of(quote)}이에요."))
        ratio = self._market.volume_ratio(symbol)
        if "volume" in parts and (quote["volume"] or ratio is not None):
            when = "" if "price" in parts else f"{day_name(self.day)} "  # 이 줄만 적을 때는 언제의 것인지 함께 적는다
            days = [r for r in self._recent(symbol) if r["day"] < self.day.isoformat()][:SHOWN]
            until = "" if self.closed else " 같은 시각까지"  # 장이 끝나지 않았으면 앞의 며칠도 같은 시각까지만 센 것이다
            lines.append(Line(f"{when}거래량은 {quote['volume']:,}주{beside_usual(ratio, len(days) or SHOWN, until)}."))
        if "around" in parts:
            lines += self._index(quote["market"])
            lines += [Line(f"{r['text']}.", r["link"]) for r in self._market.reasons(symbol) if r["source"] != "news"]
        return Block("확인된 사실", tuple(lines))

    def on(self, symbol: str, day: date, why: bool = False, only: Collection[str] = ()) -> Block:
        """지난 하루의 시세. why 면 그날 시장과 테마, 공시도 말한다. only 는 today 와 같다. 저장된 날이어야 한다(stored)."""
        [row] = self._rows(symbol, Span.of(day))
        parts, lines = only or DAY_LINES, []
        if "price" in parts:
            change = f" {than('전날', row['change_pct'])}." if row["change_pct"] is not None else ""
            price = f"{day_name(day)} {self._name(symbol)}의 종가는 {row['close']:,}원이에요."
            lines.append(Line(price + change, symbol=symbol))
        if "range" in parts:
            lines.append(Line(f"이날 {prices_of(row)}이에요."))
        if "volume" in parts:
            past = [r["volume"] for r in self._rows(symbol) if r["day"] < row["day"]][:SHOWN]
            ratio = row["volume"] * len(past) / sum(past) if sum(past) else None
            traded = f"거래량은 {row['volume']:,}주{beside_usual(ratio, len(past))}."
            lines.append(Line(f"{traded} 거래대금은 {won(row['value'])}이에요."))
        if why:
            at = self._end_of(day)
            lines += self._index(self._universe.by_symbol[symbol].market, at)
            lines += [Line(f"{r['text']}.") for r in self._market.reasons(symbol, at) if r["source"] == "theme"]
            lines += self._filed_in(symbol, Span.of(day))
        return Block(f"{day_name(day)}의 기록", tuple(lines))

    def over(self, symbol: str, span: Span, why: bool = False, only: Collection[str] = (),
             closes: bool = False, total: bool = False) -> Block:
        """지난 기간의 시세. why 면 그동안 나온 공시도, closes 면 날마다의 종가도, total 이면 거래량의 합도 적는다. only 는 today 와 같다.

        하루라도 저장된 기간이어야 한다(stored).
        """
        inside, (first, last), lines = self._rows(symbol, span), self._ends(symbol, span), []
        if not only or "price" in only:
            start, end = day_names(first["day"], last["day"])
            ends = from_to(f"{start} 종가", first["close"], end, last["close"])
            lines.append(Line(ends, symbol=symbol))
            if len(inside) <= SHOWN or closes and len(inside) <= _A_MONTH:
                lines.append(Line(day_by_day(inside, closes) + (self._so_far(inside) if closes else "")))
            elif closes:  # 긴 기간의 "얼마였어?"는 어디에서 어디까지였는지로 답한다
                low, high = min(inside, key=lambda r: r["low"]), max(inside, key=lambda r: r["high"])
                bottom, top = day_names(low["day"], high["day"])
                lines.append(Line(f"그동안 가장 낮은 값은 {bottom}의 {low['low']:,}원, 가장 높은 값은 {top}의 {high['high']:,}원이에요."))
        if not only or "volume" in only:
            full = self._finished(inside)
            earlier = [] if span == self.recent(symbol) else self._rows(symbol)  # 요즘 모두를 물었으면 그것이 평소다
            before = [r["volume"] for r in earlier if r["day"] < inside[-1]["day"]][:len(full)]
            volume, value = (round(sum(r[key] for r in full) / len(full)) for key in ("volume", "value"))
            usual = f"{beside_usual(volume * len(before) / sum(before), len(before))}." if sum(before) else ","
            left_out = f" 아직 끝나지 않은 {day_name(self.day)}은 넣지 않았어요." if len(full) < len(inside) else ""
            lines.append(Line(f"하루 평균 거래량은 {volume:,}주{usual} 거래대금은 {won(value)}이에요.{left_out}"))
            if total:
                volume, value = (sum(r[key] for r in inside) for key in ("volume", "value"))
                lines.append(Line(f"모두 더하면 거래량은 {volume:,}주, 거래대금은 {won(value)}이에요."))
        if why:
            lines += self._filed_in(symbol, span)
        return Block(f"{self.stored(symbol, span)}의 기록", tuple(lines))

    def peaks(self, symbol: str, span: Span, low: bool = False, close: bool = False) -> Block:
        """그 기간에 가장 높았던 값과 가장 낮았던 값. low 면 낮은 값부터 적는다. close 면 장중의 값이 아니라 종가로 본다.

        하루라도 저장된 기간이어야 한다(stored).
        """
        price, lines, what = self._market.quote(symbol)["price"], [], "종가" if close else "값"
        rows = self._finished(self._rows(symbol, span)) if close else self._rows(symbol, span)
        ways = [("높은", "high", max), ("낮은", "low", min)]
        for word, key, best in ways[::-1] if low else ways:
            key = "close" if close else key
            row = best(rows, key=lambda r: r[key])
            now = f"{day_name(self.day)} {price:,}원은 {than('그 값', pct(price, row[key]), higher)}."
            lines.append(Line(f"가장 {word} {josa(what, '은/는')} {day_name(row['day'])}의 {row[key]:,}원이에요. {now}"))
        return Block(f"{period_of(rows)}의 {'종가' if close else '고가와 저가'}", tuple(lines))
