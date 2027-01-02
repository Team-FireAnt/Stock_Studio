"""공시의 표에서 칸을 읽는다.

항목 이름은 회사마다 번호와 띄어쓰기가 조금씩 달라서 맞춰 놓고 찾는다.
"""

import re
from collections.abc import Sequence
from datetime import date

from knowledge_graph.errors import DisclosureError

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class DisclosureTable:
    """같은 항목이 두 번 나올 수 있어서 몇 번째인지도 고른다."""

    def __init__(
        self, disclosure_id: str, fields: Sequence[Sequence[str]]
    ) -> None:
        self._disclosure_id = disclosure_id
        self._fields = [(_simplify_name(name), value) for name, value in fields]

    def find_text(self, name: str, order: int = 0) -> str | None:
        """항목이 없거나 '-'로 비어 있으면 None."""
        wanted = _simplify_name(name)
        values = [value for item, value in self._fields if item == wanted]
        if len(values) <= order:
            return None
        text = values[order].strip()
        return None if text in _EMPTY_MARKS else text

    def choose_name(self, names: Sequence[str]) -> str:
        """서식마다 다른 이름 가운데 값이 적힌 첫 이름. 없으면 맨 앞이다."""
        written = (name for name in names if self.find_text(name) is not None)
        return next(written, names[0])

    def find_number(self, name: str, order: int = 0) -> int | None:
        text = self.find_text(name, order)
        if text is None:
            return None
        digits = text.replace(",", "").removesuffix("원").strip()
        if _NUMBER.fullmatch(digits) is None:
            raise self._create_error(name, "a number", text)
        return int(digits.partition(".")[0])

    def find_day(self, name: str) -> date | None:
        text = self.find_text(name)
        if text is None:
            return None
        days = find_days(text)
        if len(days) != 1:
            raise self._create_error(name, "one date", text)
        return days[0]

    def find_days(self, name: str) -> tuple[date, ...]:
        """칸에 적힌 날짜 전부. 관련공시 칸에는 여럿이 적힌다."""
        return find_days(self.find_text(name) or "")

    def _create_error(
        self, name: str, expected: str, text: str
    ) -> DisclosureError:
        return DisclosureError(
            f"disclosure {self._disclosure_id}: "
            f"expected {expected} in {name!r} but got {text!r}"
        )


def find_days(text: str) -> tuple[date, ...]:
    """2026-07-20, 2026.7.20, 2026년 7월 20일을 모두 읽는다."""
    parts = [map(int, match.groups()) for match in _DAY.finditer(text)]
    try:
        return tuple(date(*part) for part in parts)
    except ValueError as error:
        raise DisclosureError(
            f"date: expected a real day but got {text!r}"
        ) from error


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_EMPTY_MARKS = frozenset({"", "-", "해당사항없음", "해당사항 없음"})
_NUMBER = re.compile(r"\d+(\.\d+)?")
_DAY = re.compile(r"(\d{4})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})")
_NAME_START = re.compile(r"^[\s\-ㆍ·※*]*(\d+\s*[.)])?[\s\-ㆍ·※*]*")
_NAME_CHARACTERS = re.compile(r"[\s·ㆍ・‧･]")


def _simplify_name(name: str) -> str:
    return _NAME_CHARACTERS.sub("", _NAME_START.sub("", name))
