"""파일을 통째로 바꾼다."""

from collections.abc import Iterable
from pathlib import Path


def replace_lines(path: Path, lines: Iterable[str]) -> None:
    """쓰다가 멈춰도 원래 파일은 그대로 남는다."""
    temporary = path.with_name(f"{path.name}.tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as file:
        for line in lines:
            file.write(f"{line}\n")
    temporary.replace(path)
