"""날을 찾거나 세는 사실: 가장 많이 오른 날, 며칠째 올랐는지, 하루에 보통 얼마나 움직이는지."""
from __future__ import annotations

from datetime import date
from itertools import groupby, takewhile

from ..alchemy.korean import josa
from .facts_base import Block, Line, Span, Stored, period_of
from .facts_words import MEASURES, PRICES, SHOWN, Row, day_name, moved, swing, than, with_next_day

CLOSE_PCT = 1.0  # 등락률의 차이가 이보다 작으면 비슷하게 움직인 날로 본다
_A_YEAR = 240  # 한 해의 거래일. 요일마다 견주려면 이만큼은 있어야 한다


class Days(Stored):

    # ---- 날을 찾는 물음 -----------------------------------------------------------

    def similar_days(self, symbol: str) -> Block:
        """오늘과 등락률이 비슷했던 날과, 그날 있던 공시."""
        title, rows = "등락률이 비슷했던 날", self._recent(symbol)
        if len(rows) < 2 or rows[0]["change_pct"] is None:
            return Block(title, (self._too_few(symbol, "견줄"),))
        today, *past = rows
        known = [r for r in past if r["change_pct"] is not None]
        ranked = sorted(known, key=lambda r: abs(r["change_pct"] - today["change_pct"]))
        near = [r for r in ranked if abs(r["change_pct"] - today["change_pct"]) <= CLOSE_PCT][:SHOWN]
        head = f"{day_name(today['day'])}에는 {than('전날', today['change_pct'])}. {self._among(symbol, past, None)} 가운데"
        if not near:
            return Block(title, (Line(f"{head} 이와 {CLOSE_PCT:g}%포인트 안쪽으로 비슷했던 날은 없어요."),))
        filed = self._market.pages.disclosures(symbol)
        lines = [Line(f"{head} 비슷하게 움직인 날이에요.")]
        for row in near:
            titles = [d["title"] for d in filed if d["day"] == row["day"]][:2]
            filings = f" 그날 공시: {', '.join(titles)}." if titles else ""
            lines.append(Line(with_next_day(row, rows, self.closed) + filings))
        return Block(title, tuple(lines))

    def big_days(self, symbol: str, up: bool | None, least: float | None = None, span: Span | None = None,
                 limit: int = 0) -> Block:
        """하루에 least % 이상 오르거나(up) 내린 날과 그다음 거래일. up 이 None 이면 어느 쪽이든 센다.

        least 가 없으면 많이 움직인 날부터 적는다. 종가로 센다.
        """
        way, size = {True: ("오른", float), False: ("내린", float.__neg__), None: ("오르거나 내린", abs)}[up]
        whole, rows = self._changes(symbol), self._changes(symbol, span)
        title = f"{least:g}% 이상 {way} 날" if least else f"많이 {way} 날"
        if not rows:
            return Block(title, (self._too_few(symbol),))
        head, so_far = f"{self._among(symbol, rows, span)} 가운데 종가가 전날보다", self._so_far(rows)
        ranked = sorted(rows, key=lambda r: size(float(r["change_pct"])), reverse=True)
        most = [r for r in ranked if size(float(r["change_pct"])) > 0][:limit or 3]
        if not most:
            return Block(title, (Line(f"{head} {way} 날은 없어요.{so_far}"),))
        if not least:
            days = [Line(with_next_day(r, whole, self.closed)) for r in most]
            return Block(title, (Line(f"{head} 많이 {way} 날부터 적었어요.{so_far}"), *days))
        found = [r for r in rows if size(float(r["change_pct"])) >= least]
        if not found:
            best = f"가장 많이 {way} 날은 {day_name(most[0]['day'])}이고, {moved(most[0]['change_pct'])}."
            return Block(title, (Line(f"{head} {title}은 없어요. {best}{so_far}"),))
        only = f" 최근 {limit or SHOWN}번만 적었어요." if len(found) > (limit or SHOWN) else ""
        days = [Line(with_next_day(r, whole, self.closed)) for r in found[:limit or SHOWN]]
        return Block(title, (Line(f"{head} {title}은 {len(found):,}번이에요.{only}{so_far}"), *days))

    def last_moved(self, symbol: str, up: bool, span: Span | None = None) -> Line:
        """종가가 전날보다 오르거나(up) 내린 마지막 날."""
        way, rows = "오른" if up else "내린", self._rows(symbol, span)
        if not rows:
            return self._too_few(symbol)
        last = next((r for r in rows if r["change_pct"] and (r["change_pct"] > 0) == up), None)
        if not last:
            return Line(f"{self._among(symbol, rows, span)} 가운데 종가가 전날보다 {way} 날은 없어요.{self._so_far(rows)}")
        said = f"종가가 전날보다 {way} 마지막 날은 {day_name(last['day'])}이에요. {moved(last['change_pct'])}."
        return Line(said + self._so_far([last]))

    def busy_days(self, symbol: str, by: str, span: Span | None = None, limit: int = 3, least: bool = False) -> Block:
        """거래량(volume)이나 거래대금(value), 하루 변동폭(swing)이 큰 날부터 몇 날. least 면 작은 날부터다."""
        (label, told), rows = MEASURES[by], self._rows(symbol, span)
        title = f"{josa(label, '이/가')} {('작은' if least else '큰') if by == 'swing' else '적은' if least else '많은'} 날"
        if not rows:
            return Block(title, (self._not_collected(symbol),))
        size = swing if by == "swing" else lambda r: r[by]
        most = sorted(rows, key=size, reverse=not least)[:limit]
        apart = " 고가가 저가보다 몇 % 높았는지로 봤어요." if by == "swing" else ""
        head = Line(f"{self._among(symbol, rows, span)} 가운데 {title}부터 적었어요.{apart}")
        return Block(title, (head, *(Line(f"{day_name(r['day'])}: {told(size(r))}") for r in most)))

    def days_beyond(self, symbol: str, by: str, amount: int, above: bool = True, span: Span | None = None,
                    first: bool = False) -> Block:
        """값이 amount 이상인 날. above 가 아니면 이하인 날이다. 가격(price)은 종가(close)를 말하지 않았으면 장중의 고가와 저가로 본다.

        first 면 처음 그렇게 된 날을 따로 적는다.
        """
        key = ("high" if above else "low") if by == "price" else by
        label, told = PRICES.get(key) or MEASURES[key]
        rows = self._rows(symbol, span)
        title = f"{josa(label, '이/가')} {told(amount)} {'이상' if above else '이하'}인 날"
        if not rows:
            return Block(title, (self._not_collected(symbol),))
        head, so_far = f"{self._among(symbol, rows, span)} 가운데 {title}은", self._so_far(rows) if key == "close" else ""
        found = [r for r in rows if (r[key] >= amount if above else r[key] <= amount)]
        if not found:
            best = (max if above else min)(rows, key=lambda r: r[key])
            most = f"가장 {'큰' if above else '작은'} 값은 {day_name(best['day'])}의 {josa(told(best[key]), '이에요/예요')}."
            return Block(title, (Line(f"{head} 없어요. {most}{so_far}"),))
        start = f" 처음은 {day_name(found[-1]['day'])}"
        only = f"{start}이고, 최근 {SHOWN}번만 적었어요." if len(found) > SHOWN else f"{start}이에요." if first else ""
        each = (Line(f"{day_name(r['day'])}: {told(r[key])}") for r in found[:SHOWN])
        return Block(title, (Line(f"{head} {len(found):,}번이에요.{only}{so_far}"), *each))

    # ---- 날을 세는 물음 -----------------------------------------------------------

    def streak(self, symbol: str) -> Line:
        """며칠째 같은 쪽으로 움직였는지. 종가로 센다."""
        changes = [r["change_pct"] or 0 for r in self._rows(symbol)]
        if not changes:
            return self._not_collected(symbol)
        same = list(takewhile(lambda c: c * changes[0] > 0, changes))
        if not same:
            return Line(f"{day_name(self.day)}에는 오르거나 내리지 않아서 이어진 날을 셀 수 없어요.")
        way, other = ("올랐어요", "오르지") if same[0] > 0 else ("내렸어요", "내리지")
        if len(same) == 1:
            before = f" 그 앞 거래일에는 {other} 않았어요." if len(changes) > 1 else ""
            return Line(f"{day_name(self.day)} 하루 {way}.{before}")
        return Line(f"{day_name(self.day)}까지 {len(same)}거래일 이어서 {way}.")

    def runs(self, symbol: str, up: bool, least: int, span: Span | None = None, latest: bool = False) -> Line:
        """least 거래일 이상 이어서 오르거나 내린 때. 종가로 센다. 긴 것부터 적고, latest 면 최근 것부터 적는다."""
        rows, sign = self._changes(symbol, span), 1 if up else -1
        if not rows:
            return self._too_few(symbol)
        groups = [list(run) for same, run in groupby(rows, key=lambda r: r["change_pct"] * sign > 0) if same]
        longest = sorted(groups, key=len, reverse=True)
        found = [run for run in (groups if latest else longest) if len(run) >= least]
        told = [f"{period_of(run)} {len(run)}거래일" for run in (found or longest)[:SHOWN]]
        head = f"{self._among(symbol, rows, span)} 가운데 {least}거래일 이상 이어서 {'오른' if up else '내린'} 때는"
        if found:
            only = f" {'최근' if latest else '긴'} 것부터 {SHOWN}번만 적었어요." if len(found) > SHOWN else ""
            return Line(f"{head} {len(found):,}번이에요: {', '.join(told)}.{only}")
        return Line(f"{head} 없어요." + (f" 가장 길었던 때는 {josa(told[0], '이에요/예요')}." if told else ""))

    def swings(self, symbol: str, span: Span | None = None) -> Line:
        """하루에 보통 얼마나 움직였는지. 오르고 내린 것을 가리지 않고 평균을 낸다. 기간을 말하지 않았으면 요즘의 것이다."""
        rows = self._finished(self._changes(symbol, span or self.recent(symbol)))
        if not rows:
            return self._too_few(symbol)
        if self.only_day(symbol):  # 하루의 평균은 그날의 값이라서 "보통"이 아니다
            return Line(f"저장된 시세가 {day_name(self.day)} 하루뿐이라 보통 얼마나 움직이는지는 알 수 없어요.")
        change, wide = (sum(each) / len(rows) for each in zip(*((abs(r["change_pct"]), swing(r)) for r in rows)))
        return Line(f"{self._among(symbol, rows, span)}을 평균하면 종가는 전날보다 {change:.1f}% 오르거나 내렸고, "
                    f"고가는 저가보다 {wide:.1f}% 높았어요.{self._so_far(rows)}")

    def up_days(self, symbol: str, span: Span | None = None) -> Line:
        """오른 날과 내린 날의 수. 종가로 센다."""
        rows = self._changes(symbol, span)
        if not rows:
            return self._too_few(symbol)
        up, down = _ups_and_downs(rows)
        same = f", 같은 날은 {len(rows) - up - down:,}일" if up + down < len(rows) else ""
        return Line(f"{period_of(rows)} 거래일 {len(rows):,}일 가운데 종가가 전날보다 "
                    f"오른 날은 {up:,}일, 내린 날은 {down:,}일{same}이에요.{self._so_far(rows)}")

    def by_weekday(self, symbol: str, name: str = "", span: Span | None = None) -> Block:
        """요일마다 종가가 전날보다 오른 날의 수. name("월")을 주면 그 요일의 날마다의 등락을 적는다."""
        rows, title = self._changes(symbol, span), f"{name}요일의 기록" if name else "요일마다 오른 날"
        days = {n: [r for r in rows if date.fromisoformat(r["day"]).weekday() == i] for i, n in enumerate("월화수목금")}
        if not (days[name] if name else rows):
            return Block(title, (self._too_few(symbol),))
        if name:
            up, down = _ups_and_downs(days[name])
            head = (f"{self._among(symbol, rows, span)} 가운데 {name}요일은 {len(days[name])}일이에요. "
                    f"종가가 전날보다 오른 날은 {up}일, 내린 날은 {down}일이에요.{self._so_far(days[name])}")
            each = (Line(f"{day_name(r['day'])}: {moved(r['change_pct'])}.") for r in days[name][:SHOWN])
            return Block(title, (Line(head), *each))
        few, lines = len(rows) < _A_YEAR, []
        for n, of_day in days.items():
            if of_day:
                up, mean = _ups_and_downs(of_day)[0], sum(r["change_pct"] for r in of_day) / len(of_day)
                share = "" if few else f"({up / len(of_day):.0%})"
                lines.append(Line(f"{n}요일: {len(of_day)}일 가운데 {up}일{share}, 등락률 평균 {mean:+.1f}%"))
        head = f"{self._among(symbol, rows, span)}을 요일로 나누어, 종가가 전날보다 오른 날을 셌어요."
        head += " 날이 적어서, 요일에 따라 다르다고 말하기는 어려워요." if few else ""
        head += self._so_far(rows)
        return Block(title, (Line(head), *lines))


def _ups_and_downs(rows: list[Row]) -> tuple[int, int]:
    """오른 날과 내린 날의 수."""
    return sum(r["change_pct"] > 0 for r in rows), sum(r["change_pct"] < 0 for r in rows)
