"""전략 하나를 VM으로 켜고 끝난 1분봉을 넣어 결과를 받는다.

실행: python strategy.py 전략.alc --code 095610 --leader 000660                    장중 봉이 끝날 때마다 돌린다
      python strategy.py 전략.alc --code 095610 --leader 000660 --day 2026-12-24   저장한 하루를 한 번에 돌린다
VM은 따로 켜지는 프로그램이라, 전략이 잘못돼 VM이 꺼져도 시세 서버는 멈추지 않는다.
VM에 넣고 받는 말의 모양은 alchemy/spec/stream.md에 있다.
"""

import argparse
import asyncio
import json
import logging
import os
import sys
import threading
from asyncio.subprocess import PIPE, Process
from bisect import bisect_right
from collections.abc import AsyncIterator, Iterable, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from candles import TSV_COLUMNS, to_tsv_row
from live import Live
from loaders import (
    load_finished_from_server,
    load_forming_from_server,
    load_from_samples,
    load_from_server,
    load_orderbooks_from_server,
)
from stored_candles import LEADER_COLUMNS

if sys.platform == "linux":
    import resource

logger = logging.getLogger("uvicorn.error")

# 결과 한 줄이 기본 한도(64KB)를 넘으면 읽다가 실패한다
MAX_RESULT_BYTES = 4 * 1024 * 1024
NO_RESULT = "VM이 결과를 내지 않고 꺼졌습니다."
TOO_BIG = "결과가 너무 커서 끝까지 돌리지 못했습니다. 종목이나 기간, plot으로 그리는 선을 줄여 주세요."
# 지난 봉을 돌리는 VM이 이보다 많이 쓰면 VM만 꺼진다. 시세 서버의 한도(docker-compose.yml)보다 작아야 실시간 시세가 안전하다
MAX_VM_MEMORY_BYTES = 900 * 1024 * 1024
# 결과에서 plots, markers, hlines는 이 순서로 이어져 있다(alchemy/vm/src/report.rs)
DRAWINGS_START, DRAWINGS_END = b'"plots":[', b'],"signals":['
NO_DRAWINGS = b'],"markers":[],"hlines":['


class StrategyError(Exception):
    """전략이나 봉이 잘못돼 VM이 꺼졌다. errors의 모양은 이슈 #72와 같다."""

    def __init__(self, errors: list[dict]):
        super().__init__("; ".join(error["message"] for error in errors))
        self.errors = errors


@dataclass(frozen=True)
class Account:
    """처음 가진 돈(원)과 사고팔 때 내는 비율(%). 수수료는 살 때와 팔 때 각각, 세금은 팔 때만 낸다."""

    cash: int
    fee_pct: float = 0
    tax_pct: float = 0

    def to_options(self) -> list[str]:
        # VM은 1e-05 같은 글자를 읽지 못한다
        return ["--cash", str(self.cash), "--fee", f"{self.fee_pct:.6f}", "--tax", f"{self.tax_pct:.6f}"]


class LeaderPrices:
    """봉마다 붙여 넣을 기준 종목의 값. 거래가 없던 분에는 봉이 없으므로, 그때까지 끝난 마지막 봉을 쓴다."""

    def __init__(self, code: str | None):
        self.code = code
        self._candles: dict[str, dict] = {}  # 봉이 끝난 시각 -> 봉
        self._times: list[str] = []

    def add(self, candles: Iterable[dict]) -> None:
        if new := {candle["bar_close_time"]: candle for candle in candles if candle["code"] == self.code}:
            self._candles |= new
            self._times = sorted(self._candles)

    def create_header(self) -> str:
        return "\t".join([*TSV_COLUMNS, *(LEADER_COLUMNS if self.code else ())])

    def create_row(self, candle: dict) -> str:
        if self.code is None:
            return to_tsv_row(candle)
        count = bisect_right(self._times, candle["bar_close_time"])
        latest = self._candles[self._times[count - 1]] if count else {}
        values = [self.code, latest.get("close"), latest.get("prev_close")]
        return "\t".join([to_tsv_row(candle), *("" if value is None else str(value) for value in values)])


class StrategyRun:
    """켜져 있는 VM 하나. 전략 하나와 종목 하나를 맡고, 계좌(Account)를 주면 여러 종목을 맡는다."""

    def __init__(self, process: Process, codes: list[str], leader: str | None):
        self.codes = codes
        self.leader = leader
        self.pending_orders: dict[str, dict] = {}  # 종목 코드 -> 다음 봉에서 체결될 주문
        self.started: dict = {}  # 봉을 넣기 전의 결과. 봉 하나의 길이(interval)를 알 수 있다
        self._process = process
        self._leader_prices = LeaderPrices(leader)
        self._last_close_time = ""
        self._last_codes: set[str] = set()  # 마지막 시각에 이미 넣은 종목

    async def feed(self, candles: Iterable[dict]) -> AsyncIterator[dict]:
        """끝난 봉을 시간순으로 넣고 봉마다 결과를 준다.

        기준 종목의 봉도 함께 받는다. 이미 넣은 시각의 봉이 고쳐져서 다시 와도 넣지 않는다.
        같은 시각에는 codes에 적힌 순서대로 넣는다. 다른 종목이 다음 시각으로 넘어간 뒤에 온 봉은 VM이 받지 않아 버린다.
        """
        candles = list(candles)
        self._leader_prices.add(candles)
        for candle in _sort_targets(candles, self.codes):
            code, close_time = candle["code"], candle["bar_close_time"]
            if close_time < self._last_close_time or (close_time == self._last_close_time and code in self._last_codes):
                continue
            if close_time > self._last_close_time:
                self._last_close_time, self._last_codes = close_time, set()
            self._last_codes.add(code)
            result = await self._send(self._leader_prices.create_row(candle))
            self.pending_orders.pop(code, None)
            if order := result.get("pending_order"):
                self.pending_orders[code] = order
            yield result

    async def finish(self) -> list[dict]:
        """더 넣을 봉이 없다고 알리고 남은 결과를 모두 받는다. 체결을 기다리던 주문이 있으면 취소된 결과가 있다."""
        self._process.stdin.close()
        results = []
        while line := await self._process.stdout.readline():
            results.append(_read_result(line))
        self.pending_orders.clear()
        return results

    async def send_header(self) -> None:
        """전략이 틀렸으면 여기서 StrategyError가 난다."""
        self.started = await self._send(self._leader_prices.create_header())

    async def _send(self, row: str) -> dict:
        try:
            self._process.stdin.write(f"{row}\n".encode())
            await self._process.stdin.drain()
        except ConnectionError:
            pass  # 전략이 틀리면 봉을 받기 전에 꺼진다. 이유는 아래에서 읽는다
        return _read_result(await self._process.stdout.readline())


@asynccontextmanager
async def open_strategy(source: str, codes: list[str], leader: str | None = None,
                        options: Iterable[str] = ()) -> AsyncIterator[StrategyRun]:
    """VM을 켜고, 다 쓰면 끈다. source는 Alchemy 코드다. 종목이 여럿이면 options에 계좌를 넣어야 한다."""
    with TemporaryDirectory() as folder:
        path = Path(folder) / "strategy.alc"
        path.write_text(source, encoding="utf-8")
        process = await asyncio.create_subprocess_exec(
            _find_vm(), str(path), "--stream", *options, *_create_graph_options(),
            stdin=PIPE, stdout=PIPE, limit=MAX_RESULT_BYTES)
        try:
            run = StrategyRun(process, codes, leader)
            await run.send_header()
            yield run
        finally:
            await _turn_off(process)


async def run_backtest(source: str, rows: Iterable[str], options: Iterable[str], has_drawings: bool = True) -> bytes:
    """여러 종목을 계좌 하나로 지난 봉에 돌리고, VM이 낸 JSON을 그대로 준다. 전략이 틀려도 같은 모양이다.

    rows는 머리글부터 시작하는 TSV다. 결과가 수십 MB일 수 있어 풀어 보지 않는다. has_drawings가 거짓이면
    전략이 그린 것(plots, markers, hlines)을 비운다.
    쓰는 법은 alchemy/spec/backtest.md에 있다.
    """
    with TemporaryDirectory() as folder:
        strategy = Path(folder) / "strategy.alc"
        strategy.write_text(source, encoding="utf-8")
        reading, writing = os.pipe()
        try:
            process = await asyncio.create_subprocess_exec(
                _find_vm(), str(strategy), "/dev/stdin", "--json", *options, *_create_graph_options(), stdin=reading, stdout=PIPE)
        except OSError:
            os.close(writing)
            raise
        finally:
            os.close(reading)
        _limit_memory(process)
        is_stopped = threading.Event()
        rows_written = asyncio.create_task(asyncio.to_thread(_write_rows, writing, rows, is_stopped))
        try:
            result = await (process.stdout.read() if has_drawings else _read_without_drawings(process.stdout))
            code = await process.wait()
            await rows_written  # 봉을 읽다가 실패했으면 여기서 오류가 난다
        finally:
            is_stopped.set()
            await _turn_off(process)
    if not result:
        raise StrategyError([{"message": TOO_BIG if code < 0 else NO_RESULT}])
    return result


def _write_rows(writing: int, rows: Iterable[str], is_stopped: threading.Event) -> None:
    """봉을 읽는 대로 VM에 넘겨서, 읽는 동안 VM도 함께 돈다. 시세를 보내는 일을 막지 않게 다른 스레드에서 돌린다."""
    try:
        with open(writing, "w", encoding="utf-8") as pipe:
            for row in rows:
                if is_stopped.is_set():
                    return
                pipe.write(f"{row}\n")
    except BrokenPipeError:
        pass  # VM이 먼저 꺼졌다. 이유는 VM의 결과에 있다


def _limit_memory(process: Process) -> None:
    if sys.platform == "linux":
        try:
            resource.prlimit(process.pid, resource.RLIMIT_AS, (MAX_VM_MEMORY_BYTES, MAX_VM_MEMORY_BYTES))
        except ProcessLookupError:
            pass  # 벌써 끝났다


async def _read_without_drawings(output: asyncio.StreamReader) -> bytes:
    """선이 결과의 대부분이라, 읽으면서 버린다. JSON의 글자 안에 있는 따옴표에는 역슬래시가 붙어 DRAWINGS_END와 같을 수 없다."""
    try:
        head = await output.readuntil(DRAWINGS_START)
    except asyncio.IncompleteReadError as error:
        return error.partial
    tail = b""
    while chunk := await output.read(MAX_RESULT_BYTES):
        tail += chunk
        if (end := tail.find(DRAWINGS_END)) >= 0:
            return head + NO_DRAWINGS + tail[end:] + await output.read()
        tail = tail[-len(DRAWINGS_END):]
    return b""


def create_rows(codes: list[str], leader: str | None, candles: list[dict]) -> Iterator[str]:
    """VM은 넣은 순서대로 사고판다."""
    prices = LeaderPrices(leader)
    prices.add(candles)
    yield prices.create_header()
    for candle in _sort_targets(candles, codes):
        yield prices.create_row(candle)


def _sort_targets(candles: Iterable[dict], codes: list[str]) -> list[dict]:
    turns = {code: turn for turn, code in enumerate(codes)}
    targets = [candle for candle in candles if candle["code"] in turns]
    return sorted(targets, key=lambda candle: (candle["bar_close_time"], turns[candle["code"]]))


async def follow_live(run: StrategyRun, live: Live) -> AsyncIterator[dict]:
    """오늘 이미 끝난 봉부터 넣고, 봉이 끝날 때마다 이어서 넣는다. live.run()이 돌고 있어야 한다."""
    mailbox: asyncio.Queue = asyncio.Queue()
    await live.watch(mailbox, {*run.codes, run.leader} - {None})
    try:
        while True:
            async for result in run.feed(_find_finished_candles(await _take_all(mailbox))):
                yield result
    finally:
        live.leave(mailbox)


async def _take_all(mailbox: asyncio.Queue) -> list[dict]:
    """같은 1분의 봉은 한꺼번에 들어온다. 모두 꺼내야 기준 종목의 봉이 뒤에 있어도 놓치지 않는다."""
    messages = [await mailbox.get()]
    while not mailbox.empty():
        messages.append(mailbox.get_nowait())
    return messages


def _find_finished_candles(messages: list[dict]) -> list[dict]:
    candles = []
    for message in messages:
        match message["type"]:
            case "history":
                candles += message["candles"]
            case "candle":
                candles.append(message["candle"])
            case "error":  # 다음 1분에 다시 읽으면 놓친 봉까지 온다
                logger.warning("전략에 넣을 봉을 받지 못했습니다: %s", message["message"])
    return candles


def _find_vm() -> str:
    return os.environ.get("ALCHEMY_VM", "alchemy-vm")


async def _turn_off(process: Process) -> None:
    if process.returncode is None:
        process.kill()
    await process.wait()


def _create_graph_options() -> list[str]:
    server = os.environ.get("GRAPH_SERVER")
    return ["--graph", f"redis://{server}"] if server else []


def _read_result(line: bytes) -> dict:
    if not line:
        raise StrategyError([{"message": NO_RESULT}])
    result = json.loads(line)
    if not result["ok"]:
        raise StrategyError(result["errors"])
    return result


def _print_trades(result: dict) -> None:
    if order := result.get("pending_order"):
        print("주문", order["ordered_at"], order["side"], order["shares"], order["reason"], flush=True)
    for fill in result["fills"]:
        print("체결", fill["bar_close_time"], fill["side"], fill["shares"], fill["price"], flush=True)
    for order in result["unfilled"]:
        print("취소", order["bar_close_time"], order["side"], order["shares"], order["reason"], flush=True)


async def _run_day(run: StrategyRun, candles: list[dict]) -> None:
    count, last = 0, None
    async for result in run.feed(candles):
        _print_trades(result)
        count, last = count + 1, result
    for cancelled in await run.finish():
        _print_trades(cancelled)
    if last is None:
        raise SystemExit(f"{run.codes[0]} 봉이 없습니다.")
    print(f"봉 {count}개, 수익률 {last['return_pct']}%, 거래 {last['trade_count']}번")


async def _run_live(run: StrategyRun) -> None:
    live = Live(load_from_server, load_finished_from_server, load_forming_from_server, load_orderbooks_from_server)
    reading = asyncio.create_task(live.run())
    try:
        async for result in follow_live(run, live):
            _print_trades(result)
    finally:
        reading.cancel()


async def _run(arguments: argparse.Namespace) -> None:
    source = arguments.strategy.read_text(encoding="utf-8")
    async with open_strategy(source, [arguments.code], arguments.leader) as run:
        if arguments.day is None:
            await _run_live(run)
        else:
            load = load_from_samples if arguments.source == "samples" else load_from_server
            codes = [code for code in (*run.codes, run.leader) if code]
            await _run_day(run, await asyncio.to_thread(load, arguments.day, codes))


def main() -> None:
    parser = argparse.ArgumentParser(description="전략 하나를 1분봉으로 돌린다.")
    parser.add_argument("strategy", type=Path, help="Alchemy 코드 파일(.alc)")
    parser.add_argument("--code", required=True, help="사고팔 종목. 예: 095610")
    parser.add_argument("--leader", help="기준 종목. 예: 000660")
    parser.add_argument("--day", type=date.fromisoformat, help="예: 2026-12-24. 빼면 지금 장의 봉으로 돌린다")
    parser.add_argument("--source", choices=("samples", "server"), default="server")
    arguments = parser.parse_args()
    if arguments.day is None and arguments.source == "samples":
        parser.error("samples는 --day와 함께 써야 합니다.")
    try:
        asyncio.run(_run(arguments))
    except StrategyError as error:
        sys.exit(f"전략을 돌리지 못했습니다: {error}")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
