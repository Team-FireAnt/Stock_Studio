"""소스에서 문장이나 조건 하나를 지우는 편집. 지운 자리에 빈 줄이나 주인 없는 주석이 남지 않게 한다."""
from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Iterable

from ..contracts import Span, TextEdit
from .nodes import Logic, Where
from .source import Source

_GAP = re.compile(r"(?:\s|//[^\n]*)*")  # 빈칸, 줄바꿈, 주석


def without_statements(source: Source, spans: Iterable[Span]) -> tuple[TextEdit, ...]:
    """문장들을 지운다. 줄에 다른 것이 없으면 줄째 지우고, 그 줄에 붙은 주석과 바로 위의 주석도 함께 지운다."""
    lines = source.text.split("\n")
    gone: set[int] = set()
    edits: list[TextEdit] = []
    for span in spans:
        start, end = source.index(span.start), source.index(span.end)
        before, after = source.text[source.line_start(start) : start], source.text[end : source.line_end(end)].strip()
        if before.strip() or after and not after.startswith("//"):
            edits.append(TextEdit(span.start, span.end, ""))
        else:
            gone.update(range(span.line - 1, span.end_line))
    for first in sorted(gone):
        if first - 1 not in gone:
            gone.update(_comments_above(lines, first, gone))
    edits += [_without_lines(source, *_with_blank_line(lines, first, last)) for first, last in _runs(gone, lines)]
    return tuple(sorted(edits, key=lambda e: e.start))


def _without_lines(source: Source, first: int, last: int) -> TextEdit:
    """first 부터 last 까지의 줄을 지운다. 줄 번호는 0부터 센다."""
    if last + 1 < len(source.starts):
        begin, end = source.starts[first], source.starts[last + 1]
    else:  # 소스의 마지막 줄이면 앞의 줄바꿈을 지운다
        begin, end = source.line_end(source.starts[first - 1]) if first else 0, len(source.text)
    return TextEdit(source.utf16(begin), source.utf16(end), "")


def _comments_above(lines: list[str], first: int, gone: set[int]) -> range:
    """first 줄 바로 위에 이어 쓴 주석. 아래에 남는 문장이 붙어 있으면 그 문장의 주석일 수 있어 그대로 둔다."""
    below = first
    while below < len(lines) and below in gone:
        below += 1
    if below < len(lines) and lines[below].strip() and not lines[below].strip().startswith(("//", "}")):
        return range(0)
    top = first
    while top > 0 and lines[top - 1].strip().startswith("//"):
        top -= 1
    return range(top, first)


def _with_blank_line(lines: list[str], first: int, last: int) -> tuple[int, int]:
    """위아래의 빈 줄이 겹치지 않게 하나를 함께 지운다."""
    above = lines[first - 1].strip() if first else ""
    below = lines[last + 1].strip() if last + 1 < len(lines) else "}"
    if not below and (not above or above.endswith("{")):
        return first, last + 1
    return (first - 1, last) if first and not above and below == "}" else (first, last)


def _runs(gone: set[int], lines: list[str]) -> list[tuple[int, int]]:
    """지울 줄을 이어진 것끼리 묶는다. 사이에 빈 줄뿐이면 그 빈 줄도 함께 지운다."""
    runs: list[tuple[int, int]] = []
    for n in sorted(gone):
        if runs and not "".join(lines[runs[-1][1] + 1 : n]).strip():
            runs[-1] = runs[-1][0], n
        else:
            runs.append((n, n))
    return runs


def without_term(source: Source, logic: Logic, at: int) -> tuple[TextEdit, ...]:
    """`a and b and c` 에서 at 번째 조건과 그 앞뒤의 and 하나를 지운다."""
    terms = logic.terms
    if at == 0:
        return (TextEdit(terms[0].span.start, terms[1].span.start, ""),)
    text, end = source.text, source.index(terms[at].span.end)
    word = _GAP.match(text, source.index(terms[at - 1].span.end)).end()
    before, after = text[source.line_start(word) : word].strip(), text[end : source.line_end(end)].strip()
    if before or after and not after.startswith("//"):
        return (TextEdit(terms[at - 1].span.end, terms[at].span.end, ""),)
    first, last = (bisect_right(source.starts, i) - 1 for i in (word, end))  # and 로 시작하는 줄이면 줄째 지운다
    return (_without_lines(source, first, last),)


def without_condition(where: Where) -> tuple[TextEdit, ...]:
    """`targets where 조건` 에서 where 부터 지운다."""
    return (TextEdit(where.base.span.end, where.span.end, ""),)
