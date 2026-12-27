"""종목 이름 찾기: 검색창에 친 글자, 그리고 기사 제목 속의 종목명."""
from __future__ import annotations

from dataclasses import dataclass

from .universe import ALIASES, Stock, Universe

_INITIALS = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_VOWELS = ("ㅏ", "ㅐ", "ㅑ", "ㅒ", "ㅓ", "ㅔ", "ㅕ", "ㅖ", "ㅗ", "ㅗㅏ", "ㅗㅐ", "ㅗㅣ", "ㅛ", "ㅜ", "ㅜㅓ", "ㅜㅔ", "ㅜㅣ", "ㅠ", "ㅡ",
           "ㅡㅣ", "ㅣ")
_FINALS = ("", "ㄱ", "ㄲ", "ㄱㅅ", "ㄴ", "ㄴㅈ", "ㄴㅎ", "ㄷ", "ㄹ", "ㄹㄱ", "ㄹㅁ", "ㄹㅂ", "ㄹㅅ", "ㄹㅌ", "ㄹㅍ", "ㄹㅎ", "ㅁ", "ㅂ", "ㅂㅅ",
           "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ")
# 영문 이름을 초성으로 칠 때 쓰는 자음. SK하이닉스 → ㅅㅋㅎㅇㄴㅅ
_LETTER_SOUNDS = str.maketrans("abcdefghijklmnopqrstuvwxyz", "ㅇㅂㅅㄷㅇㅍㅈㅎㅇㅈㅋㄹㅁㄴㅇㅍㅋㄹㅅㅌㅇㅂㅇㅅㅇㅈ")


def _syllable(ch: str) -> tuple[str, str, str] | None:
    """한글 한 글자를 초성, 중성, 종성으로. 한글이 아니면 None."""
    code = ord(ch) - ord("가")
    if not 0 <= code < 11_172:
        return None
    return _INITIALS[code // 588], _VOWELS[code % 588 // 28], _FINALS[code % 28]


def _letters(text: str) -> str:
    """자판으로 친 순서대로 푼 낱자. "닉스"를 치다 "닋"이 된 순간에도 앞부분이 맞게 겹받침과 겹모음까지 나눈다."""
    return "".join("".join(_syllable(ch) or ch) for ch in text)


def _initials(text: str) -> str:
    return "".join(s[0] if (s := _syllable(ch)) else ch for ch in text)


def _plain(text: str) -> str:
    return "".join(text.split()).casefold()


@dataclass(frozen=True, slots=True)
class _Entry:
    """종목 하나를 찾을 때 견줄 글자들. 별칭도 이름으로 친다."""

    stock: Stock
    names: tuple[str, ...]
    initials: tuple[str, ...]
    letters: tuple[str, ...]

    def score(self, q: str, typing: str) -> int | None:
        """얼마나 잘 맞는지. 작을수록 좋고, 안 맞으면 None. typing 은 q 를 낱자로 푼 것이다."""
        code = self.stock.symbol.casefold()
        if q == code or q in self.names:
            return 0
        if code.startswith(q) or any(k.startswith(q) for k in self.names + self.initials):
            return 1
        if any(q in k for k in self.names + self.initials):
            return 2
        return 3 if any(typing in k for k in self.letters) else None  # 아직 치는 중인 글자


def _entry(stock: Stock, aliases: list[str]) -> _Entry:
    names = tuple(_plain(n) for n in (stock.name, *aliases))
    initials = tuple(_initials(n) for n in names)
    sounds = tuple(i.translate(_LETTER_SOUNDS) for i in initials)
    return _Entry(stock, names, initials + sounds, tuple(_letters(n) for n in names))


QUERY_MAX = 50  # 가장 긴 종목명보다 훨씬 길다. 붙여 넣은 긴 글로 서버가 오래 계산하지 않게 자른다


class StockNames:
    def __init__(self, universe: Universe):
        aliases: dict[str, list[str]] = {}
        for alias, name in ALIASES.items():
            aliases.setdefault(name, []).append(alias)
        self._entries = [_entry(s, aliases.get(s.name, [])) for s in universe.by_symbol.values()]
        self._first: dict[str, list[tuple[str, str]]] = {}  # 첫 글자 → (종목명, 종목코드), 긴 이름부터
        self.in_titles: dict[str, str] = {}  # 제목에서 찾을 수 있는 종목의 이름
        for stock in sorted(universe.by_symbol.values(), key=lambda s: -len(s.name)):
            if len(stock.name) >= (2 if stock.name.isascii() else 3):
                self._first.setdefault(stock.name[0], []).append((stock.name, stock.symbol))
                self.in_titles[stock.symbol] = stock.name

    def find(self, text: str, limit: int = 20) -> list[Stock]:
        """종목명, 별칭, 초성, 종목코드로 찾는다. 잘 맞는 것부터, 같으면 시가총액이 큰 것부터."""
        q = _plain(text[:QUERY_MAX])
        if not q:
            return []
        typing = _letters(q)
        hits = [(score, e.stock) for e in self._entries if (score := e.score(q, typing)) is not None]
        hits.sort(key=lambda hit: (hit[0], -hit[1].market_cap, hit[1].symbol))
        return [stock for _, stock in hits[:limit]]

    def in_title(self, title: str) -> set[str]:
        """기사 제목에 이름이 나온 종목코드.

        수집기가 기사와 종목을 잇는 규칙과 같다. 같은 자리에서는 가장 긴 이름만 골라 LG전자 기사를 LG
        기사로 보지 않고, 흔한 낱말과 겹치는 두 글자 한글 이름은 빼고, 영문 이름은 앞뒤가 영문·숫자가 아닐 때만 센다.
        """
        found: set[str] = set()
        i = 0
        while i < len(title):
            for name, symbol in self._first.get(title[i], ()):
                if title.startswith(name, i) and (not name.isascii() or _alone(title, i, i + len(name))):
                    found.add(symbol)
                    i += len(name) - 1
                    break
            i += 1
        return found


def _alone(text: str, start: int, end: int) -> bool:
    around = text[start - 1 : start] + text[end : end + 1]
    return not any(ch.isascii() and ch.isalnum() for ch in around)
