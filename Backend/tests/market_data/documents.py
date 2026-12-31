"""문서에 적힌 JSON 보기를 읽어, 서버의 답이 그 모양인지 본다. 모양을 시험에 베껴 적으면 문서가 바뀌어도 모른다."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from shared import settings

SCREEN = settings.ROOT / "Frontend" / "requirements.md"
CONTRACT = settings.ROOT / "docs" / "interfaces.md"


def example(path: Path, title: str) -> Any:
    """title이 적힌 줄 다음에 나오는 첫 jsonc."""
    text = path.read_text(encoding="utf-8")
    at = re.search(rf"^(#+ {re.escape(title)}\s*$|\*\*{re.escape(title)}\*\*)", text, re.MULTILINE)
    assert at, f"{path.name} has no {title}"
    found = re.search(r"```jsonc\n(.*?)```", text[at.end() :], re.DOTALL)
    assert found, f"{path.name}: no example after {title}"
    return json.loads(_plain(found[1]))


def _plain(text: str) -> str:
    """글자 안에 든 //(주소)는 두고 주석만 지운다."""
    text = re.sub(r'"(?:[^"\\]|\\.)*"|//[^\n]*|/\*.*?\*/', lambda part: part[0] if part[0].startswith('"') else "", text, flags=re.DOTALL)
    return re.sub(r",(\s*[}\]])", r"\1", text)


def assert_like(real: Any, wanted: Any, nullable: frozenset[str] = frozenset(), where: str = "answer") -> None:
    """칸의 이름이 똑같고 값의 종류가 같은지. 보기가 null인 칸은 모를 수 있는 칸이라 무엇이든 된다."""
    if wanted is None or (real is None and where.rsplit(".", 1)[-1] in nullable):
        return
    if isinstance(wanted, dict):
        assert isinstance(real, dict), where
        assert set(real) == set(wanted), f"{where}: {set(real) ^ set(wanted)}"
        for name, value in wanted.items():
            assert_like(real[name], value, nullable, f"{where}.{name}")
    elif where.endswith(".columns"):
        assert real == wanted, where
    elif isinstance(wanted, list):
        assert isinstance(real, list), where
        for i, each in enumerate(real if wanted else ()):
            assert_like(each, wanted[min(i, len(wanted) - 1)], nullable, where)
    elif isinstance(wanted, bool) or isinstance(wanted, str):
        assert type(real) is type(wanted), f"{where}: {real!r}"
    else:
        assert isinstance(real, int | float) and not isinstance(real, bool), f"{where}: {real!r}"
