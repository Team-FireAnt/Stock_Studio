"""소스 글자의 위치.

안에서는 파이썬 글자 번호로 계산하고, 밖으로는 웹 편집기가 쓰는 UTF-16 번호(contracts.Span)로 내보낸다. 이모지처럼 UTF-16 에서
두 칸을 차지하는 글자가 앞에 있으면 두 번호가 달라진다.
"""
from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections.abc import Iterable

from ..contracts import MICRO, Span, TextEdit

_WIDE = re.compile("[\U00010000-\U0010ffff]")


class Source:
    def __init__(self, text: str):
        # 짝이 없는 서로게이트는 JSON 으로 내보낼 수 없어서 � 로 바꾼다. UTF-16 번호는 그대로다
        text = text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
        self.text = text
        self.starts = [0, *(m.end() for m in re.finditer("\n", text))]  # 줄마다 첫 글자의 번호
        self._wide = [m.start() for m in _WIDE.finditer(text)]
        self._wide16 = [at + n for n, at in enumerate(self._wide)]

    def utf16(self, index: int) -> int:
        """파이썬 글자 번호 → UTF-16 번호."""
        return index + bisect_left(self._wide, index)

    def index(self, utf16: int) -> int:
        """UTF-16 번호 → 파이썬 글자 번호."""
        return utf16 - bisect_left(self._wide16, utf16)

    def span(self, start: int, end: int) -> Span:
        a, b = self.utf16(start), self.utf16(end)
        line, end_line = bisect_right(self.starts, start), bisect_right(self.starts, end)
        return Span(a, b, line, a - self.utf16(self.starts[line - 1]) + 1,
                    end_line, b - self.utf16(self.starts[end_line - 1]) + 1)

    def cut(self, span: Span) -> str:
        """그 자리에 적힌 글자."""
        return self.text[self.index(span.start) : self.index(span.end)]

    def line_start(self, index: int) -> int:
        return self.starts[bisect_right(self.starts, index) - 1]

    def line_end(self, index: int) -> int:
        """그 줄의 끝(줄바꿈 글자 바로 앞)."""
        end = self.text.find("\n", index)
        end = len(self.text) if end < 0 else end
        return end - 1 if end > index and self.text[end - 1] == "\r" else end

    def indent(self, index: int) -> str:
        """그 줄 맨 앞의 빈칸."""
        start = self.line_start(index)
        return re.compile(r"[ \t]*").match(self.text, start)[0]

    def depth(self, index: int) -> int:
        """그 줄을 몇 칸 들여 썼는지. 탭은 네 칸으로 센다."""
        return len(self.indent(index).expandtabs(4))


def apply_edits(text: str, edits: Iterable[TextEdit]) -> str:
    """편집을 한꺼번에 적용한다. 같은 자리에 넣는 편집이 여럿이면 적힌 순서대로 놓인다."""
    source = Source(text)
    out, done = [], 0
    for edit in sorted(edits, key=lambda e: (e.start, e.end)):
        start = source.index(edit.start)
        if start < done:
            raise ValueError("겹치는 편집은 함께 적용할 수 없습니다.")
        out += [text[done:start], edit.text]
        done = source.index(edit.end)
    return "".join([*out, text[done:]])


def quoted(text: str) -> str:
    """소스에 넣을 문자열."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def plain(micro: int) -> str:
    """소스에 넣을 숫자. 쉼표를 쓰지 않는다."""
    whole, part = divmod(abs(micro), MICRO)
    return "-" * (micro < 0) + str(whole) + (f".{part:06d}".rstrip("0") if part else "")


def show(text: str, limit: int = 40) -> str:
    """안내 문장에 넣을 글자. 길면 자르고, 화면에 보이지 않는 글자는 번호로 바꾼다."""
    text = text if len(text) <= limit else text[: limit - 1] + "…"
    return "".join(c if c.isprintable() else f"U+{ord(c):04X}" for c in text)
