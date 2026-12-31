"""종목 이름을 초성으로도 찾는다."""

from __future__ import annotations

_INITIALS = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_FIRST, _LAST = 0xAC00, 0xD7A3  # 가, 힣


def initial(letter: str) -> str:
    """글자의 초성. 한글이 아니면 그 글자."""
    if _FIRST <= ord(letter) <= _LAST:
        return _INITIALS[(ord(letter) - _FIRST) // 588]
    return letter


def tidy(text: str) -> str:
    return "".join(text.split()).lower()


def find(query: str, name: str) -> int:
    """name에서 query가 시작하는 자리. 없으면 -1. query의 초성은 그 초성으로 시작하는 글자에 모두 맞는다(ㅁ → 미)."""
    for start in range(len(name) - len(query) + 1):
        if all(asked == name[start + i] or (asked in _INITIALS and asked == initial(name[start + i])) for i, asked in enumerate(query)):
            return start
    return -1
