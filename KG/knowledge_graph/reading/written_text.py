"""글에 정말 적혀 있는지 확인한다 (검증 3, 5)."""

import re
from datetime import date

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def find_written(part: str, text: str) -> str | None:
    """글에 있는 그대로 돌려준다. 줄바꿈과 빈칸의 수만 달라도 같다고 본다."""
    words = part.split()
    if not words:
        return None
    pattern = r"\s+".join(re.escape(word) for word in words)
    match = re.search(pattern, text)
    return None if match is None else match.group()


def is_name_written(name: str, text: str) -> bool:
    """이름은 띄어쓰기가 달라도 같은 이름이다."""
    compact = _SPACES.sub("", name)
    return bool(compact) and compact in _SPACES.sub("", text)


def find_sentence(name: str, text: str) -> str:
    """이름이 적힌 첫 문장. 띄어쓰기가 달라 못 찾으면 첫 문장을 준다."""
    sentences = split_sentences(text)
    for sentence in sentences:
        if is_name_written(name, sentence):
            return sentence
    return sentences[0]


def split_sentences(text: str) -> list[str]:
    """줄과 마침표로 나눈다. 숫자 속의 점에서는 나누지 않는다."""
    parts = [part.strip() for part in _SENTENCE_END.split(text)]
    return [part for part in parts if part] or [text]


def is_day_written(day: date, published_on: date, text: str) -> bool:
    """기사가 나온 날이거나, 글에 "20일"처럼 적힌 날이어야 한다."""
    if day == published_on:
        return True
    pattern = rf"(?<!\d)0?{day.day}\s*일"
    has_day = re.search(pattern, text) is not None
    return has_day and day <= published_on


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_SPACES = re.compile(r"\s+")
_SENTENCE_END = re.compile(r"\n+|(?<=[.!?])\s+")
