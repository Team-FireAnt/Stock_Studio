"""말했는데 코드에도 답에도 없는 것을 찾는다: 숫자, 종목, 색, 시각, 손절이나 익절 같은 규칙의 이름.

문장을 잘못 읽어도 코드는 멀쩡해 보인다. 그래서 다 쓴 뒤에 말한 것을 처음부터 다시 세어 본다.
어떻게 읽었는지는 묻지 않고, 이번에 쓰거나 고친 줄에 그 값이 있는지만 본다. 뜻까지 맞는지는 알 수 없다.
"""
from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from difflib import SequenceMatcher
from math import ceil

from ..alchemy.nodes import Attribute, Call, Literal, Name, Node, walk
from ..alchemy.words import COLOR_NAMES
from ..contracts import MICRO
from .amounts import Amount, amount_at
from .code import Code
from .names import Names
from .phrasebook import RENAME
from .pieces import Cutter, Piece, Subject
from .selling import EXIT_NAMES
from .spots import UNITS
from .wishes import Unread
from .work import Work

_WHY = "코드에 넣지 못했어요. 이 부분만 따로 다시 말해 주세요."
_TIMES = ("clock", "closing", "day_part")
_JOINING = ("filler", "comma", "joint", "stop", "verb", "action", "copula")  # 앞말이 아니라 이음말이라 함께 보여 줄 필요가 없다


def omitted(text: str, names: Names, before: Code, work: Work, told: str) -> list[Unread]:
    """text 에서 말했는데 이번에 바뀐 줄에도, told(답과 물음에 쓴 말)에도 없는 것."""
    if found := RENAME.search(text):  # 새 이름은 코드의 조건이 아니다
        text = text[: found.start()] + " " * len(found[0]) + text[found.end() :]
    written, out = _Written(before, work), []
    pieces = Cutter(text, names).run()
    for at, piece in enumerate(pieces):
        aside = pieces[at + 1 : at + 2] and pieces[at + 1].kind == "instead" and piece.kind in ("place", "name", "market")  # "손절 말고"
        if not aside and not written.has(piece) and not _said(piece, text, told, names, written.minutes):
            start, end = piece.start, piece.end
            if piece.kind == "amount" and at and pieces[at - 1].kind not in _JOINING:  # "5%"보다 "매도는 5%"가 알아보기 쉽다
                start = pieces[at - 1].start
            if piece.kind == "closing":  # "당일 청산"
                end = pieces[min(at + 1, len(pieces) - 1)].end
            if out and start <= out[-1][1] + 1:  # "손절"도 "2%"도 없으면 "손절 2%"로 한 번만 말한다
                start, end = out.pop()[0], end
            out.append((start, end))
    return [Unread(text[start:end].strip(), _WHY) for start, end in out]


class _Written:
    """이번에 새로 쓴 줄과, 고치거나 지운 옛 줄에 있던 것들."""

    def __init__(self, before: Code, work: Work):
        after = work.code
        self.minutes = after.interval
        self._values: set[tuple[str, Decimal]] = set()  # (단위, 값)
        self._sizes: tuple[set[Decimal], set[Decimal]] = (set(), set())  # 옛 줄과 새 줄의 주식 수와 금액
        self._words: set[str] = set()  # 함수, 색, 지수의 이름
        self._subjects: set[Subject] = set()
        gone, new = changed_lines(before.text, after.text)
        for code, lines, sizes in ((before, gone, self._sizes[0]), (after, new, self._sizes[1])):
            for node in walk(code.module):
                if node.span.line in lines:
                    self._read(code, node)
                    if isinstance(node, Literal) and node.kind in ("shares", "krw", "number", "ratio", "duration"):
                        sizes.add(Decimal(node.value) / MICRO)
        self._chart = Subject("stock", work.env.symbol) if after.follows_chart and new else None

    def _read(self, code: Code, node: Node) -> None:
        match node:
            case Literal(kind=kind, value=value) if kind in UNITS:
                size = Decimal(value) / MICRO
                self._values.add((UNITS[kind], size * 100 if kind == "ratio" else size))
            case Call(function=word) | Name(name=word):
                self._words.add(word)
        if isinstance(node, Name | Call | Attribute) and (subject := code.subject(node)):
            self._subjects.add(subject)

    def has(self, piece: Piece) -> bool:
        """이 조각이 코드에 있는지. 코드에 있어야 할 것이 아니면 언제나 참이다."""
        match piece.kind:
            case "amount":
                return self._has_amount(piece.data)
            case "name":
                return self._has_stock(piece.data)
            case "market" | "color":
                return piece.data in self._words
            case "place" if piece.data in EXIT_NAMES:  # "6만 원이 되면 손절"은 sell 로 쓴다
                return piece.data in self._words or "sell" in self._words
            case kind if kind in _TIMES:
                return "between_time" in self._words
        return True

    def _has_amount(self, amount: Amount) -> bool:
        value = abs(amount.value)
        if amount.unit in ("%", "원", "주"):
            return (amount.unit, value) in self._values
        if amount.unit == "배" and any(size * value in self._sizes[1] for size in self._sizes[0]):  # "수량을 두 배로"
            return True
        if amount.unit == "":  # "손절 2"는 2%로, "RSI 30"은 30으로 쓴다
            return any(value == size for _, size in self._values)
        bars = _in_bars(value, self.minutes) if amount.unit == "분" else value
        return (amount.unit, value) in self._values or ("", bars) in self._values

    def _has_stock(self, wanted: Subject) -> bool:
        """그 종목이나, 그 종목이 든 묶음."""
        within = {key for s in self._subjects for key in (s.key if s.kind == "stocks" else (s.key,))}
        return wanted in (self._chart, *self._subjects) or wanted.kind == "stock" and wanted.key in within


def changed_lines(before: str, after: str) -> tuple[set[int], set[int]]:
    """(없어지거나 바뀐 옛 줄, 새로 생기거나 바뀐 줄). 줄 번호는 1부터다."""
    codes = SequenceMatcher(None, before.splitlines(), after.splitlines(), autojunk=False).get_opcodes()
    moved = [(range(a + 1, b + 1), range(c + 1, d + 1)) for tag, a, b, c, d in codes if tag != "equal"]
    return {n for old, _ in moved for n in old}, {n for _, new in moved for n in new}


def _in_bars(value: Decimal, minutes: int) -> Decimal:
    """1분봉에서 "20분"은 20봉이다."""
    return Decimal(ceil(value / minutes))


def _said(piece: Piece, text: str, told: str, names: Names, minutes: int) -> bool:
    """답에서 이미 이야기했는지: "이미 10주예요", "‘5% 오르면’은 옮기지 못했어요"."""
    match piece.kind:
        case "amount":
            value, unit = abs(piece.data.value), piece.data.unit
            wanted = [(value, unit), *([(_in_bars(value, minutes), "봉")] if unit == "분" else [])]
            return any((abs(a.value), a.unit) in wanted for a in _amounts(told))
        case "name" if piece.data.kind == "stock" and names.name(piece.data.key) in told:
            return True
        case "color" if COLOR_NAMES[piece.data] in told:
            return True
        case "place" if EXIT_NAMES[piece.data] in told:
            return True
    return text[piece.start : piece.end].removesuffix(piece.josa).strip() in told


def _amounts(text: str) -> Iterator[Amount]:
    at = 0
    while at < len(text):
        if found := amount_at(text, at):
            yield found[0]
        at = found[1] if found else at + 1
