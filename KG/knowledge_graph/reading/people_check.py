"""사람 소식이 오너 일가나 대표이사의 일인지 확인한다(명세 5.1)."""

import re
from collections.abc import Collection

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def is_known_person(person: str, owners: Collection[str], text: str) -> bool:
    """`owners`는 최대주주 현황에 적힌 이름이다.

    명단에 없고 글에도 대표라고 적혀 있지 않으면 확인할 수 없다.
    """
    return person in owners or _is_written_as_chief(person, text)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_CHIEF_WORDS = r"(?:대표이사|대표|최고경영자|CEO)"


def _is_written_as_chief(person: str, text: str) -> bool:
    """"홍길동 대표", "대표이사 홍길동"처럼 이름과 붙어 있어야 한다."""
    name = re.escape(person)
    patterns = (rf"{name}\s*{_CHIEF_WORDS}", rf"{_CHIEF_WORDS}\s*{name}")
    return any(re.search(pattern, text) for pattern in patterns)
