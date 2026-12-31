"""장중 실행 중인 VM 하나와 말을 주고받는다(interfaces 5장의 `--stream --external-fills`). 한 줄을 넣으면 답이 한 줄 온다."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any, Self

from app import config

log = logging.getLogger(__name__)

_LINE_MAX = 16 * 1024 * 1024
_LINES_AT_ONCE = 500
_ANSWERS_BEFORE_REST = 200  # 지난 줄을 다시 넣는 동안에도 다른 전략의 일이 밀리지 않게 쉬어 간다

Answer = dict[str, Any]


class VmStopped(Exception):
    """VM이 꺼졌거나 답하지 않는다. 다시 켜면 될 수도 있다."""


class VmRefused(Exception):
    """VM이 이 전략을 더 돌릴 수 없다고 했다. 다시 켜도 같다."""


class VmStream:
    def __init__(self, process: asyncio.subprocess.Process, problems: Path) -> None:
        self._process = process
        self._problems = problems

    @classmethod
    async def open(cls, vm: Path, folder: Path, source: str, header: str, *, trade_from: int) -> Self:
        """`folder`에 코드를 적고 VM을 켠다. 돈과 수수료는 계좌가 셈하므로 넘기지 않는다."""
        strategy, problems = folder / "strategy.alc", folder / "problems.txt"
        strategy.write_text(source, encoding="utf-8")
        try:
            with problems.open("wb") as errors:
                process = await asyncio.create_subprocess_exec(
                    vm, strategy, "--stream", "--external-fills", "--no-drawings", "--no-signals",
                    "--trade-from", str(trade_from), "--memory-limit", str(config.VM_MEMORY_MB),
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=errors, limit=_LINE_MAX,
                )
        except OSError as error:
            raise VmStopped(f"cannot start: {error}") from error
        stream = cls(process, problems)
        try:
            await stream.ask(header)
        except BaseException:
            await stream.close()
            raise
        return stream

    async def ask(self, line: str) -> Answer:
        with contextlib.suppress(ConnectionError):  # 꺼진 VM이면 아래에서 답을 읽을 때 까닭까지 드러난다
            await self._write([line])
        return await self._read()

    async def ask_all(self, lines: Sequence[str]) -> AsyncIterator[Answer]:
        """여러 줄을 넣고 답을 차례로 준다. 답을 기다리지 않고 다음 줄을 미리 넣어서 빠르다."""
        writing = asyncio.create_task(self._write(lines))
        try:
            for number in range(len(lines)):
                yield await self._read()
                if number % _ANSWERS_BEFORE_REST == _ANSWERS_BEFORE_REST - 1:
                    await asyncio.sleep(0)
        finally:
            writing.cancel()
            await asyncio.gather(writing, return_exceptions=True)

    async def close(self) -> None:
        with contextlib.suppress(ProcessLookupError):
            self._process.kill()
        await self._process.wait()

    async def _write(self, lines: Sequence[str]) -> None:
        pipe = self._process.stdin
        assert pipe is not None
        for start in range(0, len(lines), _LINES_AT_ONCE):
            pipe.write("".join(f"{line}\n" for line in lines[start : start + _LINES_AT_ONCE]).encode())
            await pipe.drain()

    async def _read(self) -> Answer:
        pipe = self._process.stdout
        assert pipe is not None
        try:
            async with asyncio.timeout(config.VM_ANSWER_SECONDS):
                line = await pipe.readline()
        except TimeoutError as error:
            raise VmStopped("no answer in time") from error
        if not line:
            raise VmStopped(self._problems.read_text(encoding="utf-8", errors="replace")[-500:])
        try:
            answer = json.loads(line)
        except ValueError as error:
            raise VmStopped("answer is not JSON") from error
        if not answer["ok"]:
            raise VmRefused(answer["errors"][0]["message"] if answer["errors"] else "")
        if reason := answer.get("rejected"):
            log.error("vm rejected a line: %s", reason)
        return answer
