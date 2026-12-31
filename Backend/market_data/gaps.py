"""빠진 체결을 찾고, LS에 다시 물어 채운다(명세 7번).

찾기: 바로 앞 체결과 누적 거래량이 이어지지 않으면 빠진 것이다. 늦게 오는 체결이 있어 1초 기다린 뒤 확정한다.
채우기: 키마다 하나씩 도는 일꾼이 급한 구멍부터 KRX와 NXT를 따로 거슬러 읽고, 앞뒤가 정확히 맞을 때만 큐에 넣는다.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

import httpx

from market_data import tick_queue
from market_data.config import Config
from market_data.gap_match import Tape, match
from market_data.ls import MAX_SKIP, PAGE, Api, Execution, LsError, Rejected, position_at
from market_data.tick import Tick
from shared import clock

log = logging.getLogger(__name__)

TRIES = 3  # 앞뒤가 맞지 않으면 다시 묻는 횟수. 빠진 직후에는 LS 조회에 아직 없을 수 있다
RETRY_SECONDS = 3.0
TROUBLE_SECONDS = 5.0  # 연결이 안 되거나 답이 이상할 때 쉬는 시간

Publish = Callable[[Sequence[Mapping[str, str | int]]], None]


class Gap:
    """빠진 곳 하나. before가 None이면 그날 처음부터 빠졌다."""

    def __init__(self, before: Tick | None, after: Tick) -> None:
        self.before = before
        self.after = after
        self.symbol = after.symbol
        self.start = before.cum_volume if before else 0
        self.missing = after.before - self.start
        self.expected = max(1, after.count - (before.count if before else 0) - 1)  # 빠졌을 체결 수. 동시호가처럼 안 세는 것도 있어 어림이다
        self.id = f"{self.symbol}-{clock.to_kst(after.ts):%Y%m%d}-{self.start}"  # 다시 찾아도 같은 이름이 된다
        self.arrived: dict[int, int] = {}  # 기다리는 사이에 늦게 온 체결
        self.walks: list[Walk] = []
        self.tries = 0
        self.wait_until = 0.0

    def message(self) -> dict[str, str | int]:
        from_ts = self.before.ts if self.before else clock.day_start(clock.to_kst(self.after.ts).date()) + 8 * 3600
        return {"kind": "gap", "gap_id": self.id, "symbol": self.symbol, "from_cum": self.start, "to_cum": self.after.cum_volume, "from_ts": from_ts, "to_ts": self.after.ts, "missing_volume": self.missing}


# --- 찾기 ---


@dataclass
class Suspect:
    """이어지지 않는 두 체결. 1초 안에 늦게 온 것이 자리를 메울 수 있다."""

    before: Tick | None
    after: Tick
    until: float
    arrived: list[Tick] = field(default_factory=list)


class GapFinder:
    def __init__(self, wait_seconds: float) -> None:
        self.wait_seconds = wait_seconds
        self.last: dict[str, Tick] = {}
        self.suspects: dict[str, list[Suspect]] = {}
        self.odd_counts = 0  # 거래량은 이어지는데 건수만 2 이상 는 횟수. 채울 자리가 없어 세기만 한다

    def see(self, tick: Tick, now: float) -> bool:
        """받은 체결마다 부른다. 이미 지나간 자리의 체결이면 거짓."""
        last = self.last.get(tick.symbol)
        if last is not None and tick.cum_volume <= last.cum_volume:
            if _day(tick) <= _day(last):
                for suspect in self.suspects.get(tick.symbol, ()):
                    suspect.arrived.append(tick)
                return False
            last = None  # 새 날이라 누적이 0부터 다시 시작한다
        self.last[tick.symbol] = tick
        if tick.cum_volume - tick.volume != (last.cum_volume if last else 0):
            self.suspects.setdefault(tick.symbol, []).append(Suspect(last, tick, now + self.wait_seconds))
        elif last is not None and tick.count - last.count >= 2:
            self.odd_counts += 1
        return True

    def confirm(self, now: float) -> list[Gap]:
        """기다린 시간이 지난 것 가운데 아직 비어 있는 곳."""
        found = []
        for symbol, suspects in list(self.suspects.items()):
            for suspect in [suspect for suspect in suspects if suspect.until <= now]:
                suspects.remove(suspect)
                found += _still_missing(suspect)
            if not suspects:
                del self.suspects[symbol]
        return found


def _still_missing(suspect: Suspect) -> list[Gap]:
    start = suspect.before.cum_volume if suspect.before else 0
    between = {tick.cum_volume: tick for tick in suspect.arrived if start < tick.cum_volume <= suspect.after.before}
    chain: list[Tick | None] = [suspect.before, *(between[cum] for cum in sorted(between)), suspect.after]
    pairs = zip(chain, chain[1:], strict=False)
    return [Gap(before, after) for before, after in pairs if after is not None and after.before > (before.cum_volume if before else 0)]


def _day(tick: Tick) -> int:
    return (tick.ts + 32_400) // 86_400


# --- 거슬러 읽기 ---


@dataclass(frozen=True)
class Page:
    """LS에 한 번 물을 것."""

    gap: Gap
    walk: Walk
    end: int
    position: str
    skip: int


class Walk:
    """거래소 하나를 구멍의 뒤에서부터 앞 체결의 초까지 거슬러 읽는다.

    한 시각에서 9,999건까지만 거슬러 갈 수 있어서, 넘으면 거기까지 읽은 가장 이른 분에서 다시 시작한다.
    한 분에 그보다 많으면 그 분 안에서 시작한다. 그러면 앞의 약 4,000건이 보인다.
    """

    def __init__(self, exchange: str, since: int, until: int) -> None:
        self.exchange = exchange
        self.since = since
        self.minute = until - until % 60 + 60
        self.skip = 0
        self.oldest = until
        self.pages = 0
        self._end: int | None = None  # 앞 체결의 초까지 닿은 쪽의 skip. 이보다 큰 쪽은 필요 없다
        self._inside: str | None = None  # 분 안에서 시작했을 때 다음 쪽의 자리
        self._flying: list[Page] = []  # 물어 놓고 답을 기다리는 쪽
        self._again: list[Page] = []  # 거절당해 다시 물을 쪽

    @property
    def is_done(self) -> bool:
        """앞 체결까지 닿았고, 그 앞에 나눠 물은 쪽도 모두 왔다."""
        return self._end is not None and not any(page.skip < self._end for page in (*self._flying, *self._again))

    def next(self, gap: Gap, ahead: int) -> Page | None:
        """ahead는 답을 기다리지 않고 미리 물어도 되는 수다. 구멍이 크면 여러 키가 나눠 읽는다."""
        if self._again:
            page = self._again.pop()
        elif self._end is not None:
            return None
        elif self._inside is not None:
            if self._flying:
                return None
            page = Page(gap, self, self.minute - 60, self._inside, 0)
        elif len(self._flying) >= ahead or self.skip > MAX_SKIP:
            return None
        else:
            page = Page(gap, self, self.minute, position_at(self.minute, self.skip), self.skip)
            self.skip += PAGE
        self._flying.append(page)
        return page

    def give_back(self, page: Page) -> None:
        self._flying.remove(page)
        if self._end is None or page.skip < self._end:
            self._again.append(page)

    def take(self, page: Page, rows: list[Execution], following: str) -> None:
        self._flying.remove(page)
        self.pages += 1
        if rows:
            self.oldest = min(self.oldest, rows[-1].ts)
        if rows and rows[-1].ts < self.since:
            self._reach(page)
        elif self._inside is not None:
            self._inside = following
            if not following:
                self._jump()
        elif not following and page.skip + PAGE <= MAX_SKIP:  # 그날의 처음까지 왔다
            self._reach(page)
        elif self.skip > MAX_SKIP and not self._flying and not self._again and self._end is None:
            self._jump()

    def _reach(self, page: Page) -> None:
        self._end = page.skip if self._end is None else min(self._end, page.skip)
        self._again = [other for other in self._again if other.skip < self._end]

    def _jump(self) -> None:
        minute = self.oldest - self.oldest % 60 + 60
        if minute < self.minute:
            self.minute, self.skip, self._inside = minute, 0, None
        elif self._inside is None:
            self._inside = ""
        else:  # LS가 더 보여 주지 않는다
            self._end = 0


# --- 채우기 ---


class Filler:
    def __init__(self, config: Config, apis: Sequence[Api], publish: Publish, is_late: Callable[[], bool]) -> None:
        self.config = config
        self.apis = list(apis)
        self.publish = publish
        self.is_late = is_late  # 받는 일이 늦어지고 있으면 채우기를 멈춘다. 받는 일이 먼저다
        self.gaps: dict[str, Gap] = {}
        self.tapes: dict[str, tuple[Tape, Tape]] = {}
        self.ranks: dict[str, int] = {}  # 0 켜 둔 전략의 종목, 1 누가 보는 종목. 없으면 2
        self.results: Counter[str] = Counter()
        self.is_evening = False
        self._tired: set[str] = set()  # 계속 거절당해 저녁까지 쉬는 키
        self._wake = asyncio.Event()

    async def run(self) -> None:
        await asyncio.gather(*(self._work(api) for api in self.apis), self._watch_focus())

    def add(self, gap: Gap) -> None:
        if gap.id in self.gaps:
            return
        self.publish([gap.message()])
        self.gaps[gap.id] = gap
        if not self.is_evening and (len(self._tired) == len(self.apis) or gap.expected > self.config.fill_max_pages * PAGE):
            self._finish(gap, "later")
        elif not self._fill_from_tapes(gap):
            self._wake.set()

    def see_late(self, tick: Tick) -> None:
        """기다리는 구멍에 들어갈 체결이 뒤늦게 왔다. 모두 왔으면 물을 것이 없다."""
        for gap in [gap for gap in self.gaps.values() if gap.symbol == tick.symbol and gap.start < tick.cum_volume <= gap.after.before]:
            gap.arrived[tick.cum_volume] = tick.volume
            if sum(gap.arrived.values()) >= gap.missing:
                self._finish(gap, "filled")

    async def run_evening(self, holes: Iterable[tuple[Tick | None, Tick]], deadline: float) -> Counter[str]:
        """장중에 못 채운 것을 마지막으로 한 번 더 묻는다. deadline(clock의 시각)까지 남은 것은 채우지 못한 것이다."""
        self.is_evening = True
        self._tired.clear()
        self.results.clear()
        for before, after in holes:
            self.add(Gap(before, after))
        while self.gaps and clock.now() < deadline:
            await asyncio.sleep(0.2)
        for gap in list(self.gaps.values()):
            self._finish(gap, "later")
        self.is_evening = False
        return Counter(self.results)

    # --- 일꾼 ---

    async def _work(self, api: Api) -> None:
        rejections = 0
        while True:
            await asyncio.sleep(api.seconds_to_next_query)
            if api.key.name in self._tired or self.is_late():
                await asyncio.sleep(0.5)
                continue
            page = self._pick()
            if page is None:
                await self._sleep_until_work()
                continue
            try:
                rows, following = await api.executions(page.gap.symbol, page.walk.exchange, page.end, page.position)
            except Rejected as error:
                self._give_back(page)
                rejections += 1
                await self._rest(api, rejections, error)
            except (httpx.HTTPError, LsError, OSError, ValueError, KeyError) as error:
                self._give_back(page)
                log.warning("%s: query failed: %s", api.key.name, type(error).__name__)
                await asyncio.sleep(TROUBLE_SECONDS)
            else:
                rejections = 0
                self._take(page, rows, following)

    async def _sleep_until_work(self) -> None:
        self._wake.clear()
        soonest = min((gap.wait_until for gap in self.gaps.values() if gap.wait_until > time.monotonic()), default=None)
        try:
            async with asyncio.timeout(None if soonest is None else max(0.01, soonest - time.monotonic())):
                await self._wake.wait()
        except TimeoutError:
            pass

    async def _rest(self, api: Api, rejections: int, error: Exception) -> None:
        """거절하면 1분 쉬고, 계속 거절하면 그 키는 저녁까지 쉰다. 모든 키가 쉬면 남은 구멍은 저녁으로 미룬다."""
        if rejections < self.config.fill_reject_limit or self.is_evening:
            if rejections == self.config.fill_reject_limit:
                api.drop_token()  # 저녁을 넘기면 LS가 그날 체결을 더 주지 않는다. 장이 끝나 실시간 연결이 끊겨도 괜찮은 때라 토큰까지 바꿔 본다
            log.warning("%s: %s. resting for %.0f seconds", api.key.name, error, self.config.fill_reject_rest_seconds)
            await asyncio.sleep(self.config.fill_reject_rest_seconds)
            return
        log.error("%s: queries keep being refused. leaving the rest to the evening", api.key.name)
        self._tired.add(api.key.name)
        if len(self._tired) == len(self.apis):
            for gap in list(self.gaps.values()):
                self._finish(gap, "later")

    def _pick(self) -> Page | None:
        """켜 둔 전략의 종목, 누가 보는 종목, 나머지 순서로. 같은 순서 안에서는 작은 구멍부터."""
        now = time.monotonic()
        busy = {gap.symbol for gap in self.gaps.values() if gap.walks}
        for gap in sorted(self.gaps.values(), key=lambda gap: (self.ranks.get(gap.symbol, 2), gap.expected)):
            if gap.wait_until > now:
                continue
            if not gap.walks:
                if gap.symbol in busy:  # 앞의 구멍이 읽은 것으로 함께 채워질 때가 많다
                    continue
                busy.add(gap.symbol)
                since = gap.before.ts if gap.before else 0
                gap.walks = [Walk(exchange, since, gap.after.ts) for exchange in ("K", "N")]
            for walk in gap.walks:
                page = walk.next(gap, ahead=max(1, gap.expected // PAGE + 1 - walk.pages))
                if page:
                    return page
        return None

    def _give_back(self, page: Page) -> None:
        """이 키가 쉬는 동안 다른 키가 대신 묻게 한다."""
        page.walk.give_back(page)
        self._wake.set()

    def _take(self, page: Page, rows: list[Execution], following: str) -> None:
        gap = page.gap
        page.walk.take(page, rows, following)
        if gap.id not in self.gaps:  # 답을 기다리는 사이에 끝났다
            return
        self.tapes.setdefault(gap.symbol, (Tape(), Tape()))[page.walk.exchange == "N"].add(rows)
        if page.walk not in gap.walks:  # 앞선 시도에서 필요 없이 미리 물어 둔 쪽이다
            return
        if not all(walk.is_done for walk in gap.walks):
            self._wake.set()
            return
        if self._fill_from_tapes(gap):
            for other in [other for other in self.gaps.values() if other.symbol == gap.symbol and not other.walks]:
                self._fill_from_tapes(other)
            return
        gap.tries += 1
        gap.walks = []
        if gap.tries >= TRIES:
            log.warning("cannot match %s (%d shares missing)", gap.id, gap.missing)
            self._finish(gap, "later")
        else:
            gap.wait_until = time.monotonic() + RETRY_SECONDS * gap.tries
            self._wake.set()

    def _fill_from_tapes(self, gap: Gap) -> bool:
        tapes = self.tapes.get(gap.symbol)
        filled = match(gap.before, gap.after, *tapes) if tapes else None
        if filled is None:
            return False
        self.publish([tick_queue.trade_fill(gap.id, tick, estimated) for tick, estimated in filled])
        self._finish(gap, "filled")
        return True

    def _finish(self, gap: Gap, state: str) -> None:
        self.publish([{"kind": "done", "gap_id": gap.id, "state": state}])
        self.results[state] += 1
        self.gaps.pop(gap.id, None)
        if not any(other.symbol == gap.symbol for other in self.gaps.values()):
            self.tapes.pop(gap.symbol, None)
        self._wake.set()

    # --- 누가 보고 있나 ---

    async def _watch_focus(self) -> None:
        """ticks:focus에는 시세 서버(view:이름)와 전략 실행 프로그램(strategy:이름)이 보는 종목을 적는다. 여럿이면 합친다."""
        client = tick_queue.connect(self.config)
        try:
            while True:
                try:
                    self.ranks = read_focus(await client.hgetall(self.config.focus_key), clock.now(), self.config.focus_seconds)
                except tick_queue.UNAVAILABLE:
                    pass  # 순서만 못 정할 뿐이라 있던 것을 쓴다
                await asyncio.sleep(1)
        finally:
            await client.aclose()


def read_focus(written: Mapping[bytes, bytes], now: float, keep_seconds: float) -> dict[str, int]:
    """오래 고치지 않은 것은 꺼진 프로그램이 남긴 것이라 보지 않는다."""
    ranks: dict[str, int] = {}
    for name, text in written.items():
        rank = 0 if name.startswith(b"strategy:") else 1
        try:
            value = json.loads(text)
            if now - float(value["t"]) > keep_seconds:
                continue
            for code in value["codes"]:
                ranks[code] = min(rank, ranks.get(code, rank))
        except (ValueError, KeyError, TypeError):
            log.warning("cannot read %s in the focus list", name.decode(errors="replace"))
    return ranks
