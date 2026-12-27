"""괄호의 짝을 맞추고 줄바꿈을 정리한다(v0 명세 2장).

- 소괄호와 대괄호 안의 줄바꿈은 빈칸이고, 그 밖의 줄바꿈은 문장을 끝낸다.
- 다음 줄이 and, or, where 로 시작하면 앞줄에 이어진다(데모 문법 2장).
- 짝이 틀린 문장은 오류를 하나만 적고, 읽을 수 있는 앞부분만 남긴 채 `error` 토큰으로 줄인다. 그래서 여기서 나온 토큰은
  언제나 짝이 맞고, 파서는 그 문장을 다시 나무라지 않는다.
- on 이나 if 줄이 { 없이 끝났는데 짝 없는 } 가 뒤에 남으면, 글자가 빈 { 토큰을 넣어 블록을 제대로 읽게 한다. 오류는 파서가 적는다.
- 반대로 } 가 모자라면 들여쓰기를 보고 블록이 끝났어야 할 자리에 글자가 빈 } 토큰을 넣는다.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..contracts import Fix, TextEdit
from .lexer import VALUES, Token
from .report import Reporter
from .source import show
from .words import ACTIONS, OPTIONS

CLOSER = {"(": ")", "[": "]", "{": "}"}
_ENDS_VALUE = VALUES | {")", "]"}
_BLOCK_WORDS = ("if", "guard", "fn", "strategy")


@dataclass(frozen=True, slots=True)
class _Block:
    """아직 닫지 않은 블록."""

    opener: Token
    header: Token  # 블록을 연 줄의 첫 토큰
    indented: bool  # 안쪽을 더 깊이 들여 썼는지. 그래야 들여쓰기로 끝나는 자리를 알 수 있다


class Layout:
    def __init__(self, tokens: list[Token], report: Reporter):
        self._in = tokens
        self._report = report
        self._source = report.source
        self._at = 0
        self._out: list[Token] = []
        self._blocks: list[_Block] = []
        self._brackets: list[Token] = []  # 지금 문장에서 아직 닫지 않은 ( 와 [
        self._handler: Token | None = None  # on 블록을 연 {
        self._start = 0  # 지금 문장이 시작한 자리(self._out 의 번호)
        self._lonely, self._spare, self._missing = _unpaired(tokens)
        report.blocks_guessed = self._spare + self._missing > 0

    def run(self) -> list[Token]:
        while (token := self._in[self._at]).kind != "eof":
            self._at += 1
            match token.kind:
                case "nl":
                    self._newline(token)
                case "(" | "[":
                    self._brackets.append(token)
                    self._out.append(token)
                case ")" | "]":
                    self._close(token)
                case "{":
                    self._open_block(token)
                case "}":
                    self._close_block(token)
                case _:
                    self._out.append(token)
        self._finish(token)
        return self._out

    # ---- 줄바꿈 --------------------------------------------------------------

    def _newline(self, token: Token) -> None:
        while self._in[self._at].kind == "nl":
            self._at += 1
        if self._brackets:
            if self._brackets[0].start not in self._lonely or not self._forgot_closer():
                return
            self._unclosed()
        elif self._continues(self._at):
            return
        self._end_statement(token)
        while self._missing and self._blocks and self._ended_above(self._blocks[-1]):
            self._missing -= 1
            self._insert_closers(self._blocks[-1:], "이 줄 아래에 '}'를 쓰세요.")

    def _forgot_closer(self) -> bool:
        """끝내 닫히지 않는 괄호가 이 줄에서 닫혔어야 하는지. 다음 줄이 새 문장이거나, 값 뒤에 또 값이 오면 그렇다."""
        after, then = self._in[self._at], self._in[min(self._at + 1, len(self._in) - 1)]
        if after.kind in ("on", "signal") or after.text in _BLOCK_WORDS or after.text in ACTIONS and then.kind == "(":
            return True
        if after.kind == "name" and then.kind == "=":
            return after.text not in OPTIONS  # `color=red` 처럼 부를 때 이름을 붙여 쓰는 값이면 아직 괄호 안이다
        return self._out[-1].kind in _ENDS_VALUE and after.kind in VALUES and after.text != "where"

    def _continues(self, at: int) -> bool:
        """이 토큰으로 시작하는 줄이 앞줄에 이어지는지. `where = close` 는 v0 에서 쓸 수 있는 변수 선언이다."""
        token = self._in[at]
        return token.kind in ("and", "or") or token.text == "where" and self._in[at + 1].kind != "="

    def _end_statement(self, token: Token) -> None:
        if self._spare and self._forgot_brace():
            self._spare -= 1
            self._open_block(Token("{", "", token.start, token.start))
            return
        if self._out and self._out[-1].kind not in ("nl", "{"):
            self._out.append(Token("nl", "\n", token.start, token.end))
        self._start = len(self._out)

    def _forgot_brace(self) -> bool:
        """지금 끝난 줄이 { 를 빠뜨린 on 이나 if 인지. 콜론으로 썼거나 { 를 다음 줄에 썼으면 파서가 알려 준다."""
        line = self._out[self._start :]
        if not line or line[-1].kind == ":" or self._in[self._at].kind == "{":
            return False
        return line[0].kind == "on" or line[0].text == "if" and [t.kind for t in line[1:2]] != ["="]

    # ---- 괄호 ---------------------------------------------------------------

    def _close(self, token: Token) -> None:
        if not self._brackets:
            self._error(token, f"'{token.text}'의 짝이 되는 여는 괄호가 없어요.", f"'{token.text}'를 지우거나 앞에 여는 괄호를 쓰세요.",
                        "지우기", TextEdit(*self._range(token), ""))
        elif CLOSER[self._brackets[-1].kind] == token.kind:
            self._brackets.pop()
            self._out.append(token)
        else:
            self._wrong_closer(token, self._brackets[-1])

    def _wrong_closer(self, token: Token, opener: Token) -> None:
        """`close[1)` 처럼 다른 괄호로 닫았다. 바꿔 써야 짝이 맞는지, 앞에 하나를 더 넣어야 맞는지 보고 고칠 방법을 정한다."""
        need = CLOSER[opener.kind]
        start, end = self._range(token)
        last = self._out[-1]
        before = [t.kind for t in self._brackets]
        after = [t.kind for t in self._in[self._at : self._statement_end()]]
        if _balanced([*before, need, token.kind, *after]) and not _balanced([*before, need, *after]):
            hint, label, edit = f"'{last.text}' 뒤에 '{need}'를 쓰세요.", f"'{need}' 넣기", TextEdit(start, start, need)
        else:
            hint, label, edit = f"'{token.text}' 대신 '{need}'로 닫으세요.", f"'{need}'로 바꾸기", TextEdit(start, end, need)
        self._error(token, f"'{opener.kind}'를 닫을 '{need}'가 필요해요.", hint, label, edit, opener)
        self._out.append(token)
        self._at = self._statement_end()
        self._break_statement(self._in[self._at - 1].end)

    def _open_block(self, token: Token) -> None:
        if self._brackets:
            self._unclosed()
        header = self._out[self._start] if self._start < len(self._out) else token
        if header.kind == "on":
            self._handler = token
        at = self._at
        while self._in[at].kind == "nl":
            at += 1
        indented = at == self._at or self._source.depth(self._in[at].start) > self._source.depth(header.start)
        self._blocks.append(_Block(token, header, indented))
        self._out.append(token)
        self._start = len(self._out)

    def _close_block(self, token: Token) -> None:
        if self._brackets:
            self._unclosed()
        last = len(self._blocks) == 1 and self._blocks[0].opener is self._handler
        if not self._blocks or self._spare and last and self._more_follows():
            self._error(token, "'}'의 짝이 되는 '{'가 없어요.", "'}'를 지우세요.", "지우기", TextEdit(*self._range(token), ""))
            self._spare -= 1
            return
        self._blocks.pop()
        if self._out[-1].kind == "nl":
            self._out.pop()
        self._out.append(token)
        self._start = len(self._out)

    def _more_follows(self) -> bool:
        """on 블록을 닫는 } 뒤에 문장이 더 있는지. 짝 없는 } 가 따로 남아 있으면 이 } 가 잘못 들어간 것이다."""
        after = next(t for t in self._in[self._at :] if t.kind != "nl")
        return after.kind not in ("}", "on", "eof")

    def _ended_above(self, block: _Block) -> bool:
        """다음 줄의 들여쓰기를 보면 이 블록이 앞줄에서 끝났어야 하는지."""
        after = self._in[self._at]
        back = self._source.depth(block.header.start) - self._source.depth(after.start)
        return block.indented and after.kind != "eof" and (back > 0 or back == 0 and after.kind != "}")

    def _insert_closers(self, blocks: list[_Block], hint: str) -> None:
        """안쪽부터 blocks 를 닫는 } 가 지금까지 읽은 줄 아래에 있는 것으로 본다."""
        if self._out[-1].kind == "nl":
            self._out.pop()
        last = self._out[-1]
        at = self._source.utf16(self._source.line_end(last.end))
        text = "".join(f"\n{self._source.indent(b.header.start)}}}" for b in reversed(blocks))
        self._error(last, "'{'를 닫을 '}'가 필요해요.", hint, "'}' 넣기", TextEdit(at, at, text), blocks[0].opener)
        self._out += [Token("}", "", last.end, last.end)] * len(blocks)
        self._out.append(Token("nl", "\n", last.end, last.end))
        self._start = len(self._out)
        del self._blocks[-len(blocks) :]

    def _finish(self, eof: Token) -> None:
        if self._brackets:
            self._unclosed()
        if self._blocks:
            self._insert_closers(self._blocks[:], "코드 맨 끝에 '}'를 쓰세요.")
        self._end_statement(eof)
        self._out.append(eof)

    # ---- 짝이 틀린 문장 ---------------------------------------------------------

    def _unclosed(self) -> None:
        """지금 문장의 마지막 토큰 뒤에 있어야 할 닫는 괄호가 없다."""
        last, opener = self._out[-1], self._brackets[-1]
        need, missing = CLOSER[opener.kind], "".join(CLOSER[t.kind] for t in reversed(self._brackets))
        end = self._range(last)[1]
        self._error(last, f"'{opener.kind}'를 닫을 '{need}'가 필요해요.", f"'{show(last.text)}' 뒤에 '{show(missing)}'를 쓰세요.",
                    f"'{show(missing)}' 넣기", TextEdit(end, end, missing), opener)
        self._break_statement(last.end)

    def _break_statement(self, end: int) -> None:
        """지금 문장(소스의 end 까지)을 앞부분과 error 토큰으로 줄인다."""
        self._brackets.clear()
        tokens = self._out[self._start :]
        kinds = [t.kind for t in tokens[:3]]
        if kinds[:2] == ["name", "="]:
            head = 2
        else:
            head = 3 if kinds == ["signal", "name", "="] else 1 if kinds[0] in ("name", "on") else 0
        start = tokens[min(head, len(tokens) - 1)].start
        self._out[self._start :] = [*tokens[:head], Token("error", self._source.text[start:end], start, end)]

    def _statement_end(self) -> int:
        """망가진 문장이 끝나는 자리. 줄이 바뀌어도 쉼표나 연산자로 끝났으면 아직 이어지는 중이다."""
        at = self._at
        while (kind := self._in[at].kind) not in ("{", "}", "eof"):
            if kind == ":" and self._in[at + 1].kind == "nl":
                break
            if kind == "nl" and self._in[at - 1].kind in _ENDS_VALUE and self._starts_line(at):
                break
            at += 1
        return at

    def _starts_line(self, at: int) -> bool:
        """이 줄바꿈 뒤에서 새 문장이 시작하는지."""
        while self._in[at].kind == "nl":
            at += 1
        first = self._in[at]
        return (first.kind in ("signal", "on", "}", "eof") or first.text in _BLOCK_WORDS
                or first.kind == "name" and self._in[at + 1].kind in ("=", "("))

    # ---- 오류 ---------------------------------------------------------------

    def _range(self, token: Token) -> tuple[int, int]:
        return self._source.utf16(token.start), self._source.utf16(token.end)

    def _error(self, token: Token, message: str, hint: str, label: str, edit: TextEdit,
               opener: Token | None = None) -> None:
        source = self._source
        related = ((f"여기서 연 '{opener.kind}'", source.span(opener.start, opener.end)),) if opener else ()
        self._report.error("E_DELIMITER", source.span(token.start, token.end), message, hint,
                           fixes=(Fix(label, (edit,)),), related=related)


def _unpaired(tokens: list[Token]) -> tuple[set[int], int, int]:
    """(끝내 닫히지 않는 소괄호와 대괄호의 자리, 짝 없는 } 의 수, 닫지 않은 { 의 수). 괄호의 모양은 가리지 않고 수만 맞춘다."""
    lonely: set[int] = set()
    open_: list[int] = []
    blocks = spare = 0
    for token in tokens:
        match token.kind:
            case "(" | "[":
                open_.append(token.start)
            case ")" | "]":
                del open_[-1:]
            case "{" | "}" | "on" | "signal" | "eof":  # 식 안에 올 수 없는 것
                lonely.update(open_)
                open_.clear()
                if token.kind == "{":
                    blocks += 1
                elif token.kind == "}" and blocks:
                    blocks -= 1
                elif token.kind == "}":
                    spare += 1
    return lonely, spare, blocks


def _balanced(kinds: list[str]) -> bool:
    open_: list[str] = []
    for kind in kinds:
        if kind in ("(", "["):
            open_.append(kind)
        elif kind in (")", "]") and (not open_ or CLOSER[open_.pop()] != kind):
            return False
    return not open_
