"""수집기가 저장하는 것과 같은 모양의 체결을 지어낸다. 테스트만 쓴다. 화면에는 나오지 않는다.

종목 하나의 하루를 `day_ticks(종목, 날짜)` 한 번으로 만든다. 같은 날짜의 체결은 언제 만들어도 같다.
수집기가 저장하는 행의 특징을 일부러 넣었다.

- ts 는 초 단위로 잘린다(LS 가 초까지만 준다). 같은 초 안의 순서는 recv_ts 와 누적 거래량으로만 알 수 있다.
- KRX 와 NXT 체결이 섞여 있고, 누적 거래량은 두 거래소를 합쳐 늘어난다.
- 아주 가끔 같은 체결이 두 번 들어오고(재접속), 몇 초에서 1분 넘게 늦게 도착한다.
- 9시 직후에는 몰려서 수신이 늦어진다.

전략의 조건이 자주 맞도록, SK하이닉스가 급하게 오르고 장비·소재 종목이 뒤따르는 날을 `SCENES` 에 정해 두었다. 장면은
22거래일마다 되풀이된다.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import date

import numpy as np

from app.market import rules
from app.market.universe import Stock, Universe

DAYS = 22  # 한 번에 만드는 거래일 수(오늘 포함)
ANCHOR = date(2026, 12, 24)  # 가격이 출발하는 날. 여기서 앞뒤로 날마다의 가격을 정한다
LEADER = "000660"  # SK하이닉스
MAIN_FOLLOWER = "042700"  # 한미반도체

# 뒤따라 움직이는 종목: 종목코드 -> (평균 지연 분, 움직임 크기). 이름이 아니라 코드로 적는다.
FOLLOWERS = {
    "042700": (3.0, 1.00), "089030": (4.0, 1.25), "003160": (5.0, 1.15), "039030": (6.0, 0.85),
    "039440": (6.0, 1.10), "036930": (5.0, 0.90), "084370": (7.0, 0.90), "281820": (6.0, 0.80),
    "240810": (6.0, 0.85), "357780": (9.0, 0.60), "005290": (9.0, 0.65), "064760": (10.0, 0.60),
    "067310": (5.0, 1.00), "095340": (6.0, 0.90), "058470": (8.0, 0.60), "319660": (7.0, 0.85),
    "403870": (7.0, 0.80), "353200": (8.0, 0.60), "402340": (1.0, 0.70),
}


@dataclass(frozen=True)
class Scene:
    minute: int  # 9시부터 몇 분 뒤에 시작하는지
    leader: float  # SK하이닉스 상승폭
    market: float  # 그날 시장 전체의 방향
    follower: str  # 한미반도체가 어떻게 됐는지: win 계속 오름, loss 잠깐 넘었다가 내림


# ANCHOR 부터 거꾸로 센 거래일을 22로 나눈 나머지 -> 그날의 장면
SCENES = {
    0: Scene(31, .042, .006, "win"), 1: Scene(28, .045, .008, "win"), 3: Scene(95, .040, .004, "win"),
    4: Scene(62, .038, -.017, "loss"), 6: Scene(44, .050, .009, "win"), 8: Scene(150, .039, -.016, "loss"),
    9: Scene(33, .041, .005, "win"), 11: Scene(210, .038, .003, "loss"), 13: Scene(57, .047, .007, "win"),
    14: Scene(80, .040, -.019, "loss"), 16: Scene(120, .040, .006, "win"), 18: Scene(40, .044, -.017, "loss"),
    19: Scene(175, .039, -.012, "win"), 21: Scene(36, .040, .005, "win"),
}

ROW = np.dtype([
    ("sid", "<u2"), ("ts", "<i8"), ("recv", "<i8"), ("venue", "u1"), ("price", "<u4"), ("volume", "<u4"),
    ("side", "u1"), ("cum", "<u8"), ("base", "<u4"), ("flag", "u1"),
])
KRX, NXT = 0, 1
BUY, SELL = 1, 2

_EDGES = np.array([2_000, 5_000, 20_000, 50_000, 200_000, 500_000])
_TICKS = np.array([1, 5, 10, 50, 100, 500, 1_000])


def _pace(rank: int) -> tuple[int, float]:
    """시가총액 순위마다 (하루 체결 건수, 하루에 거래되는 주식의 비율)."""
    count = 11_000 if rank < 2 else 6_500 if rank < 10 else 3_600 if rank < 40 else 2_000
    return count, 0.0022 if rank < 10 else 0.006 if rank < 60 else 0.013


def ticks_of(price: np.ndarray) -> np.ndarray:
    return _TICKS[np.searchsorted(_EDGES, price, side="right")]


def nearest_tick(price: float) -> int:
    tick = rules.tick_size(price)
    return max(int(round(price / tick)) * tick, tick)


def first_price(s: Stock) -> int:
    """ANCHOR 의 기준가. 넣어 둔 종목 목록에는 가격이 없어서 시가총액을 상장 주식 수로 나눈다."""
    return nearest_tick(s.market_cap / s.shares)


def _rng(*key) -> np.random.Generator:
    digest = hashlib.blake2b("|".join(map(str, key)).encode(), digest_size=8).digest()
    return np.random.default_rng(int.from_bytes(digest, "big"))


def pick_symbols(universe: Universe, kospi: int = 72, kosdaq: int = 38) -> list[Stock]:
    """시가총액 상위 보통주와, 뒤따라 움직이는 종목."""
    stocks = [s for s in universe.by_symbol.values() if s.is_common and not s.halted and s.shares > 0]
    stocks.sort(key=lambda s: -s.market_cap)
    chosen = {s.symbol: s for s in [s for s in stocks if s.market == "KOSPI"][:kospi]}
    chosen |= {s.symbol: s for s in [s for s in stocks if s.market == "KOSDAQ"][:kosdaq]}
    chosen |= {c: universe.by_symbol[c] for c in FOLLOWERS if c in universe}
    return sorted(chosen.values(), key=lambda s: -s.market_cap)


def trading_days(last: date, n: int = DAYS) -> list[date]:
    days = [last]
    while len(days) < n:
        days.append(rules.prev_trading_day(days[-1]))
    return days[::-1]


def _sigmoid(m: np.ndarray, start: float, width: float) -> np.ndarray:
    """start 에서 시작해 width 분에 걸쳐 0 에서 1 로."""
    x = np.clip((m - start) / width, 0, 1)
    return x * x * (3 - 2 * x)


def _pull(away: float) -> float:
    """처음 가격에서 로그로 away 만큼 멀어졌을 때 하루에 되돌리는 양. 장면이 되풀이돼도 가격이 끝없이 오르지 않게 한다."""
    return 0.5 * min(max(away, -0.06), 0.06)


class Generator:
    def __init__(self, universe: Universe, last_day: date, symbols: list[Stock] | None = None, seed: str = "stock-studio"):
        self.symbols = symbols or pick_symbols(universe)
        self.days = trading_days(last_day)
        self.seed = seed
        self.index = {s.symbol: i for i, s in enumerate(self.symbols)}
        self._after: list[date] = []  # ANCHOR 부터 마지막 날까지
        while (day := rules.next_trading_day(self._after[-1]) if self._after else ANCHOR) <= max(last_day, ANCHOR):
            self._after.append(day)
        self._before: list[date] = []  # ANCHOR 바로 앞날부터 첫날까지, 거꾸로
        while (day := rules.prev_trading_day(self._before[-1] if self._before else ANCHOR)) >= self.days[0]:
            self._before.append(day)
        ago = {day: -i for i, day in enumerate(self._after)} | {day: i + 1 for i, day in enumerate(self._before)}
        self.scenes = {day: SCENES.get(n % DAYS) for day, n in ago.items()}
        self._paths: dict[tuple[str, date], tuple[np.ndarray, np.ndarray]] = {}
        self._bases: dict[tuple[str, date], int] = {}
        for s in self.symbols:
            self._build(s)

    # ---- 가격이 지나갈 길 (1분 간격 391개 점) ----

    def _build(self, s: Stock) -> None:
        """ANCHOR 의 기준가에서 출발해, 앞뒤로 하루씩 가며 날마다의 기준가와 길을 정한다."""
        base = first = first_price(s)
        for day in self._after:
            path, fade, surge = self._shape(s, day)
            path = path - _pull(math.log(base / first)) * fade
            self._keep(s, day, base, path, surge)
            base = nearest_tick(base * math.exp(path[-1]))
        self._bases[(s.symbol, rules.next_trading_day(self._after[-1]))] = base  # 마지막 날의 종가
        close = first
        for day in self._before:
            path, fade, surge = self._shape(s, day)
            path = path + _pull(math.log(close / first)) * fade
            close = nearest_tick(close / math.exp(path[-1]))
            self._keep(s, day, close, path, surge)

    def _keep(self, s: Stock, day: date, base: int, path: np.ndarray, surge: np.ndarray) -> None:
        self._bases[(s.symbol, day)] = base
        if day >= self.days[0]:
            self._paths[(s.symbol, day)] = (math.log(base) + path, surge)

    def _shape(self, s: Stock, day: date) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """그날의 (기준가에서 벗어난 로그 폭, 되돌림이 나타나는 모양, 분마다 거래가 늘어난 정도)."""
        minutes, bars = np.arange(391, dtype=float), np.arange(390)
        rank, scene = self.index[s.symbol], self.scenes[day]
        sigma = 0.011 if rank < 20 else 0.016 if rank < 70 else 0.023
        r = _rng(self.seed, "path", s.symbol, day)
        market = scene.market if scene else _rng(self.seed, "market", day).normal(0.0005, 0.007)
        mr = _rng(self.seed, "market-path", day)
        m_noise = np.concatenate([[0], np.cumsum(mr.normal(0, 0.0045 / np.sqrt(390), 390))])
        m_path = market * (1 - np.exp(-minutes / 45)) / (1 - np.exp(-390 / 45)) + (m_noise - minutes / 390 * m_noise[-1])

        in_scene = scene is not None and (s.symbol == LEADER or s.symbol in FOLLOWERS)
        profile = 0.8 + 1.8 * np.exp(-bars / 25)
        steps = r.normal(0, 1, 390) * profile
        own = np.concatenate([[0], np.cumsum(steps)]) * sigma / np.sqrt((profile**2).sum())
        gap = r.normal(0, sigma * 0.25)
        beta = 0.8 + 0.4 * r.random()
        path = gap + beta * m_path + own * (0.45 if in_scene else 1.0)
        surge = np.zeros(390)  # 거래가 몇 배로 늘어나는지(0 이면 평소)

        if scene and s.symbol == LEADER:
            path = path * 0.35 + scene.leader * _sigmoid(minutes, scene.minute, 7)
            path -= 0.006 * _sigmoid(minutes, scene.minute + 90, 120)
            peak = scene.minute + 4.5  # 거래는 상승폭이 3%를 넘는 즈음에 가장 많다
            surge += 14 * np.exp(-(((bars - peak) / 2.6) ** 2)) + 3 * np.exp(-(bars - peak) / 12) * (bars > peak)
        elif scene and s.symbol in FOLLOWERS:
            lag, size = FOLLOWERS[s.symbol]
            start = scene.minute + 3 + lag * (0.6 + 0.8 * r.random())
            if s.symbol == MAIN_FOLLOWER:
                follows = scene.follower == "win"
                path = path * 0.30
            else:
                follows = r.random() < (0.62 if scene.market > 0 else 0.38)
            if follows:
                path += size * (0.040 + 0.018 * r.random()) * _sigmoid(minutes, start, 14 + 8 * r.random())
                path -= 0.008 * _sigmoid(minutes, start + 70, 100)
            else:
                path += size * 0.011 * _sigmoid(minutes, start, 3) - size * 0.036 * _sigmoid(minutes, start + 4, 22)
            surge += 5 * np.exp(-np.maximum(bars - start, 0) / 8) * (bars >= start)
        elif r.random() < 0.045:  # 그 종목만의 급등락
            jump = r.choice([1, 1, 1, -1]) * (0.05 + 0.16 * r.random() ** 2) * (0.5 if rank < 20 else 1.0)
            start = r.integers(5, 330)
            path += jump * _sigmoid(minutes, start, 12 + 30 * r.random())
            surge += 7 * np.exp(-np.maximum(bars - start, 0) / 20) * (bars >= start)
        # 장면이 있는 종목은 오후 2시부터, 나머지는 하루에 걸쳐 되돌린다
        return path, _sigmoid(minutes, 300, 85) if in_scene else minutes / 390, surge

    def base_price(self, symbol: str, day: date) -> int:
        return self._bases[(symbol, day)]

    def close_price(self, symbol: str, day: date) -> int:
        return self._bases[(symbol, rules.next_trading_day(day))]

    def usual_sizes(self) -> dict[str, float]:
        """종목마다 평소 체결 한 건의 주식 수."""
        paces = {s: _pace(rank) for s, rank in self.index.items()}
        return {s.symbol: max(s.shares * paces[s.symbol][1] / paces[s.symbol][0], 1) for s in self.symbols}

    # ---- 체결 ----

    def day_ticks(self, s: Stock, day: date) -> np.ndarray:
        """하루치 체결을 도착한 순서대로."""
        r = _rng(self.seed, "ticks", s.symbol, day)
        rank = self.index[s.symbol]
        path, surge = self._paths[(s.symbol, day)]
        base = self.base_price(s.symbol, day)
        low, high = rules.price_limits(base)

        n_day, turnover = _pace(rank)
        n_day *= np.exp(r.normal(0, 0.18))
        m = np.arange(390)
        shape = 1 + 3.2 * np.exp(-m / 18) + 0.8 * np.exp((m - 380) / 18)
        shape[0] *= 2.5
        shape[380:] = 0  # 15:20 부터는 동시호가라 체결이 없다
        rate = shape / shape.sum() * n_day * (1 + surge)
        counts = r.poisson(rate)
        minute = np.repeat(m, counts)
        t = minute * 60 + r.random(len(minute)) * 60  # 9시부터 지난 초
        t.sort()
        venue = np.where((r.random(len(t)) < 0.14) & (rank < 60) & (t > 30), NXT, KRX).astype("u1")

        log_mid = np.interp(t / 60, np.arange(391), path)
        shares = s.shares * turnover * np.exp(r.normal(0, 0.3))
        mean_size = max(shares / n_day, 1.0)
        size = r.lognormal(np.log(mean_size) - 0.6, 1.1, len(t)) * (1 + 0.12 * surge[np.minimum(minute, 389)])

        parts = [(t, log_mid, size, venue)]
        # 시가·종가 단일가 매매는 한 번에 크게 체결된다
        parts.append((np.array([r.random() * 4]), path[:1], np.array([shares * 0.03]), np.array([KRX], "u1")))
        parts.append((np.array([23_400 + r.random() * 29]), path[-1:], np.array([shares * 0.05]), np.array([KRX], "u1")))
        # KRX 애프터마켓 16:00~20:00
        k = r.poisson(n_day * 0.03)
        after = np.sort(25_200 + r.random(k) * 14_400)
        walk = path[-1] + np.cumsum(r.normal(0, 0.0004, k))
        parts.append((after, walk, r.lognormal(np.log(mean_size) - 0.9, 1, k), np.full(k, KRX, "u1")))
        if rank < 60:  # NXT 프리마켓 08:00~08:50, 애프터마켓 15:40~20:00
            k = r.poisson(n_day * 0.04)
            pre = np.sort(-3_600 + r.random(k) * 3_000)
            drift = np.log(base) + (path[0] - np.log(base)) * (pre + 3_600) / 3_600
            parts.append((pre, drift + r.normal(0, 0.0008, k), r.lognormal(np.log(mean_size) - 0.9, 1, k), np.full(k, NXT, "u1")))
            k = r.poisson(n_day * 0.03)
            late = np.sort(24_000 + r.random(k) * 15_600)
            # 같은 주식이라 두 거래소의 가격이 따로 벌어지지 않는다. KRX 의 가격을 따라가며 조금씩만 다르다
            near = np.interp(late, [23_400, *after], [path[-1], *walk]) + r.normal(0, 0.0004, k)
            parts.append((late, near, r.lognormal(np.log(mean_size) - 0.9, 1, k), np.full(k, NXT, "u1")))
        t, log_mid, size, venue = (np.concatenate(x) for x in zip(*parts))
        order = np.argsort(t, kind="stable")
        t, log_mid, size, venue = t[order], log_mid[order], size[order], venue[order]

        mid = np.exp(log_mid + r.normal(0, 0.00012, len(t)))
        slope = np.gradient(log_mid) if len(t) > 1 else np.zeros(len(t))
        buy = r.random(len(t)) < np.clip(0.5 + slope * 1_500, 0.15, 0.85)
        tick = ticks_of(mid)
        price = np.where(buy, np.ceil(mid / tick), np.floor(mid / tick)) * tick
        price[(t >= 23_400) & (t < 23_460)] = self.close_price(s.symbol, day)  # 종가 단일가
        price = np.clip(price, low, high).astype("<u4")
        volume = np.maximum(np.round(size), 1).astype("<u4")

        rows = np.zeros(len(t), ROW)
        opening = rules.at(day, rules.REGULAR_OPEN)
        rows["sid"] = self.index[s.symbol]
        rows["ts"] = opening + np.floor(t).astype("<i8")
        latency = 0.06 + r.exponential(0.05, len(t)) + 1.1 * np.exp(-np.abs(t) / 70) * r.random(len(t)) * (t >= 0)
        late_rows = r.random(len(t)) < 0.0003
        latency[late_rows] += r.uniform(3, 90, late_rows.sum())
        rows["recv"] = ((opening + t + latency) * 1e6).astype("<i8")
        rows["venue"] = venue
        rows["price"] = price
        rows["volume"] = volume
        rows["side"] = np.where(buy, BUY, SELL)
        rows["cum"] = np.cumsum(volume, dtype="<u8")
        rows["base"] = base
        first = np.flatnonzero(venue == KRX)
        if len(first):
            rows["flag"][first[0]] = 1  # 이 행에는 원본 메시지(raw)도 채운다
        twice = rows[r.random(len(rows)) < 0.0002].copy()
        twice["recv"] += 400_000
        twice["flag"] = 0
        rows = np.concatenate([rows, twice])
        return rows[np.argsort(rows["recv"], kind="stable")]

    def all_ticks(self, day: date) -> np.ndarray:
        rows = np.concatenate([self.day_ticks(s, day) for s in self.symbols])
        return rows[np.argsort(rows["recv"], kind="stable")]
