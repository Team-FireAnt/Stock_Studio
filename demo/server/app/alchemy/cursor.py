"""토큰을 하나씩 읽는 도구. 문법이 틀린 자리에서 오류를 적고 빠져나오는 일도 여기에서 한다."""
from __future__ import annotations

from ..contracts import Fix, Span
from .korean import named
from .lexer import Token
from .nodes import Node
from .report import Reporter
from .source import show


class Wrong(Exception):
    """문법이 틀렸다. 오류는 이미 적었고, 이 예외는 문장 밖으로 빠져나가는 데만 쓴다."""


class Cursor:
    def __init__(self, tokens: list[Token], report: Reporter):
        self._tokens = tokens
        self._report = report
        self._source = report.source
        self._at = 0

    @property
    def _now(self) -> Token:
        return self._tokens[self._at]

    @property
    def _last(self) -> Token:
        return self._tokens[self._at - 1]

    def _peek(self, ahead: int = 1) -> Token:
        return self._tokens[min(self._at + ahead, len(self._tokens) - 1)]

    def _next(self) -> Token:
        token = self._now
        if token.kind != "eof":
            self._at += 1
        return token

    def _take(self, kind: str) -> Token | None:
        return self._next() if self._now.kind == kind else None

    def _is_word(self, word: str, token: Token | None = None) -> bool:
        token = token or self._now
        return token.kind == "name" and token.text == word

    def _skip_lines(self) -> None:
        while self._take("nl"):
            pass

    def _ends_line(self) -> bool:
        return self._now.kind in ("nl", "}", "eof")

    def _rest_of_line(self) -> list[Token]:
        """지금 토큰 뒤로 이 줄에 남은 것."""
        end = self._at + 1
        while self._tokens[end].kind not in ("nl", "}", "eof"):
            end += 1
        return self._tokens[self._at + 1 : end]

    def _span(self, first: Token | Node, last: Token | Node | None = None) -> Span:
        """first 부터 last 까지."""
        a = first.span if isinstance(first, Node) else self._source.span(first.start, first.end)
        if last is None or last is first:
            return a
        b = last.span if isinstance(last, Node) else self._source.span(last.start, last.end)
        return Span(a.start, b.end, a.line, a.col, b.end_line, b.end_col)

    # ---- 오류 ---------------------------------------------------------------

    def _wrong(self, where: Token | Span, message: str, hint: str = "", *fixes: Fix, code: str = "E_SYNTAX") -> Wrong:
        """오류를 적고 던질 예외를 돌려준다."""
        self._report.error(code, where if isinstance(where, Span) else self._span(where), message, hint, fixes=fixes)
        return Wrong()

    def _unexpected(self, wanted: str, hint: str = "") -> Wrong:
        """wanted("값이")가 와야 하는 자리에 다른 것이 왔다."""
        token = self._now
        if token.kind in ("nl", "eof", "}") or not token.text:
            return self._wrong(self._last if self._at else token, f"줄이 끝났는데 {wanted} 없어요.",
                               hint or "식을 다음 줄로 이으려면 괄호로 묶거나 다음 줄을 and, or로 시작하세요.")
        return self._wrong(token, f"여기에는 {wanted} 와야 하는데 {named(show(token.text), '이/가')} 있어요.",
                           hint or "앞에 빠진 것이 있는지 보고, 필요 없는 글자면 지우세요.")

    def _expect(self, kind: str, wanted: str, hint: str = "") -> Token:
        if self._now.kind == "error":
            raise Wrong
        if self._now.kind != kind:
            raise self._unexpected(wanted, hint)
        return self._next()

    def _recover(self) -> None:
        """이 문장의 끝까지 건너뛴다. 문장 안에 열린 블록이 있으면 그 블록도 통째로 건너뛴다."""
        depth = 0
        while self._now.kind != "eof":
            if self._now.kind in ("nl", "}") and depth == 0:
                return
            depth += (self._now.kind == "{") - (self._now.kind == "}")
            self._at += 1
