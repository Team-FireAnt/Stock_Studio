"""Alchemy 컴파일러와 VM을 부른다(interfaces 5장, Alchemy 명세 10.2)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
from collections import OrderedDict
from pathlib import Path
from typing import Any

from app.errors import Refused
from shared import settings

log = logging.getLogger(__name__)

_CHECK_SECONDS = 5
_REMEMBERED_CHECKS = 500

# 새 언어 기능이 생겨 칸이 늘어도, 없는 칸 때문에 서비스가 멈추지 않게 기본값을 둔다.
_EMPTY_CHECK: dict[str, Any] = {
    "ok": False,
    "interval": None,
    "kind": None,
    "required_fields": [],
    "requirements": {"leader": False, "relations": False, "ticks": False, "fills": False},
    "leader": None,
    "warmup_bars": 0,
    "warmup_capped": False,
    "warmup_from_day_start": False,
    "cards": [],
    "unsupported_modes": [],
    "errors": [],
}


_NO_FIELD = "코드가 쓰는 값 가운데 우리 시세에 없는 것이 있으니 그 조건을 빼 주세요."
_UNSUPPORTED = {
    ("backtest", "interval_unavailable"): "백테스트는 1·5·15·30·60분봉으로만 돌릴 수 있으니 on candle의 봉 길이를 바꿔 주세요.",
    ("live", "interval_unavailable"): "켜 두는 매매 전략은 1분봉으로만 돌릴 수 있으니 on candle(1m)으로 바꿔 주세요.",
    ("backtest", "field_unavailable"): _NO_FIELD,
    ("live", "field_unavailable"): _NO_FIELD,
}


def why_unsupported(checked: dict[str, Any], mode: str) -> str | None:
    """이 방법(backtest, live)으로 돌릴 수 없는 까닭. 돌릴 수 있으면 None."""
    for item in checked["unsupported_modes"]:
        if item.get("mode") == mode:
            return _UNSUPPORTED.get((mode, item.get("reason")), "이 코드는 이 방법으로 돌릴 수 없으니 다른 전략을 골라 주세요.")
    return None


class AlchemyUnavailable(Refused):
    def __init__(self) -> None:
        super().__init__(503, "no_compiler", "지금 전략 코드를 검사할 수 없으니 잠시 뒤에 다시 해 주세요.")


class AlchemyClient:
    def __init__(self, compiler: Path | None = None, vm: Path | None = None) -> None:
        self.compiler = compiler or _binary("ALCHEMY_COMPILER", "alchemy-compiler")
        self.vm = vm or _binary("ALCHEMY_VM", "alchemy-vm")
        self._checks: OrderedDict[bytes, dict[str, Any]] = OrderedDict()

    async def check(self, source: str) -> dict[str, Any]:
        """검사 결과(Alchemy 명세 4.10). 같은 코드는 다시 묻지 않는다."""
        key = hashlib.sha256(source.encode()).digest()
        if key in self._checks:
            self._checks.move_to_end(key)
            return self._checks[key]
        result = _EMPTY_CHECK | await self._ask_compiler(source)
        self._checks[key] = result
        if len(self._checks) > _REMEMBERED_CHECKS:
            self._checks.popitem(last=False)
        return result

    async def _ask_compiler(self, source: str) -> dict[str, Any]:
        try:
            process = await asyncio.create_subprocess_exec(
                self.compiler, "check", "--json", "-",
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
        except OSError as error:
            raise AlchemyUnavailable() from error
        try:
            async with asyncio.timeout(_CHECK_SECONDS):
                output, problem = await process.communicate(source.encode())
        except TimeoutError as error:
            process.kill()
            await process.wait()
            raise AlchemyUnavailable() from error
        try:
            return json.loads(output)
        except ValueError as error:
            log.error("compiler gave no JSON: exit %s, %s", process.returncode, problem[-500:].decode(errors="replace"))
            raise AlchemyUnavailable() from error


def _binary(variable: str, name: str) -> Path:
    given = settings.optional(variable)
    return Path(given) if given else settings.ROOT / "Alchemy" / "target" / "release" / name


def is_ready(client: AlchemyClient) -> bool:
    return os.access(client.compiler, os.X_OK) and os.access(client.vm, os.X_OK)
