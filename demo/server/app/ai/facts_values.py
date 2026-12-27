"""값 하나로 답하는 사실: 상한가, 시가총액, 체결강도, 어제 고가와 견준 지금 가격."""
from __future__ import annotations

from datetime import date

from ..alchemy.korean import josa
from ..market import rules
from ..market.quotes import MARKET_NAMES, limits_of, pct
from .facts_base import Block, Line, Span, Stored, period_of
from .facts_words import MEASURES, PRICES, SHOWN, Row, beside, clock_of, day_name, higher, spoken, with_next_day

_IS = "이에요/예요"
_OUTSIDE = {"pre": "열리기 전에", "after": "끝난 뒤에"}  # rules.part_of_day 의 정규장 밖


class Values(Stored):

    def measure(self, symbol: str, by: str) -> Line:
        """그날의 거래대금이나 시가총액 같은 값 하나. by 는 MEASURES 의 이름이다."""
        told, value = MEASURES[by][1], self._measured(symbol, by)
        known = "알 수 없어요" if value is None else josa(told(value), "이에요/예요")
        source = self._cap_from(symbol)[1] if by == "market_cap" else ""
        return Line(f"{josa(self._dated(by, [symbol]), '은/는')} {known}.{f' {josa(source, _IS)}.' if source else ''}")

    def strength(self, symbol: str) -> Line:
        """체결강도와 그 뜻."""
        return Line(f"{self.measure(symbol, 'strength').text} 100%보다 크면 사려는 쪽에서 체결된 양이 더 많은 거예요.")

    def rank(self, symbol: str) -> Line:
        """그날의 거래대금과, 시세를 모으는 종목 가운데 몇 번째로 큰지."""
        rank = self._market.pages.detail(symbol)["value_rank"]
        place = "" if rank is None else f" 시세를 모으는 종목 가운데 {rank}위예요."
        return Line(self.measure(symbol, "value").text + place)

    def outside(self, symbol: str) -> Line:
        """정규장 밖에서 마지막으로 체결된 가격. 화면에 보이는 날의 정규장이 끝난 뒤의 것이고, 다음 날 장이 열리기 전의 것도 있다.

        정규장 종가와 견준다. 저장된 첫날의 정규장이 열리기 전이면 전날 종가다.
        """
        last, early = self._market.pages.detail(symbol)["off_hours"], self.unopened(symbol)
        part = "열리기 전" if early else "끝난 뒤"
        if not last:
            return Line(f"{day_name(self.day)} 정규장이 {part}에 체결된 기록은 아직 없어요.")
        when, close = f"{day_name(rules.day_of(last['t']))} {spoken(clock_of(last['t']))}", self._market.quote(symbol)["price"]
        apart = f"{'전날 종가' if early else f'정규장 종가 {close:,}원'}{beside(last['price'], close)}"
        return Line(f"정규장이 {part} 마지막으로 체결된 가격은 {when}의 {last['price']:,}원이에요. {apart}.")

    def before_open(self, symbol: str) -> Line:
        """정규장이 열리기 전에 마지막으로 체결된 가격을 전날 종가, 지금 가격과 견준다."""
        day, bars = self._outside_bars(symbol, "pre")
        if self.unopened(symbol) or day > self.day:  # 정규장이 아직 열리지 않아서 지금 가격이 없다
            return self.outside(symbol)
        if not bars:
            return Line(f"{day_name(day)} 정규장이 열리기 전에 체결된 기록은 없어요.")
        (t, *_, last, _, _), quote = bars[-1], self._market.quote(symbol)
        eve = quote["prev_close"]
        ends = f"{last:,}원으로, 전날 종가{beside(last, eve)}" if eve else f"{last:,}원이에요"
        now = f"{'종가' if self.closed else '지금 가격'} {quote['price']:,}원은 그{beside(quote['price'], last)}"
        return Line(f"{day_name(day)} 정규장이 열리기 전 마지막으로 체결된 가격은 {spoken(clock_of(t))}의 {ends}. {now}.")

    def outside_peaks(self, symbol: str, part: str = "") -> Line:
        """정규장 밖에서 가장 높았던 값과 가장 낮았던 값. part 를 비우면 정규장이 끝난 뒤의 것이고, 아직 끝나지 않았으면 열리기 전의 것이다."""
        found = [(each, *self._outside_bars(symbol, each)) for each in ((part,) if part else ("after", "pre"))]
        part, day, bars = next((each for each in found if each[2]), found[0])
        when = f"{day_name(day)} 정규장이 {_OUTSIDE[part]}"
        if not bars:
            return Line(f"{when} 체결된 기록은 아직 없어요.")
        high, low = max(bars, key=lambda b: b[2]), min(bars, key=lambda b: b[3])
        return Line(f"{when} 가장 높은 값은 {spoken(clock_of(high[0]))}의 {high[2]:,}원, "
                    f"가장 낮은 값은 {spoken(clock_of(low[0]))}의 {low[3]:,}원이에요.")

    def outside_traded(self, symbol: str, by: str = "volume", part: str = "", regular: bool = False) -> Line:
        """정규장이 열리기 전(pre)과 끝난 뒤(after)의 거래량이나 거래대금(value). part 를 주면 그것만이고, regular 면 정규장의 것도 나란히 적는다."""
        (label, told), at = MEASURES[by], 6 if by == "value" else 5
        found = {each: self._outside_bars(symbol, each) for each in _OUTSIDE if part in (each, "")}
        day = max(day for day, _ in found.values())
        sums = {each: sum(bar[at] for bar in bars) for each, (of, bars) in found.items() if bars and of == day}
        if regular and sums and day == self.day:
            sums["regular"] = self._market.quote(symbol)[by]
        when = {**_OUTSIDE, "regular": "열려 있는 동안" if self.closed else "열린 뒤 지금까지"}
        many = ", ".join(f"{when[each]} {told(sums[each])}" for each in ("pre", "regular", "after") if sums.get(each))
        if not many:
            where = f"정규장이 {_OUTSIDE[part]}" if part else "정규장 밖에서"
            return Line(f"{day_name(day)} {where} 거래된 기록은 아직 없어요.")
        return Line(f"{day_name(day)} {josa(label, '은/는')} 정규장이 {josa(many, '이에요/예요')}.")

    def _outside_bars(self, symbol: str, part: str) -> tuple[date, list[tuple[int, ...]]]:
        """정규장이 열리기 전(pre)이나 끝난 뒤(after)의 1분봉과 그 날. 다음 거래일의 장이 열리기 전이면, 앞의 것은 그날의 것이다."""
        bars = self._market.pages.candles(symbol, "1m", 800, None, all_hours=True)["bars"]  # 하루는 08:00 부터 720분이다
        found = [bar for bar in bars if rules.part_of_day(bar[0]) == part and rules.day_of(bar[0]) >= self.day]
        day = rules.day_of(found[-1][0]) if found else self.day
        return day, [bar for bar in found if rules.day_of(bar[0]) == day]

    # ---- 종목 목록에 있는 값 -------------------------------------------------------

    def market_of(self, symbol: str) -> Line:
        """코스피 종목인지 코스닥 종목인지."""
        stock = self._universe.by_symbol[symbol]
        return Line(f"{josa(stock.name, '은/는')} {MARKET_NAMES[stock.market]} 종목이에요.")

    def listed(self, symbol: str) -> Line:
        """지금 있는 시장에 상장한 날. 다른 시장에서 옮겨 온 회사면 옮겨 온 날이다."""
        stock = self._universe.by_symbol[symbol]
        if not stock.listed:
            return Line(f"{josa(stock.name, '이/가')} 상장한 날은 저장되어 있지 않아요.")
        return Line(f"{josa(stock.name, '이/가')} {MARKET_NAMES[stock.market]}에 상장한 날은 {day_name(stock.listed, True)}이에요.")

    def shares(self, symbol: str) -> Line:
        """상장된 주식의 수."""
        return Line(f"{self._name(symbol)}의 상장 주식은 {self._universe.by_symbol[symbol].shares:,}주예요.")

    # ---- 그날의 두 가격 견주기 ------------------------------------------------------

    def against(self, symbol: str, key: str, day: date | None = None) -> Line:
        """그날의 시가(open)나 고가(high), 저가(low)와 견준 지금 가격. 지난 날(day)이면 그날의 것과 견주고, 보이는 날의 것도 적는다."""
        quote, (word, told) = self._market.quote(symbol), PRICES[key]
        [base] = self._rows(symbol, Span.of(day)) if day else [quote]
        if quote[key] is None or base[key] is None:
            return Line(f"{day_name(self.day)}에는 체결된 기록이 없어서 {josa(word, '과/와')} 견줄 수 없어요.")
        said = f"{day_name(day)} {word}" if day else word
        apart = f"{said} {told(base[key])}{beside(quote['price'], base[key])}"
        ours = f" {day_name(self.day)} {josa(word, '은/는')} {told(quote[key])}이에요." if day else ""
        return Line(f"{day_name(self.day)} {quote['price']:,}원은 {apart}.{ours}")

    def since_eve(self, symbol: str) -> Line:
        """보이는 날의 가격이 전날 종가보다 몇 원 높거나 낮은지."""
        quote = self._market.quote(symbol)
        price, eve = quote["price"], quote["prev_close"]
        if not eve:
            return Line(f"{day_name(self.day)}의 전날 종가를 몰라서 견줄 수 없어요.")
        return Line(f"{day_name(self.day)} {price:,}원은 전날 종가 {eve:,}원{beside(price, eve)}.")

    def opened(self, symbol: str, day: date) -> Line:
        """그날의 시가가 전날 종가보다 얼마나 높거나 낮았는지."""
        row, before = self._with_eve(symbol, day)
        if row["day"] != day.isoformat() or None in (row["open"], before):
            return Line(f"{day_name(day)}의 시가와 전날 종가를 견줄 수 없어요.")
        return Line(f"{day_name(day)} 시가 {row['open']:,}원은 전날 종가 {before:,}원{beside(row['open'], before)}.")

    def reached(self, symbol: str, day: date, low: bool = False) -> Line:
        """그날의 고가(low 면 저가)가 전날 종가와 얼마나 떨어져 있는지."""
        row, before = self._with_eve(symbol, day)
        word, value = ("저가", row["low"]) if low else ("고가", row["high"])
        if value is None:
            return Line(f"{day_name(day)}에는 체결된 기록이 없어요.")
        apart = f"은 전날 종가 {before:,}원{beside(value, before)}." if before else "이에요."
        return Line(f"{day_name(day)} {word} {value:,}원{apart}")

    def eve_close(self, symbol: str) -> Line:
        """저장된 첫날의 바로 앞 거래일 종가."""
        day, close = self.eve(symbol)
        return Line(f"{day_name(day)} 종가는 {close:,}원이에요. 그날의 다른 기록은 저장되어 있지 않아요.")

    def average(self, symbol: str) -> Line:
        """보이는 날의 거래대금을 거래량으로 나눈 평균 가격과, 마지막 가격이 그보다 높은지."""
        quote = self._market.quote(symbol)
        if not quote["volume"]:
            return Line(f"{day_name(self.day)}에는 체결된 기록이 없어요.")
        mean, price = round(quote["value"] / quote["volume"]), quote["price"]
        return Line(f"{day_name(self.day)} 거래대금을 거래량으로 나눈 평균 가격은 {mean:,}원이에요. "
                    f"{'종가' if self.closed else '지금 가격'} {price:,}원은 그{beside(price, mean)}.")

    def _with_eve(self, symbol: str, day: date) -> tuple[Row, int | None]:
        """그날의 기록과 그 앞 거래일의 종가. 그날의 기록이 없으면 그 앞 거래일의 것이다."""
        row, *before = [r for r in self._rows(symbol) if r["day"] <= day.isoformat()][:2]
        return row, before[0]["close"] if before else (self.eve(symbol) or (None, None))[1]

    def width(self, symbol: str, span: Span) -> Line:
        """그날의 고가와 저가가 얼마나 벌어졌는지. 여러 날이면 그동안 가장 높은 값과 가장 낮은 값이다."""
        rows = [r for r in self._rows(symbol, span) if r["high"] is not None]
        if not rows:
            return Line(f"{span}의 고가와 저가는 저장되어 있지 않아요.")
        high, low = max(r["high"] for r in rows), min(r["low"] for r in rows)
        top, bottom = ("고가", "저가") if span.one_day else ("가장 높은 값", "가장 낮은 값")
        return Line(f"{span} {top} {high:,}원은 {bottom} {low:,}원{beside(high, low)}.")

    # ---- 상한가와 하한가 ------------------------------------------------------------

    def limits(self, symbol: str, day: date | None = None) -> Line:
        """상한가와 하한가. 화면에 보이는 날이면 지금 가격이 거기까지 얼마나 남았는지도 말한다. 장중에 닿았는지는 touched 가 말한다."""
        day = day or self.day
        row, lower, upper = self._limits_on(symbol, day)
        if upper is None:
            return Line(f"{day_name(day)}의 상한가와 하한가는 알 수 없어요.")
        known, price = f"{day_name(day)} 상한가는 {upper:,}원, 하한가는 {lower:,}원이에요.", row["close"]
        if day != self.day or row["open"] is None:  # 장이 열리기 전의 지금 가격은 전날 종가다
            return Line(known)
        if price in (lower, upper):
            return Line(f"{known} {price:,}원으로 {'상한가' if price == upper else '하한가'}에 있어요.")
        up, down = (f"{abs(limit - price):,}원({abs(pct(limit, price)):.1f}%)" for limit in (upper, lower))
        return Line(f"{known} {price:,}원에서 상한가까지는 {up}, 하한가까지는 {down} 남았어요.")

    def touched(self, symbol: str, low: bool = False, day: date | None = None) -> Line:
        """그날 상한가에 닿았는지. low 면 하한가다. 장중의 고가와 저가로 본다. day 를 비우면 화면에 보이는 날이다."""
        day = day or self.day
        row, *limits = self._limits_on(symbol, day)
        (word, side), key, limit = ("하한가", "저가") if low else ("상한가", "고가"), "low" if low else "high", limits[not low]
        if limit is None:
            return Line(f"{day_name(day)}의 {josa(word, '은/는')} 알 수 없어요.")
        if row[key] != limit:
            return Line(f"{day_name(day)}에는 {word}에 닿지 않았어요. {side}는 {row[key]:,}원, {word}는 {limit:,}원이에요.")
        last = "종가" if day != self.day or self.closed else "지금"
        now = f"{last}도 {word}예요" if row["close"] == limit else f"{josa(last, '은/는')} {row['close']:,}원이에요"
        return Line(f"{day_name(day)}에 {word} {limit:,}원에 닿았어요. {now}.")

    def limit_days(self, symbol: str, low: bool = False, span: Span | None = None) -> Block:
        """장중에 상한가에 닿은 날. low 면 하한가다. span 을 주면 그 안에서만 찾는다."""
        whole, title = self._with_limits(symbol), f"{'하한가' if low else '상한가'}에 닿은 날"
        known = [k for k in whole if not span or date.fromisoformat(k[0]["day"]) in span]
        since = f"상한가와 하한가는 {day_name(whole[-1][0]['day'])}부터 알 수 있어요." if whole else ""
        if not known:
            return Block(title, (Line(since) if since else self._too_few(symbol),))
        rows = [row for row, _, _ in known]
        among = f"{period_of(rows)}의 거래일 {len(rows)}일" if span else self._among(symbol, rows, None)
        cut = bool(span and span.since < period_of(rows).since)  # 물은 기간의 앞부분은 알 수 없다
        key, head = "low" if low else "high", f"{f'{since} ' if cut else ''}{among} 가운데 장중에 {title}은"
        found = [row for row, limits, _ in known if row[key] == limits[not low]]
        if found:
            days = [Line(with_next_day(row, self._recent(symbol), self.closed)) for row in found[:SHOWN]]
            return Block(title, (Line(f"{head} {len(found)}번이에요."), *days))
        row, _, base = (min if low else max)(known, key=lambda k: k[0][key] / k[2])
        most = f"{'저가' if low else '고가'}가 전날 종가보다 가장 {'낮' if low else '높'}았던 날은 {day_name(row['day'])}이고, "
        return Block(title, (Line(f"{head} 없어요. {most}{higher(pct(row[key], base))}."),))

    def _limits_on(self, symbol: str, day: date) -> tuple[Row, int | None, int | None]:
        """그날의 고가와 저가, 종가(화면에 보이는 날이면 지금 가격), 그리고 하한가와 상한가. 상한가를 셈할 수 없으면 둘 다 None."""
        if day != self.day:
            found = ((row, *limits) for row, limits, _ in self._with_limits(symbol) if row["day"] == day.isoformat())
            return next(found, ({}, None, None))
        stock, quote = self._universe.by_symbol[symbol], self._market.quote(symbol)
        limits = limits_of(stock, day, quote["prev_close"], quote["low"], quote["high"])
        return quote | {"close": quote["price"]}, *limits

    def _with_limits(self, symbol: str) -> list[tuple[Row, tuple[int, int], int]]:
        """하루 기록과 그날의 (하한가, 상한가), 앞 거래일의 종가. 최신부터다.

        체결까지 저장된 날만 본다. 그 앞은 호가 단위가 달랐거나 쉬는 날을 몰라서 틀린 값이 나올 수 있다. 앞 거래일이 저장되지 않은 날도 뺀다.
        """
        rows = self._rows(symbol)[: len(self._recent(symbol)) + 1]
        pairs = [(row, before["close"]) for row, before in zip(rows, rows[1:])
                 if before["day"] == rules.prev_trading_day(date.fromisoformat(row["day"])).isoformat()]
        return [(row, limits, base) for row, base in pairs
                if (limits := rules.limits_of_day(base, row["low"], row["high"], listing_day=False))]
