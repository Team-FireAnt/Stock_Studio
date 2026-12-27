"""문장 속의 종목명과 테마 이름을 찾는다.

띄어쓰기와 대소문자는 보지 않는다. "SK 하이닉스"도 "sk하이닉스"도 SK하이닉스다.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Literal as OneOf

from ..contracts import Relations
from ..market.universe import ALIASES, Universe

# 회사 이름이기도 하지만 문장에서는 거의 언제나 다른 뜻으로 쓰는 말
_EVERYDAY = {"대상", "전방", "진도", "남성", "국보", "노을", "원", "나노", "태양", "진영"}
# 회사 이름의 알파벳을 한글로 적는 법: "엘지전자"
_SPELLED = {"SK": "에스케이", "LG": "엘지", "LS": "엘에스", "GS": "지에스", "CJ": "씨제이", "KT": "케이티", "KB": "케이비",
            "HD": "에이치디", "DB": "디비", "NH": "엔에이치", "POSCO": "포스코"}
_JOSA = "이랑|랑|하고|와|과|이나|나|이|가|은|는|을|를|의|도|만|에서|에|으로|로|까지|보다"
_AFTER_SHORT = re.compile(rf"(?:{_JOSA}|이에요|예요|이요|요)?(?=[\s,.?!·]|\d|$)")  # 두 글자 이름은 낱말이 거기서 끝날 때만 이름으로 본다
_THEME_WORD = re.compile(r"\s?(?:테마주?|관련\s?주|관련\s?종목|섹터|업종|종목|주(?=[\s에를가는은의들]|$))(?:들)?")
_GROUP_TAIL = re.compile("(?:테마주?|섹터|업종|관련주|주)(?:들|식)?$")
_CODE = re.compile(r"\d{6}(?!\d)")
_CLOSE = 0.66  # 이만큼 닮은 이름이면 잘못 적은 것으로 본다


@dataclass(frozen=True, slots=True)
class Found:
    kind: OneOf["stock", "theme"]
    key: str  # 종목코드나 테마 이름
    end: int  # 문장에서 이름이 끝나는 자리


class Names:
    def __init__(self, universe: Universe, relations: Relations, aliases: Iterable[tuple[str, str]] = ()):
        """aliases 는 (테마를 부르는 다른 이름, 테마 이름)."""
        self._universe = universe
        self._called = [(_plain(s.name), s) for s in universe.by_symbol.values()]
        self._called += [(_plain(alias), s) for alias, name in ALIASES.items() if (s := universe.by_name.get(name))]
        self._stocks: dict[str, list[tuple[str, str]]] = {}  # 첫 글자 → (이름, 종목코드). 긴 이름부터 본다
        # 줄임말이 먼저다. "모비스"라는 작은 회사도 있지만, 말로는 거의 언제나 현대모비스다
        called = [(alias, s.symbol) for alias, name in ALIASES.items() if (s := universe.by_name.get(name))]
        called += [(s.name, s.symbol) for s in universe.by_symbol.values()]
        called += [(said + name.removeprefix(letters), symbol) for name, symbol in called
                   for letters, said in _SPELLED.items() if name.startswith(letters)]
        for name, symbol in sorted(called, key=lambda n: -len(n[0])):
            if name not in _EVERYDAY:
                key = _plain(name)
                self._stocks.setdefault(key[0], []).append((key, symbol))
        themes = [(n, n) for n in relations.theme_names()] + list(aliases)
        self._themes = [(_plain(called), name) for called, name in sorted(themes, key=lambda t: -len(t[0]))]

    @property
    def themes(self) -> list[str]:
        return list(dict.fromkeys(name for _, name in self._themes))

    def name(self, symbol: str) -> str:
        return self._universe.name(symbol)

    def sure(self, name: str) -> str:
        """물음의 보기를 눌렀을 때 보낼 이름. 문장에서 다른 뜻으로 읽는 이름은 종목코드로 적는다: "대상" → "001680"."""
        return self._universe.by_name[name].symbol if name in _EVERYDAY else name

    def similar(self, text: str) -> list[str]:
        """이 말과 비슷한 종목명 세 개까지. 이 말로 시작하는 이름이 먼저고, 비슷한 만큼 같으면 큰 회사가 먼저다."""
        key, found = _plain(text), {}
        if len(key) < 2:
            return []
        close = SequenceMatcher(b=key)
        for called, stock in self._called:
            likeness = 1.0 if called.startswith(key) else 0.0
            if not likeness and len(key) > 2:  # 두 글자는 우연히 비슷한 이름이 너무 많다
                close.set_seq1(called)
                likeness = close.ratio() if close.real_quick_ratio() >= _CLOSE and close.quick_ratio() >= _CLOSE else 0.0
            if likeness >= _CLOSE and (stock.is_common or stock.name == text):
                found[stock.name] = max(found.get(stock.name, (0.0, 0)), (likeness, stock.market_cap))
        return sorted(found, key=found.__getitem__, reverse=True)[:3]

    def similar_themes(self, text: str) -> list[str]:
        """ "반도체주"처럼 없는 묶음을 말했을 때, 이름에 그 말이 든 테마들."""
        key = _GROUP_TAIL.sub("", _plain(text))
        return [f"{name} 테마" for name in self.themes if len(key) > 1 and key in _plain(name)]

    def at(self, text: str, start: int) -> Found | None:
        """start 에서 시작하는 이름 가운데 가장 긴 것."""
        if text[start].isspace():
            return None
        if start and _joined(text[start - 1], text[start]):  # "오르면한미반도체를". 짧은 이름은 다른 낱말의 가운데일 때가 많다
            return self._stock(text, start, shortest=4)
        for key, name in self._themes:  # 테마 이름은 "테마"나 "종목"이 뒤에 붙을 때만. "반도체가 오르면"은 무엇인지 모른다
            if (end := _match(text, start, key)) and (word := _THEME_WORD.match(text, end)):
                return Found("theme", name, word.end())
        if (code := _CODE.match(text, start)) and code[0] in self._universe:
            return Found("stock", code[0], code.end())
        return self._stock(text, start)

    def _stock(self, text: str, start: int, shortest: int = 2) -> Found | None:
        for key, symbol in self._stocks.get(text[start].casefold(), ()):
            if len(key) < shortest or not (end := _match(text, start, key)):
                continue
            if key.isascii() and end < len(text) and text[end].isascii() and text[end].isalnum():
                continue  # "SKT" 안의 SK 같은 것
            if len(key) > 2 or _AFTER_SHORT.match(text, end):
                return Found("stock", symbol, end)
        return None


def _plain(name: str) -> str:
    return "".join(name.split()).casefold()


def _joined(before: str, first: str) -> bool:
    """앞 글자와 이어진 낱말의 가운데인지. "주성엔지니어링"의 "성엔…"은 이름의 시작이 아니다."""
    if first.isascii():
        return before.isascii() and before.isalnum()
    return "가" <= before <= "힣"


def _match(text: str, start: int, key: str) -> int | None:
    """빈칸을 건너뛰며 key 와 견준다. 맞으면 끝나는 자리."""
    at = start
    for ch in key:
        while at < len(text) and at > start and text[at] == " ":
            at += 1
        if at >= len(text) or text[at].casefold() != ch:
            return None
        at += 1
    return at
