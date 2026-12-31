"""메모리의 시세로 순위, 테마, 지수의 표를 만든다. 1초에 한 번만 계산해 함께 쓴다."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

import numpy as np
from clickhouse_connect.driver.exceptions import ClickHouseError

from market_data import hangul, shapes
from market_data.config import Config
from market_data.history import Company, DayMarks, History, YearRange
from market_data.live_market import LiveMarket, StockDay
from market_data.live_tables import LiveTables
from market_data.themes import Theme, Themes
from shared import clock

log = logging.getLogger(__name__)

SPARK_POINTS = 40
INDEX_SPARK_POINTS = 80
SURGE_SECONDS = 300
MARKS_SECONDS = 30.0  # 그날의 뉴스와 공시를 다시 읽는 간격

BY = ("value", "volume", "rise", "fall", "surge", "volume_surge", "codes")


@dataclass(frozen=True)
class Filter:
    """순위에서 남길 조건. 끝값도 들어간다."""

    market: str | None = None
    codes: frozenset[str] | None = None
    change_min: float | None = None
    change_max: float | None = None
    value_min: float | None = None
    value_max: float | None = None
    price_min: float | None = None
    price_max: float | None = None


class Board:
    def __init__(self, config: Config, market: LiveMarket, tables: LiveTables, themes: Themes, history: History, pool: ThreadPoolExecutor) -> None:
        self.config = config
        self.market = market
        self.tables = tables
        self.themes = themes
        self.history = history
        self.pool = pool
        self.companies: dict[str, Company] = {}
        self.year_ranges: dict[str, YearRange] = {}
        self.marks: DayMarks | None = None  # 그날의 뉴스와 공시. 모르면 None
        self._usual: tuple[dict[str, int], np.ndarray] = ({}, np.zeros((0, 721)))
        self._sparks: dict[str, tuple[int, list[int]]] = {}

    async def load(self) -> None:
        """종목 정보는 하루에 한 번, 거래일이 바뀔 때 다시 읽는다."""
        self.companies = await self._read(self.history.companies)
        self.year_ranges = await self._read(self.history.year_ranges, self.market.day)
        codes, volumes = await self._read(self.history.usual_volumes, self.market.day)
        self._usual = ({code: i for i, code in enumerate(codes)}, volumes)
        self._sparks.clear()

    async def _read(self, function: Callable[..., Any], *arguments: Any) -> Any:
        return await asyncio.get_running_loop().run_in_executor(self.pool, function, *arguments)

    async def run_marks(self) -> None:
        while True:
            try:
                self.marks = await self._read(self.history.day_marks, self.market.day, clock.now())
            except (ClickHouseError, OSError) as error:
                log.warning("cannot read news of the day: %s", type(error).__name__)
                self.marks = None
            await asyncio.sleep(MARKS_SECONDS)

    # --- 종목 ---

    def stock(self, code: str) -> dict[str, Any]:
        return shapes.stock(self.company(code), self.market.stocks.get(code))

    def company(self, code: str) -> Company:
        """종목표에 없는데 체결이 온 종목은 이름과 시장을 모른다. 이름 자리에는 코드를 쓴다."""
        return self.companies.get(code) or Company(code, code, None)

    def search(self, query: str, limit: int) -> list[dict[str, Any]]:
        """맞는 정도, 거래대금 순."""
        asked = hangul.tidy(query)
        if not asked:
            return []
        found = []
        for company in self.companies.values():
            rank = _match(asked, company)
            if rank is not None:
                day = self.market.stocks.get(company.code)
                found.append((rank, -(day.value if day else 0), company.code))
        return [self.stock(code) for _, _, code in sorted(found)[:limit]]

    # --- 순위 ---

    def moment(self) -> float:
        """지금. 장이 끝났으면 그날이 끝난 때다. 5분 급등락과 평소 거래량을 이 시각에 맞춰 잰다."""
        return min(clock.now(), clock.at(self.market.day, 20))

    def ranking(self, by: str, chosen: Filter, codes: list[str] | None, limit: int) -> dict[str, Any]:
        moment = self.moment()
        rows = []
        for code in codes if by == "codes" and codes is not None else self.market.stocks:
            day = self.market.stocks.get(code)
            if day is None or (day.price is None and by != "codes"):  # 그날 거래가 없던 종목은 순위에 없다
                continue
            shape = self.stock(code)
            if _passes(shape, chosen):
                rows.append((shape, day))
        rows = self._sorted(rows, by, moment)
        answer = []
        for rank, (shape, day) in enumerate(rows[:limit], start=1):
            answer.append(shapes.ranking_row(rank, shape, self.spark(day), self.surge(day, moment), self.volume_ratio(day, moment), self.day_mark(day.code)))
        latest = max((shape["t"] for shape, _ in rows if shape["t"]), default=None)
        return shapes.ranking(latest, by, len(rows), answer)

    def day_mark(self, code: str) -> dict[str, Any] | None:
        """뉴스나 공시 가운데 받은 적이 없는 것이 있으면, 찾은 것이 없을 때 없다고 하지 않고 모른다고 한다."""
        if self.marks is None:
            return None
        articles = self.marks.articles.get(code)
        return shapes.day_mark(articles) if articles or self.marks.complete else None

    def _sorted(self, rows: list[tuple[dict[str, Any], StockDay]], by: str, moment: float) -> list[tuple[dict[str, Any], StockDay]]:
        """오름은 오른 종목만, 내림은 내린 종목만 준다. 값을 모르는 종목은 뺀다."""
        if by == "codes":
            return rows
        if by in ("value", "volume"):
            return sorted(rows, key=lambda row: row[0][by], reverse=True)
        if by == "rise":
            return sorted((row for row in rows if (row[0]["change_pct"] or 0) > 0), key=lambda row: row[0]["change_pct"], reverse=True)
        if by == "fall":
            return sorted((row for row in rows if (row[0]["change_pct"] or 0) < 0), key=lambda row: row[0]["change_pct"])
        measure = self.surge if by == "surge" else self.volume_ratio
        measured = [(abs(value), row) for row in rows if (value := measure(row[1], moment)) is not None]
        return [row for _, row in sorted(measured, key=lambda pair: pair[0], reverse=True)]

    def surge(self, day: StockDay, moment: float) -> float | None:
        """5분 등락률. 5분 전까지 끝난 마지막 1분봉의 종가와 견준다."""
        before = day.price_at(moment - SURGE_SECONDS)
        if before is None or day.price is None:
            return None
        return round((day.price / before - 1) * 100, 2)

    def volume_ratio(self, day: StockDay, moment: float) -> float | None:
        """같은 시각까지의 평소 거래량(지난 20거래일 평균)의 몇 배."""
        position, volumes = self._usual
        if day.code not in position:
            return None
        minute = (moment - clock.at(self.market.day, 8)) / 60
        if not 0 <= minute <= 720:
            return None
        usual = float(np.interp(minute, np.arange(721), volumes[position[day.code]]))
        return round(day.cum_volume / usual, 2) if usual >= 1 else None

    def spark(self, day: StockDay) -> list[int]:
        """하루 흐름. 종가를 고르게 골라 40개까지. 봉이 늘 때만 다시 고른다."""
        count = len(day.bars)
        if not count or day.price is None:
            return []
        made = self._sparks.get(day.code)
        if made is None or made[0] != count:
            starts = day.bars.starts
            chosen = [starts[i] for i in _spread(count, SPARK_POINTS)]
            made = self._sparks[day.code] = (count, [day.bars.bar(start).close for start in chosen])
        return [*made[1][:-1], day.price]

    # --- 테마와 지수 ---

    def theme_codes(self, theme_id: str) -> frozenset[str] | None:
        """모르면 None, 없는 테마면 빈 것."""
        found = self.themes.all
        if found is None:
            return None
        return frozenset(code for theme in found if theme.id == theme_id for code in theme.codes)

    def theme_table(self) -> dict[str, Any]:
        found = self.themes.all
        return {"t": int(clock.now()), "themes": None if found is None else [self._theme(theme) for theme in found]}

    def _theme(self, theme: Theme) -> dict[str, Any]:
        stocks = [self.stock(code) for code in theme.codes]
        return shapes.theme(theme.id, theme.name, list(theme.codes), [stock["change_pct"] for stock in stocks], sum(stock["value"] for stock in stocks))

    def index_table(self) -> dict[str, Any]:
        """오른 종목 수와 거래대금은 받고 있는 종목만 센 것이다."""
        counts = {name: {"up": 0, "down": 0, "flat": 0} for name in self.tables.indices}
        values = dict.fromkeys(counts, 0)
        for code in self.market.stocks:
            shape = self.stock(code)
            if shape["market"] not in counts:
                continue
            values[shape["market"]] += shape["value"]
            pct = shape["change_pct"]
            if pct is not None:
                counts[shape["market"]]["up" if pct > 0 else "down" if pct < 0 else "flat"] += 1
        found = []
        for name, index in self.tables.indices.items():
            spark = [[index.values[i][0], round(index.values[i][1], 2)] for i in _spread(len(index.values), INDEX_SPARK_POINTS)]
            found.append(shapes.index_detail(shapes.index(name, index.value, index.change, index.t), index.change, counts[name], values[name], spark))
        return {"indices": found}


def _match(asked: str, company: Company) -> int | None:
    """작을수록 잘 맞는다."""
    name = hangul.tidy(company.name)
    if asked in (company.code, name):
        return 0
    if company.code.startswith(asked):
        return 2
    at = hangul.find(asked, name)
    if at < 0:
        return None
    return 1 if at == 0 else 3


def _passes(shape: dict[str, Any], chosen: Filter) -> bool:
    if chosen.market and shape["market"] != chosen.market:
        return False
    if chosen.codes is not None and shape["code"] not in chosen.codes:
        return False
    limits = (("change_pct", chosen.change_min, chosen.change_max), ("value", chosen.value_min, chosen.value_max), ("price", chosen.price_min, chosen.price_max))
    for name, least, most in limits:
        value = shape[name]
        if (least is not None or most is not None) and value is None:
            return False
        if (least is not None and value < least) or (most is not None and value > most):
            return False
    return True


def _spread(count: int, points: int) -> list[int]:
    """0부터 count-1까지에서 고르게 고른 자리. 마지막은 꼭 넣는다."""
    if count <= points:
        return list(range(count))
    return [round(i * (count - 1) / (points - 1)) for i in range(points)]
