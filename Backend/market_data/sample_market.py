"""지어낸 시세. 가짜 LS 서버와 시험 자료 넣기가 함께 쓴다. 실제 시세가 아니다.

하루의 체결은 (씨앗, 종목, 날짜)만으로 정해진다. 그래서 가짜 서버를 아무 때나 켜도 "지금"까지 건너뛸 수 있고,
빠진 체결을 다시 물으면 똑같은 체결이 나온다.

- 하루 등락률 = 시장 × 베타 + 업종 + 그 회사만의 움직임 + 고객사를 따라간 몫.
- 공급 계약이 있는 회사는 고객사가 크게 움직인 날 일부만, 날마다 다른 크기로 따라간다. 늘 맞는 관계는 만들지 않는다.
- 시각은 08:00부터 센 분으로 다룬다. 0이 08:00, 60이 09:00, 450이 15:30, 720이 20:00이다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np

from shared import clock, market_calendar, settings

SEED = 3_429  # 시험 날에 오르고 내린 종목이 고르게 섞이는 것으로 골랐다
FIRST_DAILY = date(2023, 1, 2)  # 이때부터 일봉만 있다. 주봉, 월봉, 년봉을 그려 볼 만큼이다

OPEN, REGULAR, AUCTION, CLOSE, AFTER, END = 0, 60, 440, 450, 460, 720
UNKNOWN, BUY, SELL = 0, 1, 2

BOOK = np.dtype([("time", "f8"), ("ask_prices", "u4", (10,)), ("ask_volumes", "u4", (10,)), ("bid_prices", "u4", (10,)), ("bid_volumes", "u4", (10,))])


@dataclass(frozen=True)
class Company:
    code: str
    name: str
    market: str
    sector: str
    group: str
    base_price: int
    listed_shares: int
    volatility: float  # 하루 등락률의 표준편차(소수)
    beta: float
    activity: int
    founded: str | None
    ceo: str | None
    homepage: str | None
    summary: str


@dataclass(frozen=True)
class DayTicks:
    """한 종목의 하루 체결. 배열의 자리가 곧 순서다."""

    code: str
    day: date
    prev_close: int
    time: np.ndarray  # 체결된 때(Unix 초, 소수). LS는 초까지만 준다
    ts: np.ndarray  # time의 초
    price: np.ndarray
    volume: np.ndarray
    side: np.ndarray  # 0 모름, 1 매수, 2 매도
    nxt: np.ndarray  # NXT에서 체결됐는지
    counted: np.ndarray  # 체결 건수에 더해지는지. 동시호가처럼 한꺼번에 체결되면 늘지 않는다
    bid: np.ndarray  # 그때의 1호가(사려는 쪽)
    cum_volume: np.ndarray
    sell_n: np.ndarray
    buy_n: np.ndarray
    sell_vol: np.ndarray
    buy_vol: np.ndarray
    amount: np.ndarray  # 누적 거래대금(원)

    def __len__(self) -> int:
        return len(self.ts)


@dataclass(frozen=True)
class Event:
    """그날 그 회사의 값을 움직인 일."""

    company: int
    minute: int
    size: float  # 로그 등락률


class SampleMarket:
    def __init__(self, seed: int = SEED, path: Path = settings.SAMPLE_COMPANIES, bursts: dict[tuple[str, date], list[tuple[int, int]]] | None = None) -> None:
        """bursts는 시험할 때 한 초에 몰아넣을 체결이다: {(종목, 날짜): [(그날 0시부터의 초, 건수)]}."""
        self.seed = seed
        self.data = json.loads(path.read_text(encoding="utf-8"))
        self.companies = [_company(row) for row in self.data["companies"]]
        self.codes = [company.code for company in self.companies]
        self.position = {code: i for i, code in enumerate(self.codes)}
        self.markets = [row["name"] for row in self.data["indices"]]
        scenario = self.data["scenario"]
        self.first_day = date.fromisoformat(scenario["first_day"])
        self.last_full_day = date.fromisoformat(scenario["last_full_day"])
        self.live_day = date.fromisoformat(scenario["live_day"])
        self.live_starts_at = int(datetime.fromisoformat(scenario["live_starts_at"]).timestamp())
        self.bursts = bursts or {}
        # 시험하는 동안 날이 넘어가도 값이 있게 한 달을 더 만든다
        self.days = market_calendar.trading_days(FIRST_DAILY, self.live_day + timedelta(days=30))
        self.day_position = {day: i for i, day in enumerate(self.days)}
        self._groups = sorted({company.group for company in self.companies})
        self._make_daily()
        self._paths = lru_cache(maxsize=16)(self._make_paths)

    # --- 하루 단위 ---

    def has_day(self, day: date) -> bool:
        return day in self.day_position and self.day_position[day] > 0

    def prev_close(self, code: str, day: date) -> int:
        return int(self.closes[self.day_position[day] - 1, self.position[code]])

    def close(self, code: str, day: date) -> int:
        """그날의 KRX 정규장 종가."""
        return int(self.closes[self.day_position[day], self.position[code]])

    def _make_daily(self) -> None:
        count, stocks = len(self.days), len(self.companies)
        rng = np.random.default_rng([self.seed, 1])
        volatility = np.array([company.volatility for company in self.companies])
        beta = np.array([company.beta for company in self.companies])
        self._market_of = np.array([self.markets.index(company.market) for company in self.companies])
        self._group_of = np.array([self._groups.index(company.group) for company in self.companies])
        self._index_volatility = np.array([row["daily_volatility_pct"] / 100 for row in self.data["indices"]])

        common = rng.standard_normal(count)
        market = 0.85 * common[:, None] + 0.527 * rng.standard_normal((count, len(self.markets)))
        market *= self._index_volatility * _calm_and_storm(rng, count, 1)
        group = rng.standard_normal((count, len(self._groups))) * _calm_and_storm(rng, count, len(self._groups))
        noise = rng.standard_t(5, (count, stocks)) / np.sqrt(5 / 3) * _calm_and_storm(rng, count, stocks)

        shared_part = beta * self._index_volatility[self._market_of]
        rest = np.maximum(volatility**2 - shared_part**2, 0.35 * volatility**2)
        self._group_scale = np.sqrt(0.35 * rest)
        self._own_scale = np.sqrt(0.65 * rest)

        self._market_part = market  # [날, 시장]
        self._group_part = group[:, self._group_of] * self._group_scale  # [날, 종목]
        self._own_part = np.clip(noise * self._own_scale, -5 * self._own_scale, 5 * self._own_scale)
        self._events = self._make_events()
        jump = np.zeros((count, stocks))
        for day, events in self._events.items():
            for event in events:
                jump[self.day_position[day], event.company] += event.size
        self._follow = self._make_follow(self._own_part + jump)

        total = beta * market[:, self._market_of] + self._group_part + self._own_part + jump
        for (seller, buyer), strength in self._follow.items():
            total[:, seller] += strength * self._leader_part(buyer, seller, jump)
        total = np.clip(total, -0.27, 0.24)
        anchor = self.day_position[self.last_full_day]
        base = np.array([company.base_price for company in self.companies], dtype=float)
        # 몇 년 치를 거슬러 가도 값이 터무니없어지지 않게 조금씩 제자리로 당긴다
        level = _pull_back(total, 0.008)
        self.closes = snap(base * np.exp(level - level[anchor]))
        index_level = _pull_back(market, 0.004)
        index_base = np.array([row["base"] for row in self.data["indices"]])
        self.index_closes = np.round(index_base * np.exp(index_level - index_level[anchor]), 2)

        turnover = 0.0025 * 1.25 ** np.array([company.activity for company in self.companies], dtype=float)
        shares = np.array([company.listed_shares for company in self.companies], dtype=float)
        self._usual_volume = shares * turnover
        move = np.abs(total) / volatility
        busy = np.exp(0.35 * rng.standard_normal((count, stocks)) - 0.06) * (1 + 0.55 * np.maximum(0, move - 0.8))
        self._busy = np.clip(busy * (1 + 0.7 * (jump != 0)), 0.3, 4.5)
        self._usual_ticks = 900 * 1.525 ** np.array([company.activity for company in self.companies], dtype=float)

    def _leader_part(self, buyer: int, seller: int, jump: np.ndarray) -> np.ndarray:
        """공급사가 따라갈 고객사의 움직임. 같은 업종이면 업종의 몫은 이미 함께 움직이므로 뺀다."""
        part = self._own_part[:, buyer] + jump[:, buyer]
        if self._group_of[buyer] != self._group_of[seller]:
            part = part + self._group_part[:, buyer]
        return part

    def _make_events(self) -> dict[date, list[Event]]:
        """계약 공시와 기사가 나온 때. 값이 꼭 오르지는 않는다."""
        rng = np.random.default_rng([self.seed, 2])
        found: dict[date, list[Event]] = {}
        revenue = {row["code"]: row.get("yearly_revenue") or 1e12 for row in self.data["companies"]}

        def add(code: str, at: str, size: float) -> None:
            moment = datetime.fromisoformat(at)
            day, minute = moment.date(), (moment.hour - 8) * 60 + moment.minute
            if minute >= AUCTION or not market_calendar.is_trading_day(day):
                day, minute = market_calendar.next_trading_day(day), REGULAR
            if day in self.day_position:
                found.setdefault(day, []).append(Event(self.position[code], max(minute, 1), size))

        for contract in self.data["contracts"]:
            weight = min(0.075, 0.015 + 0.5 * contract["amount"] / revenue[contract["seller"]])
            add(contract["seller"], contract["disclosed_at"], weight * rng.uniform(-0.35, 1.25))
            if contract["terminated_at"]:
                add(contract["seller"], contract["terminated_at"], -0.03 * rng.uniform(0.2, 1.6))
        for article in self.data["news"]:
            code = article["codes"][0]
            volatility = self.companies[self.position[code]].volatility
            add(code, article["at"], volatility * rng.uniform(-0.5, 0.9))
        return found

    def _make_follow(self, own: np.ndarray) -> dict[tuple[int, int], np.ndarray]:
        """(공급사, 고객사)마다 날마다의 따라간 비율. 고객사가 크게 움직인 날에도 열에 셋은 따라가지 않는다."""
        rng = np.random.default_rng([self.seed, 3])
        ends: dict[tuple[str, str], date | None] = {}
        for contract in self.data["contracts"]:
            if contract["buyer"]:
                stopped = contract["terminated_at"]
                ends[contract["seller"], contract["buyer"]] = datetime.fromisoformat(stopped).date() if stopped else None
        follow = {}
        for (seller, buyer), end in ends.items():
            i, j = self.position[seller], self.position[buyer]
            strength = rng.uniform(0.25, 0.9)
            days = len(self.days)
            follows = rng.random(days) < 0.7
            size = strength * rng.uniform(0.4, 1.4, days)
            big = np.abs(own[:, j]) > 1.1 * self._own_scale[j]
            alive = np.array([end is None or day <= end for day in self.days])
            follow[i, j] = np.where(big & follows & alive, size, 0.0)
        return follow

    # --- 분 단위 길 ---

    def _make_paths(self, day: date) -> tuple[np.ndarray, np.ndarray]:
        """그날 08:00부터 20:00까지 분마다의 로그 등락률. (종목별 [40, 721], 지수별 [2, 721])"""
        at = self.day_position[day]
        rng = np.random.default_rng([self.seed, 4, day.toordinal()])
        market = _bridge(rng, self._market_part[at], self._index_volatility)
        group_scale = np.array([self._group_scale[self._group_of == g].mean() for g in range(len(self._groups))])
        group_value = np.array([self._group_part[at][self._group_of == g][0] / self._group_scale[self._group_of == g][0] for g in range(len(self._groups))])
        group = _bridge(rng, group_value * group_scale, group_scale)
        own = _bridge(rng, self._own_part[at], self._own_scale)
        for event in self._events.get(day, []):
            ramp = np.clip((np.arange(END + 1) - event.minute) / 4, 0, 1)
            own[event.company] += event.size * ramp

        beta = np.array([company.beta for company in self.companies])[:, None]
        group_of_stock = group[self._group_of] * (self._group_scale / group_scale[self._group_of])[:, None]
        total = beta * market[self._market_of] + group_of_stock + own
        for (seller, buyer), strength in self._follow.items():
            if strength[at]:
                leader = own[buyer] + (group_of_stock[buyer] if self._group_of[buyer] != self._group_of[seller] else 0)
                lag = int(rng.integers(1, 16))
                total[seller] += strength[at] * np.concatenate([np.zeros(lag), leader[:-lag]])

        goal = np.log(self.closes[at] / self.closes[at - 1])
        total += (goal - total[:, AUCTION])[:, None] * _toward_close()
        upper, lower = price_limits(self.closes[at - 1])
        total = np.clip(total, np.log(lower / self.closes[at - 1])[:, None], np.log(upper / self.closes[at - 1])[:, None])
        index_goal = np.log(self.index_closes[at] / self.index_closes[at - 1])
        market = market + (index_goal - market[:, AUCTION])[:, None] * _toward_close()
        return total, market

    def halts(self, day: date) -> list[tuple[str, int, int]]:
        """그날 변동성 완화 장치가 걸린 (종목, 08:00부터의 분, 그때 값)."""
        paths = self._paths(day)[0]
        found = []
        for i, code in enumerate(self.codes):
            for minute in halts(paths[i]):
                found.append((code, minute, int(snap(self.prev_close(code, day) * np.exp(paths[i][minute])))))
        return found

    # --- 체결 ---

    def ticks(self, code: str, day: date) -> DayTicks:
        i, at = self.position[code], self.day_position[day]
        company, prev_close, close = self.companies[i], int(self.closes[at - 1, i]), int(self.closes[at, i])
        path = self._paths(day)[0][i]
        rng = np.random.default_rng([self.seed, 5, day.toordinal(), int(code)])
        busy = self._busy[at, i]
        expected = _shape(company.activity) * self._usual_ticks[i] * busy**0.7
        expected = expected * rng.gamma(4.0, 0.25, END) * (0.65 + 0.35 * np.minimum(6, np.abs(np.diff(path)) / (company.volatility / 19.5)))
        expected[_halted_minutes(path)] = 0
        counts = rng.poisson(expected)
        count = int(counts.sum())

        minute = np.repeat(np.arange(END), counts)
        seconds = (minute + rng.random(count)) * 60
        first = minute == REGULAR  # 09:00은 동시호가 체결이 먼저다
        seconds[first] = REGULAR * 60 + 2.5 + (seconds[first] - REGULAR * 60) * 0.95
        seconds.sort()
        # 주문 하나가 여러 건으로 나뉘어 한꺼번에 찍히는 모습
        joined = rng.random(count) < 0.35
        seconds = seconds[np.maximum.accumulate(np.where(joined, 0, np.arange(count)))] if count else seconds

        middle = prev_close * np.exp(np.interp(seconds / 60, np.arange(END + 1), path) + _flicker(rng, seconds, company.volatility))
        upper, lower = (int(value) for value in price_limits(prev_close))
        middle = np.clip(middle, lower, upper)
        step = tick_sizes(middle)
        bid = (middle // step * step).astype(np.int64)
        lean = np.clip((middle - bid) / step, 0.1, 0.9)
        buys = rng.random(count) < lean
        price = np.clip(np.where(buys, bid + tick_sizes(bid), bid), lower, upper).astype(np.int64)
        day_volume = self._usual_volume[i] * busy
        size = np.exp(1.15 * rng.standard_normal(count) - 0.66) * day_volume * 0.93 / max(count, 1)
        volume = np.maximum(1, np.round(size)).astype(np.int64)
        share = rng.random(count) < 0.28
        minute_now = seconds / 60
        nxt = (minute_now < REGULAR) | (minute_now >= AFTER) | (share & (minute_now >= REGULAR + 0.5) & (minute_now < AUCTION))

        # 시가와 종가의 동시호가. 매수·매도 구분이 없고 체결 건수도 늘지 않는다
        auction = np.array([REGULAR * 60 + rng.uniform(0.2, 2.0), CLOSE * 60 + rng.uniform(0.5, 9.0)])
        auction_price = np.array([snap(prev_close * np.exp(path[REGULAR])), close], dtype=np.int64)
        auction_volume = np.maximum(1, day_volume * np.array([rng.uniform(0.012, 0.03), rng.uniform(0.03, 0.06)])).astype(np.int64)
        auction_bid = auction_price - tick_sizes(auction_price - 1)

        parts = [
            (seconds, price, volume, np.where(buys, BUY, SELL), nxt, np.ones(count, bool), bid),
            (auction, auction_price, auction_volume, np.full(2, UNKNOWN), np.zeros(2, bool), np.zeros(2, bool), auction_bid),
        ]
        for second, extra in self.bursts.get((code, day), []):
            parts.append(self._burst(code, day, second, extra, path, prev_close))
        columns = [np.concatenate(column) for column in zip(*parts, strict=True)]
        order = np.argsort(columns[0], kind="stable")
        seconds, price, volume, side, nxt, counted, bid = (column[order] for column in columns)

        start = clock.at(day, 8)
        time = start + seconds
        sells, buyers = (side == SELL) & counted, (side == BUY) & counted
        return DayTicks(
            code=code, day=day, prev_close=prev_close, time=time, ts=time.astype(np.int64),
            price=price, volume=volume, side=side.astype(np.int8), nxt=nxt, counted=counted, bid=bid,
            cum_volume=np.cumsum(volume), sell_n=np.cumsum(sells), buy_n=np.cumsum(buyers),
            sell_vol=np.cumsum(volume * sells), buy_vol=np.cumsum(volume * buyers), amount=np.cumsum(price * volume),
        )  # fmt: skip

    def _burst(self, code: str, day: date, second: int, count: int, path: np.ndarray, prev_close: int) -> tuple[np.ndarray, ...]:
        rng = np.random.default_rng([self.seed, 6, day.toordinal(), int(code), second])
        from_open = second - 8 * 3600
        seconds = np.sort(from_open + rng.random(count) * 0.95)
        middle = float(prev_close * np.exp(np.interp(from_open / 60, np.arange(END + 1), path)))
        step = int(tick_sizes(np.array([middle]))[0])
        bid = np.full(count, int(middle // step * step))
        buys = rng.random(count) < 0.5
        price = bid + step * np.where(buys, rng.integers(1, 4, count), -rng.integers(0, 3, count))
        volume = rng.integers(1, 40, count)
        nxt = rng.random(count) < 0.28
        return seconds, price, volume, np.where(buys, BUY, SELL), nxt, np.ones(count, bool), bid

    # --- 호가 ---

    def books(self, ticks: DayTicks, times: np.ndarray) -> np.ndarray:
        """times의 때마다 10단 호가. 가격마다 잔량이 천천히 바뀌게 만들어 숫자가 마구 튀지 않는다."""
        i = self.position[ticks.code]
        books = np.zeros(len(times), dtype=BOOK)
        books["time"] = times
        if not len(times):
            return books
        last = np.searchsorted(ticks.time, times, side="right") - 1
        bid = np.where(last >= 0, ticks.bid[np.maximum(last, 0)], ticks.prev_close).astype(np.int64)
        upper, lower = (int(value) for value in price_limits(ticks.prev_close))
        usual = max(3.0, self._usual_volume[i] / self._usual_ticks[i])
        ask = bid + tick_sizes(bid)
        for level in range(10):
            for name, price, inside in (("ask", ask, ask <= upper), ("bid", bid, bid >= lower)):
                volume = self._depth(ticks.code, price, times, level, usual, name == "ask")
                books[f"{name}_prices"][:, level] = np.where(inside, price, 0)
                books[f"{name}_volumes"][:, level] = np.where(inside, volume, 0)
            ask = ask + tick_sizes(ask)
            bid = bid - tick_sizes(bid - 1)
        return books

    def _depth(self, code: str, price: np.ndarray, times: np.ndarray, level: int, usual: float, is_ask: bool) -> np.ndarray:
        salt = np.uint64(int(code) * 2 + is_ask)
        slow = times / 45
        block = np.floor(slow)
        blend = slow - block
        steady = (1 - blend) * _noise(price, block, salt) + blend * _noise(price, block + 1, salt)
        quick = _noise(price, np.floor(times * 5), salt + np.uint64(7))
        round_price = np.where(price % (tick_sizes(price) * 10) == 0, 1.9, 1.0)
        shape = (0.7, 1.0, 1.15, 1.2, 1.15, 1.1, 1.0, 0.95, 0.9, 0.85)[level]
        depth = usual * 14 * shape * round_price * np.exp(1.5 * (steady - 0.5)) * (0.88 + 0.24 * quick)
        return np.maximum(1, depth).astype(np.uint32)

    # --- 지수 ---

    def index_values(self, name: str, day: date, times: np.ndarray) -> np.ndarray:
        """times(Unix 초)마다의 지수. 09:00 전에는 전날 종가, 15:30 뒤에는 그날 종가다."""
        k, at = self.markets.index(name), self.day_position[day]
        path = self._paths(day)[1][k]
        minute = np.clip((np.asarray(times, dtype=float) - clock.at(day, 8)) / 60, REGULAR, CLOSE)
        wobble = (_noise(np.zeros(len(minute)), np.floor(minute * 12), np.uint64(k + 1)) - 0.5) * self._index_volatility[k] * 0.02
        wobble = np.where((minute <= REGULAR) | (minute >= AUCTION), 0, wobble)
        value = self.index_closes[at - 1, k] * np.exp(np.interp(minute, np.arange(END + 1), path) + wobble)
        value = np.where(minute >= AUCTION, self.index_closes[at, k], value)
        return np.round(value, 2)

    def index_prev_close(self, name: str, day: date) -> float:
        return float(self.index_closes[self.day_position[day] - 1, self.markets.index(name)])

    # --- 1분봉이 없는 옛날의 일봉 ---

    def daily_bars(self, until: date) -> dict[str, np.ndarray]:
        """1분봉을 만들지 않는 옛날의 일봉. until 앞날까지. [날, 종목] 모양의 배열들이다."""
        last = self.day_position[until]
        rng = np.random.default_rng([self.seed, 7])
        volatility = np.array([company.volatility for company in self.companies])
        draws = rng.standard_normal((3, len(self.days), len(self.companies)))[:, 1:last]
        previous, close = self.closes[: last - 1], self.closes[1:last]
        start = previous * np.exp(0.3 * np.log(close / previous) + 0.25 * volatility * draws[0])
        high = np.maximum(start, close) * np.exp(np.abs(draws[1]) * 0.45 * volatility)
        low = np.minimum(start, close) * np.exp(-np.abs(draws[2]) * 0.45 * volatility)
        upper, lower = price_limits(previous)
        opens = snap(np.clip(start, lower, upper))
        highs = np.maximum.reduce([snap(np.clip(high, lower, upper)), opens, close])
        lows = np.minimum.reduce([snap(np.clip(low, lower, upper)), opens, close])
        volume = np.maximum(1, self._usual_volume * self._busy[1:last]).astype(np.int64)
        middle = (opens + highs + lows + close) / 4
        return {"day": np.array(self.days[1:last]), "open": opens, "high": highs, "low": lows, "close": close, "volume": volume, "traded_value": (middle * volume).astype(np.int64)}

    def index_daily_bars(self, until: date) -> dict[str, np.ndarray]:
        """[날, 지수] 모양의 배열들."""
        last = self.day_position[until]
        rng = np.random.default_rng([self.seed, 8])
        spread = self._index_volatility
        draws = rng.standard_normal((3, len(self.days), len(self.markets)))[:, 1:last]
        previous, close = self.index_closes[: last - 1], self.index_closes[1:last]
        start = previous * np.exp(0.3 * np.log(close / previous) + 0.2 * spread * draws[0])
        high = np.maximum(start, close) * np.exp(np.abs(draws[1]) * 0.35 * spread)
        low = np.minimum(start, close) * np.exp(-np.abs(draws[2]) * 0.35 * spread)
        return {"day": np.array(self.days[1:last]), "open": np.round(start, 2), "high": np.round(high, 2), "low": np.round(low, 2), "close": close, "previous": previous}


# --- 가격 계산. 배열을 한 번에 다룬다 ---

_LIMITS = np.array([2_000, 5_000, 20_000, 50_000, 200_000, 500_000])
_STEPS = np.array([1, 5, 10, 50, 100, 500, 1_000], dtype=np.int64)


def tick_sizes(price: np.ndarray | int) -> np.ndarray:
    """shared.tick_size와 같은 표. 시험이 두 표가 같은지 본다."""
    return _STEPS[np.searchsorted(_LIMITS, price, side="right")]


def snap(price: np.ndarray | float) -> np.ndarray:
    """가장 가까운 유효 가격."""
    price = np.asarray(price, dtype=float)
    step = tick_sizes(price)
    return np.maximum(1, (np.round(price / step) * step)).astype(np.int64)


def price_limits(prev_close: np.ndarray | int) -> tuple[np.ndarray, np.ndarray]:
    """상한가와 하한가. 기준 가격의 30%를 호가 단위 아래로 버린 폭이다."""
    prev_close = np.asarray(prev_close, dtype=np.int64)
    step = tick_sizes(prev_close)
    width = prev_close * 3 // 10 // step * step
    upper = prev_close + width
    return upper - upper % tick_sizes(upper), prev_close - width


# --- 도우미 ---


def _company(row: dict) -> Company:
    return Company(
        code=row["code"], name=row["name"], market=row["market"], sector=row["sector"], group=row["group"],
        base_price=row["base_price"], listed_shares=row["listed_shares"], volatility=row["daily_volatility_pct"] / 100,
        beta=row["beta"], activity=row["activity"], founded=row.get("founded"), ceo=row.get("ceo"),
        homepage=row.get("homepage"), summary=row["summary"],
    )  # fmt: skip


def _calm_and_storm(rng: np.random.Generator, count: int, width: int) -> np.ndarray:
    """조용한 때와 흔들리는 때가 이어지게 하는 배수. 평균은 1에 가깝다."""
    steps = rng.standard_normal((count, width)) * 0.08
    level = np.zeros((count, width))
    for i in range(1, count):
        level[i] = 0.97 * level[i - 1] + steps[i]
    return np.exp(level - 0.05)


def _pull_back(change: np.ndarray, strength: float) -> np.ndarray:
    level = np.zeros_like(change)
    for i in range(1, len(change)):
        level[i] = level[i - 1] * (1 - strength) + change[i]
    return level


@lru_cache(maxsize=1)
def _regular_spread() -> tuple[np.ndarray, np.ndarray]:
    """정규장 안에서 값이 흔들리는 몫. 장이 열린 직후와 닫히기 직전에 크다. (분마다의 몫, 쌓은 몫)"""
    minute = np.arange(END + 1, dtype=float)
    weight = np.where((minute > REGULAR) & (minute <= AUCTION), 1 + 3 * np.exp(-(minute - REGULAR) / 15) + 0.7 * np.exp(-(AUCTION - minute) / 20), 0)
    weight = weight / weight.sum()
    return weight, np.cumsum(weight)


@lru_cache(maxsize=1)
def _toward_close() -> np.ndarray:
    return np.clip((np.arange(END + 1) - REGULAR) / (AUCTION - REGULAR), 0, 1)


def _bridge(rng: np.random.Generator, value: np.ndarray, scale: np.ndarray) -> np.ndarray:
    """하루 끝에 value로 닿는 길을 여럿 만든다. [줄, 721]"""
    lines = len(value)
    value, scale = value[:, None], scale[:, None]
    minute = np.arange(END + 1, dtype=float)
    weight, spread = _regular_spread()
    gap = 0.3 * value + 0.22 * scale * rng.standard_normal((lines, 1))
    walk = np.cumsum(rng.standard_normal((lines, END + 1)) * np.sqrt(weight), axis=1)
    regular = gap + spread * (value - gap) + 0.85 * scale * (walk - spread * walk[:, -1:])
    before = np.clip(minute / 50, 0, 1)
    early = np.cumsum(rng.standard_normal((lines, END + 1)) * (minute <= 50), axis=1) * 0.012 * scale
    early = early - before * early[:, 50:51]
    late = np.cumsum(rng.standard_normal((lines, END + 1)) * (minute > AFTER), axis=1) * 0.011 * scale
    return np.where(minute < REGULAR, gap * before * 0.9 + early, regular + late)


@lru_cache(maxsize=32)
def _shape(activity: int) -> np.ndarray:
    """하루 체결이 분마다 나뉘는 몫. 장 시작 전과 마감 뒤에는 조금만 거래된다."""
    minute = np.arange(END, dtype=float)
    since, until = minute - REGULAR, AUCTION - minute
    regular = 1 + 6 * np.exp(-since / 9) + 1.6 * np.exp(-since / 55) + 0.9 * np.exp(-until / 22)
    quiet = 0.012 * activity  # 거래가 적은 종목은 NXT에서 더 드물게 거래된다
    early = quiet * (1 + 1.5 * np.exp(-minute / 6) + 1.2 * np.exp(-(50 - minute) / 8))
    late = quiet * (0.35 + 1.4 * np.exp(-(minute - AFTER) / 35))
    weight = np.zeros(END)
    weight[:50] = early[:50]
    weight[REGULAR:AUCTION] = regular[REGULAR:AUCTION]
    weight[AFTER:] = late[AFTER:]
    return weight / weight[REGULAR:AUCTION].sum()


def halts(path: np.ndarray) -> list[int]:
    """전날 종가에서 10% 넘게 벗어난 첫 분. 변동성 완화 장치(VI)가 걸린 것으로 흉내 낸다."""
    beyond = np.flatnonzero(np.abs(np.exp(path[REGULAR + 1 : AUCTION - 3]) - 1) >= 0.10)
    return [int(beyond[0]) + REGULAR + 1] if len(beyond) else []


def _halted_minutes(path: np.ndarray) -> np.ndarray:
    return np.array([minute + i for minute in halts(path) for i in (0, 1)], dtype=int)


def _flicker(rng: np.random.Generator, seconds: np.ndarray, volatility: float) -> np.ndarray:
    """분과 분 사이의 잔떨림. 분이 시작할 때 0으로 돌아와 큰 흐름을 바꾸지 않는다."""
    count = len(seconds)
    if count < 2:
        return np.zeros(count)
    walk = np.cumsum(rng.standard_normal(count)) * volatility * 0.045 / np.sqrt(count / 400)
    minute = (seconds // 60).astype(np.int64)
    first = np.flatnonzero(np.diff(minute, prepend=-1))
    return walk - np.interp(np.arange(count), first, walk[first])


def _noise(a: np.ndarray, b: np.ndarray, salt: np.uint64) -> np.ndarray:
    """(a, b)만으로 정해지는 0~1 사이의 값. 앞의 값을 기억하지 않고 아무 때나 구할 수 있다."""
    with np.errstate(over="ignore"):
        x = np.asarray(a).astype(np.int64).astype(np.uint64) * np.uint64(0x9E3779B97F4A7C15)
        x = x ^ (np.asarray(b).astype(np.int64).astype(np.uint64) * np.uint64(0xC2B2AE3D27D4EB4F)) ^ (salt * np.uint64(0x165667B19E3779F9))
        x = (x ^ (x >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
        x = (x ^ (x >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
        x = x ^ (x >> np.uint64(31))
    return (x >> np.uint64(11)).astype(float) / float(1 << 53)
