"""백테스트를 돌리는 프로그램. `python -m app.backtest_worker`

줄에서 한 건씩 꺼내 VM을 돌리고 결과를 남긴다. CPU 하나를 쓴다. 기다리는 사람이 많으면 이 프로그램을 더 켠다(틱큐 명세 8번).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import mmap
import os
import re
import secrets
import shutil
import signal
import tempfile
import threading
import time
from collections import deque
from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from app import config, db
from app.backtest import input as bar_input
from app.backtest import jobs, report
from app.backtest.input import CannotRun
from app.backtest.queue import EQUITY_SECONDS
from app.clients.graph import GraphUnavailable
from app.clients.market import Bar, MarketUnavailable
from app.services import Services, from_settings
from shared import clock, settings

log = logging.getLogger(__name__)

_WAIT_SECONDS = 0.5
_ALIVE_SECONDS = 5
_KEEP_SECONDS = 3  # 진행이 없어도 이만큼마다 살아 있다고 알린다
_WRITTEN, _RAN = 0.1, 0.95  # 진행 상황에서 봉을 다 적은 때와 VM이 끝난 때
_UNFILLED = b'"unfilled":['
_BROKEN = "백테스트를 하다 문제가 생겨 멈췄으니 잠시 뒤에 다시 돌려 주세요."


class JobGone(Exception):
    """사용자가 지웠거나 다른 실행 프로그램이 가져갔다."""


class Worker:
    def __init__(self, services: Services, *, folder: Path = settings.VAR / "work") -> None:
        self._services = services
        self._db = services.db
        self._folder = folder
        self.id = f"{os.getpid()}-{secrets.token_hex(4)}"
        self._progress = 0.0

    async def run(self, stop: asyncio.Event) -> None:
        """stop이 켜질 때까지 일한다. 하던 일은 줄로 되돌린다."""
        self._clear_old_folders()
        async with asyncio.TaskGroup() as group:
            work = group.create_task(self._work())
            alive = group.create_task(self._say_alive())
            await stop.wait()
            work.cancel()
            alive.cancel()
        await jobs.say_goodbye(self._db, self.id)

    async def _work(self) -> None:
        while True:
            try:
                did_work = await self.run_one()
            except db.UNAVAILABLE as error:
                log.warning("database is unavailable: %s", type(error).__name__)
                did_work = False
            if not did_work:
                await asyncio.sleep(_WAIT_SECONDS)

    async def _say_alive(self) -> None:
        while True:
            with contextlib.suppress(*db.UNAVAILABLE):
                await jobs.say_alive(self._db, self.id)
            await asyncio.sleep(_ALIVE_SECONDS)

    async def run_one(self) -> bool:
        """일을 하나 꺼내 끝낸다. 꺼낼 일이 없으면 False."""
        job = await jobs.claim(self._db, self.id)
        if job is None:
            return False
        self._progress = 0.0
        try:
            await self._handle(job)
        except asyncio.CancelledError:
            await jobs.give_back(self._db, job)
            raise
        return True

    async def _handle(self, job: db.Row) -> None:
        begun = time.monotonic()
        work = asyncio.create_task(self._make_result(job, begun))
        keep = asyncio.create_task(self._keep(job))
        try:
            await asyncio.wait([work, keep], return_when=asyncio.FIRST_COMPLETED)
            if not work.done():
                keep.result()  # 알리다가 오류가 났으면 여기서 드러난다
                log.info("backtest %s is gone", job["id"])
                return
            await self._save(job, work.result())
        except CannotRun as reason:
            await jobs.fail(self._db, job, str(reason))
        except db.UNAVAILABLE:
            raise  # 적을 곳이 없다. 소식이 끊긴 일로 보고 다시 돌리게 된다
        except Exception:
            log.exception("backtest %s failed", job["id"])
            await jobs.fail(self._db, job, _BROKEN)
        finally:
            for task in (work, keep):
                task.cancel()
            await asyncio.gather(work, keep, return_exceptions=True)
        # 기다린 시간이 자주 30초를 넘으면 실행 프로그램을 늘릴 때다(틱큐 명세 9번).
        log.info("backtest %s waited %.1fs, took %.1fs", job["id"], job["started"] - job["created"], time.monotonic() - begun)

    async def _keep(self, job: db.Row) -> None:
        """진행 상황을 적는다. 일이 사라졌으면 끝난다."""
        told, told_at = 0.0, time.monotonic()
        while True:
            await asyncio.sleep(_WAIT_SECONDS)
            if self._progress - told < 0.01 and time.monotonic() - told_at < _KEEP_SECONDS:
                continue
            told, told_at = self._progress, time.monotonic()
            with contextlib.suppress(*db.UNAVAILABLE):
                if not await jobs.keep(self._db, job, told):
                    return

    async def _save(self, job: db.Row, result: dict[str, Any]) -> None:
        name = await asyncio.to_thread(self._services.results.write, job["id"], job["attempts"], result)
        if not await jobs.finish(self._db, job, result["summary"], name):
            self._services.results.delete(name)

    # --- 돌리기 ---

    async def _make_result(self, job: db.Row, begun: float) -> dict[str, Any]:
        request, checked = job["request"], job["checked"]
        plan = bar_input.make_plan(request, checked)
        names = await self._services.market.names(plan.codes)
        days, skipped = bar_input.find_days(plan)
        relations = await self._read_relations(plan, days) if checked["requirements"]["relations"] else []
        self._folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="backtest-", dir=self._folder) as made:
            folder = Path(made)
            called = names | await self._services.market.names([plan.leader]) if plan.leader else names
            written = await self._write_bars(folder / "bars.tsv", plan, days, relations, {code: name for code, (name, _) in called.items()})
            answer = await self._run_vm(folder, request, clock.day_start(days[0]))
        indexes = await self._read_indexes(plan, days, {market for _, market in names.values()}, request["equity_interval"])
        context = report.Context(
            cash=request["cash"],
            codes=plan.codes,
            names=names,
            leader=plan.leader,
            days=len(days),
            begin=clock.day_start(days[0]),
            last_close=written.last_close,
            equity_seconds=EQUITY_SECONDS[request["equity_interval"]],
            indexes=indexes,
        )
        result = await asyncio.to_thread(report.convert, answer, context)
        return result | {
            "skipped_days": [day.isoformat() for day in skipped],
            "notes": _notes(answer, written, skipped, [names[code][0] for code in plan.codes if code not in written.last_close], "KOSPI" in indexes),
            "elapsed_ms": round((time.monotonic() - begun) * 1000),
        }

    async def _write_bars(
        self, path: Path, plan: bar_input.Plan, days: Sequence[date], relations: list[dict[str, Any]], names: dict[str, str]
    ) -> bar_input.Written:
        """따로 도는 스레드에서 적는다. 일이 사라지면 며칠치를 적는 사이에 멈춘다."""
        is_stopped = threading.Event()

        def tell(done: float) -> None:
            if is_stopped.is_set():
                raise JobGone
            self._progress = done * _WRITTEN

        work = asyncio.create_task(asyncio.to_thread(bar_input.write_bars, path, plan, days, relations=relations, names=names, report=tell))
        try:
            await asyncio.wait([work])  # shield로 기다리면, 멈추라고 해서 던진 JobGone도 파이썬이 오류로 로그에 적는다
        except asyncio.CancelledError:
            is_stopped.set()
            await asyncio.gather(work, return_exceptions=True)
            raise
        return work.result()

    async def _run_vm(self, folder: Path, request: dict[str, Any], trade_from: int) -> dict[str, Any]:
        source, answer = folder / "strategy.alc", folder / "report.json"
        source.write_text(request["source"], encoding="utf-8")
        with answer.open("wb") as output:
            process = await asyncio.create_subprocess_exec(
                self._services.alchemy.vm, source, folder / "bars.tsv", "--json", "--hits", "--progress", "--no-drawings", "--no-signals",
                "--cash", str(request["cash"]), "--fee", _plain(request["fee_pct"]), "--tax", _plain(request["tax_pct"]),
                "--trade-from", str(trade_from), "--memory-limit", str(config.VM_MEMORY_MB),
                stdout=output, stderr=asyncio.subprocess.PIPE,
            )  # fmt: skip
        try:
            async with asyncio.timeout(config.BACKTEST_TIMEOUT_SECONDS):
                last_words = await self._follow(process)
        except TimeoutError as error:
            minutes = config.BACKTEST_TIMEOUT_SECONDS // 60
            raise CannotRun(f"{minutes}분 안에 끝나지 않아 멈췄으니 종목이나 기간을 줄여 다시 돌려 주세요.") from error
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        return await asyncio.to_thread(_read_answer, answer, process.returncode, last_words)

    async def _follow(self, process: asyncio.subprocess.Process) -> str:
        """VM이 어디까지 했는지 읽는다. 나머지 말은 기록에 남길 만큼만 모은다."""
        assert process.stderr is not None
        last_words: deque[str] = deque(maxlen=10)
        async for line in process.stderr:
            text = line.decode(errors="replace").strip()
            if text.startswith("progress "):
                self._progress = _WRITTEN + (_RAN - _WRITTEN) * float(text.removeprefix("progress "))
            elif text:
                last_words.append(text)
        await process.wait()
        return "\n".join(last_words)

    async def _read_relations(self, plan: bar_input.Plan, days: Sequence[date]) -> list[dict[str, Any]]:
        """첫날 앞의 지표용 봉부터 그때의 관계를 넣어야 한다."""
        assert plan.leader is not None
        first = await asyncio.to_thread(bar_input.first_time, plan, days[0])
        try:
            return await self._services.graph.history(plan.leader, first, clock.day_start(days[-1] + timedelta(days=1)))
        except GraphUnavailable as error:
            raise CannotRun("이 전략에 필요한 회사 관계를 받지 못해 돌리지 못했으니 잠시 뒤에 다시 돌려 주세요.") from error

    async def _read_indexes(self, plan: bar_input.Plan, days: Sequence[date], markets: set[str | None], interval: str) -> dict[str, list[Bar]]:
        """코스피는 곡선에 함께 그리고, 종목이 속한 시장의 지수는 거래마다 적는다. 받지 못하면 빼고 결과를 낸다."""
        ran = set(days)
        first, last = clock.day_start(days[0]), clock.day_start(days[-1] + timedelta(days=1))
        indexes = {}
        for market in sorted({"KOSPI", *(market for market in markets if market)}):
            try:
                bars = await self._services.market.bars(market, interval, first, last)
            except MarketUnavailable:
                log.warning("no index bars for %s", market)
                continue
            if bars := [bar for bar in bars if clock.to_kst(bar.t - 1).date() in ran]:
                indexes[market] = bars
        return indexes

    def _clear_old_folders(self) -> None:
        """갑자기 꺼진 실행 프로그램이 남긴 봉 파일을 지운다. 도는 일은 이보다 오래 걸리지 않는다."""
        for folder in self._folder.glob("backtest-*"):
            with contextlib.suppress(FileNotFoundError):
                if time.time() - folder.stat().st_mtime > config.BACKTEST_TIMEOUT_SECONDS * 2:
                    shutil.rmtree(folder, ignore_errors=True)


def _plain(number: float) -> str:
    """0.00001을 1e-05로 적지 않는다."""
    return f"{Decimal(str(number)):f}"


def _read_answer(path: Path, code: int | None, last_words: str) -> dict[str, Any]:
    text, dropped = _drop_blocked(path) if path.stat().st_size else (b"", 0)
    if len(text) > config.BACKTEST_OUTPUT_MB * 2**20:
        raise CannotRun("사고판 횟수가 너무 많아 결과를 담지 못했으니 종목이나 기간을 줄여 다시 돌려 주세요.")
    try:
        answer = json.loads(text)
    except ValueError as error:
        raise RuntimeError(f"vm exited with {code} without a report: {last_words}") from error
    if not answer["ok"]:
        errors = answer.get("errors") or [{}]
        log.warning("vm refused: %s", errors[0])
        raise CannotRun(f"코드를 돌리다 멈췄어요. {errors[0].get('message') or ''}".strip())
    return answer | {"blocked_dropped": dropped}


def _drop_blocked(path: Path) -> tuple[bytes, int]:
    """돈이 모자라 못 산 주문은 앞의 것만 남기고, 버린 수를 함께 준다.

    돈이 떨어진 전략은 봉마다 이런 주문을 내서 결과의 대부분을 차지한다. 다 읽으면 메모리가 모자라므로 JSON으로 풀기 전에 글자로 자른다.
    글자 안의 따옴표는 늘 `\\"`로 적히므로 아래의 표시는 글자 안에 나타나지 않는다. 표시가 없으면 그대로 준다.
    """
    with path.open("rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as text:
        begin = text.find(_UNFILLED)
        end = text.find(b'],"equity":[', begin) if begin >= 0 else -1
        if end < 0:
            return text[:], 0
        begin += len(_UNFILLED)
        kept, seen, start = [], 0, begin
        for stop in [*(found.start() + 1 for found in re.finditer(rb'\},\{"code":', text[begin:end])), end - begin]:
            item = text[start : begin + stop]
            start = begin + stop + 1
            if b'"side":"buy"' in item and b'"reason":"no_cash"' in item:
                seen += 1
                if seen > config.BACKTEST_KEEP_BLOCKED:
                    continue
            kept.append(item)
        return text[:begin] + b",".join(kept) + text[end:], max(0, seen - config.BACKTEST_KEEP_BLOCKED)


def _notes(answer: dict[str, Any], written: bar_input.Written, skipped: Sequence[date], silent: Sequence[str], has_kospi: bool) -> list[str]:
    """결과를 읽기 전에 알아야 할 것. `silent`는 봉이 하나도 없던 종목의 이름이다."""
    notes = []
    if silent:
        notes.append(f"이 기간에 봉이 하나도 없는 종목은 빠졌어요. {', '.join(silent)}")
    if report.uses_limit_orders(answer):
        notes.append("지난 호가가 없어 지정가 주문은 봉의 가격으로 체결을 가렸어요. 켜 둔 전략은 그때의 호가로 가리므로 체결이 다를 수 있어요.")
    if answer["blocked_dropped"]:
        notes.append(f"돈이 모자라 사지 못한 주문이 많아 처음 {config.BACKTEST_KEEP_BLOCKED:,}번만 목록에 담고 나머지 {answer['blocked_dropped']:,}번은 세기만 했어요.")
    if skipped:
        notes.append(f"거래일 {len(skipped)}일은 1분봉이 아직 저장되지 않아 빼고 돌렸어요.")
    if written.is_warmup_short:
        notes.append("지표를 준비할 앞쪽 봉이 모자라서 기간의 앞부분에는 조건이 맞지 않았을 수 있어요.")
    if not has_kospi:
        notes.append("코스피를 받지 못해 함께 그리지 못했어요.")
    return notes


async def main() -> None:
    os.nice(5)  # 같은 컴퓨터에서 도는 서버와 켜 둔 전략이 먼저다
    services = await from_settings(pool_size=2)
    stop = asyncio.Event()
    for name in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(name, stop.set)
    worker = Worker(services)
    log.info("backtest worker %s is ready", worker.id)
    try:
        await worker.run(stop)
    finally:
        await services.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(main())
