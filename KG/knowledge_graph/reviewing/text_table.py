"""터미널에 칸을 맞춰 보여 주는 표. 한글은 두 칸을 차지한다."""

import unicodedata
from collections.abc import Sequence

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def format_table(rows: Sequence[Sequence[str]]) -> list[str]:
    """첫 줄은 칸의 이름이다. 첫 칸은 왼쪽, 나머지는 오른쪽에 맞춘다."""
    widths = [
        max(_count_width(cell) for cell in column)
        for column in zip(*rows, strict=True)
    ]
    return [_format_row(row, widths) for row in rows]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _count_width(text: str) -> int:
    wide = sum(unicodedata.east_asian_width(letter) in "WF" for letter in text)
    return len(text) + wide


def _format_row(row: Sequence[str], widths: Sequence[int]) -> str:
    first, *rest = zip(row, widths, strict=True)
    cells = [first[0] + _fill(*first)]
    cells += [_fill(cell, width) + cell for cell, width in rest]
    return "  ".join(cells).rstrip()


def _fill(cell: str, width: int) -> str:
    return " " * (width - _count_width(cell))
