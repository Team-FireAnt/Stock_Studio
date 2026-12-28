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
from asyncio.subprocess import PIPE, Process
from bisect import bisect_right
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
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

logger = logging.getLogger("uvicorn.error")

LEADER_COLUMNS = ("leader.ticker", "leader.close", "leader.prev_day_close")
# 결과 한 줄이 기본 한도(64KB)를 넘으면 읽다가 실패한다
MAX_RESULT_BYTES = 4 * 1024 * 1024


class StrategyError(Exception):
    """전략이나 봉이 잘못돼 VM이 꺼졌다. errors의 모양은 이슈 #72와 같다."""

    def __init__(self, errors: list[dict]):
        super().__init__("; ".join(error["message"] for error in errors))
        self.errors = errors


class StrategyRun:
    """켜져 있는 VM 하나. 전략 하나와 종목 하나를 맡는다."""

    def __init__(self, process: Process, code: str, leader: str | None):
        self.code = code
        self.leader = leader
        self.started: dict = {}  # 봉을 넣기 전의 결과. 봉 하나의 길이(interval)를 알 수 있다
        self._process = process
        self._leader_candles: dict[str, dict] = {}  # 봉이 끝난 시각 -> 봉
        self._last_close_time = ""

    async def feed(self, candles: Iterable[dict]) -> AsyncIterator[dict]:
        """끝난 봉을 시간순으로 넣고 봉마다 결과를 준다.

        기준 종목의 봉도 함께 받는다. 이미 넣은 시각의 봉이 고쳐져서 다시 와도 넣지 않는다.
        """
        candles = sorted(candles, key=lambda candle: candle["bar_close_time"])
        self._leader_candles |= {candle["bar_close_time"]: candle for candle in candles if candle["code"] == self.leader}
        leader_times = sorted(self._leader_candles)
        for candle in candles:
            if candle["code"] != self.code or candle["bar_close_time"] <= self._last_close_time:
                continue
            self._last_close_time = candle["bar_close_time"]
            yield await self._send(self._to_row(candle, leader_times))

    async def finish(self) -> dict | None:
        """더 넣을 봉이 없다고 알린다. 체결을 기다리던 주문이 있으면 취소된 결과를 준다."""
        self._process.stdin.close()
        line = await self._process.stdout.readline()
        return _read_result(line) if line else None

    async def send_header(self) -> None:
        """전략이 틀렸으면 여기서 StrategyError가 난다."""
        self.started = await self._send("\t".join([*TSV_COLUMNS, *(LEADER_COLUMNS if self.leader else ())]))

    async def _send(self, row: str) -> dict:
        try:
            self._process.stdin.write(f"{row}\n".encode())
            await self._process.stdin.drain()
        except ConnectionError:
            pass  # 전략이 틀리면 봉을 받기 전에 꺼진다. 이유는 아래에서 읽는다
        return _read_result(await self._process.stdout.readline())

    def _to_row(self, candle: dict, leader_times: list[str]) -> str:
        if self.leader is None:
            return to_tsv_row(candle)
        # 거래가 없던 분에는 봉이 없으므로, 그때까지 끝난 마지막 봉을 쓴다
        count = bisect_right(leader_times, candle["bar_close_time"])
        latest = self._leader_candles[leader_times[count - 1]] if count else {}
        values = [self.leader, latest.get("close"), latest.get("prev_close")]
        return "\t".join([to_tsv_row(candle), *("" if value is None else str(value) for value in values)])


@asynccontextmanager
async def open_strategy(source: str, code: str, leader: str | None = None) -> AsyncIterator[StrategyRun]:
    """VM을 켜고, 다 쓰면 끈다. source는 Alchemy 코드다."""
    with TemporaryDirectory() as folder:
        path = Path(folder) / "strategy.alc"
        path.write_text(source, encoding="utf-8")
        process = await asyncio.create_subprocess_exec(
            os.environ.get("ALCHEMY_VM", "alchemy-vm"), str(path), "--stream", *_create_graph_options(),
            stdin=PIPE, stdout=PIPE, limit=MAX_RESULT_BYTES)
        try:
            run = StrategyRun(process, code, leader)
            await run.send_header()
            yield run
        finally:
            if process.returncode is None:
                process.kill()
            await process.wait()


async def follow_live(run: StrategyRun, live: Live) -> AsyncIterator[dict]:
    """오늘 이미 끝난 봉부터 넣고, 봉이 끝날 때마다 이어서 넣는다. live.run()이 돌고 있어야 한다."""
    mailbox: asyncio.Queue = asyncio.Queue()
    await live.watch(mailbox, {run.code, run.leader} - {None})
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


def _create_graph_options() -> list[str]:
    server = os.environ.get("GRAPH_SERVER")
    return ["--graph", f"redis://{server}"] if server else []


def _read_result(line: bytes) -> dict:
    if not line:
        raise StrategyError([{"message": "VM이 결과를 내지 않고 꺼졌습니다."}])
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
    if cancelled := await run.finish():
        _print_trades(cancelled)
    if last is None:
        raise SystemExit(f"{run.code} 봉이 없습니다.")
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
    async with open_strategy(source, arguments.code, arguments.leader) as run:
        if arguments.day is None:
            await _run_live(run)
        else:
            load = load_from_samples if arguments.source == "samples" else load_from_server
            codes = [code for code in (run.code, run.leader) if code]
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
