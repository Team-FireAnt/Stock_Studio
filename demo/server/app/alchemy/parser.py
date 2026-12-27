"""문장과 블록을 읽어 구문 트리를 만든다(v0 명세 2장, 데모 문법 2장). 식은 formulas.py 가 읽는다.

문장 하나가 틀리면 오류를 하나 적고 다음 줄부터 다시 읽는다. 그래서 여러 줄의 오류를 한 번에 알려 줄 수 있다.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..contracts import Fix, Span, TextEdit
from .cursor import Wrong
from .formulas import ARITHMETIC, COMPARISONS, MAX_NESTING, Formulas
from .korean import josa, named
from .lexer import VALUES, Token
from .nodes import (
    Action, Assign, Broken, BrokenStatement, Call, Expr, Function, Group, Guard, Handler, If, Literal, Module, Name,
    Signal, Statement, StrategyName, Top, Unary,
)
from .report import Reporter, replace
from .source import quoted, show
from .words import ACTIONS, EXAMPLES

_DECLARES = ("var", "let", "const", "def", "int", "float", "bool")  # 다른 언어에서 변수 앞에 붙이는 말
# 블록을 { 대신 무엇으로 열었는지 → (오류 코드, 메시지)
_OPENERS = {":": ("E_UNSUPPORTED", "콜론과 들여쓰기로 쓴 블록은 읽을 수 없어요."), "then": ("E_UNSUPPORTED", "then은 쓰지 않아요."),
            "": ("E_SYNTAX", "줄이 끝났는데 '{'가 없어요.")}


@dataclass(frozen=True, slots=True)
class _Loose:
    """{ } 없이 콜론이나 then, 들여쓰기로만 쓴 블록."""

    where: Span  # 오류를 보여 줄 자리
    mark: Span  # { 가 들어갈 자리. 콜론이나 then 을 썼으면 그 글자다
    end: int  # } 가 들어갈 자리
    closer: str


class Parser(Formulas):
    def __init__(self, tokens: list[Token], report: Reporter):
        super().__init__(tokens, report)
        self._loose: list[_Loose] = []

    # ---- 소스 전체 -----------------------------------------------------------

    def run(self) -> Module:
        strategy: StrategyName | None = None
        top: list[Top] = []
        handler: Handler | None = None
        self._skip_lines()
        while self._now.kind != "eof":
            start = self._at
            try:
                if self._is_word("strategy") and self._peek().kind == "string":
                    name = self._strategy(late=bool(strategy or top or handler))
                    strategy = strategy or name
                elif self._now.kind == "on":
                    handler = self._handler(handler)
                elif handler is not None:
                    raise self._after_handler()
                elif self._starts_body() and not self._is_word("strategy"):
                    handler = self._bare_body()
                else:
                    top.append(self._top())
                self._end_of_line()
            except Wrong:
                self._at = max(self._at, start)
                self._recover()
                if handler is None:
                    top.append(self._broken_from(start))
                self._take("}")
            self._skip_lines()
        if handler is None:
            self._no_handler()
        self._report_loose_blocks()
        return Module(self._source.span(0, len(self._source.text)), strategy, tuple(top), handler)

    def _strategy(self, late: bool) -> StrategyName:
        word, name = self._next(), self._next()
        node = StrategyName(self._span(word, name), Literal(self._span(name), "string", name.value))
        if late:
            self._wrong(word, "strategy 이름은 맨 위에 한 번만 쓸 수 있어요.", "맨 위로 옮기거나 지우세요.")
        return node

    def _starts_body(self) -> bool:
        """on 블록 안에 있어야 할 문장인지."""
        now, after = self._now, self._peek()
        return now.kind == "signal" or now.kind == "name" and (
            after.kind == "(" or now.text == "if" and after.kind not in ("=", "eof", "nl"))

    def _top(self) -> Top:
        now, after = self._now, self._peek()
        if now.kind == "name" and after.kind == "=":
            return self._assign()
        if self._is_word("guard") and after.kind == "name":
            return self._guard()
        if self._is_word("guard") and after.kind == "{":
            raise self._wrong(now, "guard { } 블록은 아직 없어요.",
                              "손절은 on 블록 안에 stop_loss(종목, 3%)로 쓰고, 한도는 guard daily_loss_limit = 30000KRW처럼 쓰세요.",
                              code="E_UNSUPPORTED")
        if self._is_word("fn") and after.kind == "name":
            return self._function()
        if self._is_word("strategy"):
            fixes = []
            if rest := self._rest_of_line():
                name = self._span(rest[0], rest[-1])
                fixes = [replace("큰따옴표로 감싸기", name, quoted(self._source.cut(name)))]
            raise self._wrong(now, "strategy 뒤에는 큰따옴표로 감싼 이름이 와야 해요.", 'strategy "하이닉스 따라 사기"처럼 쓰세요.', *fixes)
        if now.kind == "error":
            self._next()
            raise Wrong
        if now.kind == "name" and after.kind == "error":
            raise Wrong
        raise self._not_a_statement()

    def _guard(self) -> Guard:
        word, name = self._next(), self._next()
        self._expect("=", f"'{name.text}' 뒤에 =가", "guard daily_loss_limit = 30000KRW처럼 쓰세요.")
        value = self._expr()
        return Guard(self._span(word, value), name.text, self._span(name), value)

    def _function(self) -> Function:
        word, name = self._next(), self._next()
        how = "fn gap(a, b) = (a - b) / b처럼 쓰세요."
        self._expect("(", f"'{name.text}' 뒤에 (가", how)
        parameters: list[Name] = []
        while self._now.kind == "name":
            parameters.append(self._name(self._next()))
            if not self._take(","):
                break
        if self._now.kind != ")":
            raise self._unexpected("넣을 값의 이름이", how)
        self._next()
        self._expect("=", ") 뒤에 =가", how)
        body = self._expr()
        return Function(self._span(word, body), name.text, self._span(name), tuple(parameters), body)

    def _after_handler(self) -> Wrong:
        now = self._now
        if now.kind == "error":
            return Wrong()
        if self._starts_body():
            return self._wrong(now, "봉마다 실행할 문장은 on 블록 안에 써야 해요.", "이 줄을 '}' 위로 옮기세요.")
        return self._wrong(now, "on 블록 뒤에는 아무것도 쓸 수 없어요.", "on 블록 위로 옮기세요.")

    def _no_handler(self) -> None:
        last = self._now
        end = self._source.utf16(len(self._source.text))
        gap = "" if not self._source.text or self._source.text.endswith("\n") else "\n"
        fix = Fix("on 블록 넣기", (TextEdit(end, end, gap + "on bar_close(1m) {\n\n}\n"),))
        self._wrong(last, "봉마다 실행할 on 블록이 없어요.", "on bar_close(1m) { } 안에 신호나 주문을 쓰세요.", fix)

    # ---- on 블록 -------------------------------------------------------------

    def _handler(self, before: Handler | None) -> Handler:
        word = self._next()
        if before is not None:
            self._wrong(word, "on 블록은 하나만 쓸 수 있어요.", "먼저 쓴 on 블록 안으로 옮기세요.")
        interval = self._interval(word)
        body, last = self._block(word)
        handler = Handler(self._span(word, last), interval, body)
        return before or handler

    def _interval(self, word: Token) -> Expr:
        """`bar_close(1m)`. 틀렸으면 오류를 적고 블록이 시작하는 데까지 건너뛴다."""
        how = "on bar_close(1m)처럼 쓰세요."
        try:
            if self._now.kind == "error":
                raise Wrong
            name = self._next()
            if name.kind != "name":
                self._at -= 1
                raise self._unexpected("bar_close(1m)이", how)
            if name.text == "tick":
                until = self._until_block()
                raise self._wrong(name, "체결마다 실행하는 on tick은 아직 없어요.",
                                  "봉이 닫힐 때 판단하는 on bar_close(1m)을 쓰세요. 익절과 손절은 봉이 닫히기를 기다리지 않고 "
                                  "체결마다 봐요. 1분봉만 있는 시세에서는 1분마다 봐요.",
                                  Fix("bar_close(1m)으로 바꾸기",
                                      (TextEdit(self._span(name).start, self._span(until).end, "bar_close(1m)"),)),
                                  code="E_UNSUPPORTED")
            if name.text == "candle":
                self._wrong(name, "on candle은 아직 없어요.", "뜻이 같은 on bar_close를 쓰세요.",
                            replace("bar_close로 바꾸기", self._span(name), "bar_close"), code="E_UNSUPPORTED")
            elif name.text != "bar_close":
                self._wrong(name, f"on 뒤에 {named(show(name.text), '은/는')} 쓸 수 없어요.", how,
                            replace("bar_close로 바꾸기", self._span(name), "bar_close"))
            self._expect("(", "봉의 길이 (1m)이", how)
            value = self._next()
            if value.kind == "error":
                raise Wrong
            if value.kind != "minutes":
                self._at -= 1
                if value.kind == "number" and value.whole:
                    fix = replace(f"{value.text}m으로 바꾸기", self._span(value), f"{value.text}m")
                    raise self._wrong(value, "봉의 길이에는 분 단위를 붙여야 해요.", f"{value.text}m처럼 쓰세요.", fix)
                raise self._unexpected("1m처럼 분으로 쓴 봉의 길이가", how)
            self._expect(")", "봉의 길이 뒤에 )가", how)
            return self._literal(value)
        except Wrong:
            return Broken(self._span(word, self._until_block()))

    def _until_block(self) -> Token:
        """블록이 시작하는 자리까지 건너뛰고, 그 바로 앞의 토큰을 돌려준다."""
        while self._now.kind not in ("{", ":", "nl", "eof", "}"):
            self._at += 1
        return self._last

    def _bare_body(self) -> Handler:
        """on 블록 없이 적은 문장들. 블록 안에 있는 것으로 보고 끝까지 읽는다."""
        first = self._now
        if any(t.kind == "on" for t in self._tokens[self._at :]):
            raise self._wrong(first, "봉마다 실행할 문장은 on 블록 안에 써야 해요.", "이 줄을 on 블록 안으로 옮기세요.")
        text, start = self._source.text, self._source.utf16(self._source.line_start(first.start))
        end = self._source.utf16(len(text))
        closing = "}\n" if text.endswith("\n") else "\n}\n"
        self._wrong(first, "봉마다 실행할 문장은 on 블록 안에 써야 해요.", "on bar_close(1m) { }로 감싸세요.",
                    Fix("on 블록으로 감싸기", (TextEdit(start, start, "on bar_close(1m) {\n"), TextEdit(end, end, closing))))
        body: list[Statement] = []
        while self._now.kind != "eof":
            if statement := self._statement_or_skip():
                body.append(statement)
            self._take("}")
            self._skip_lines()
        return Handler(self._span(first, self._last), Literal(self._span(first), "minutes", 1_000_000, True),
                       tuple(body))

    # ---- 블록과 문장 ---------------------------------------------------------

    def _block(self, header: Token) -> tuple[tuple[Statement, ...], Token]:
        """블록의 문장들과 마지막 토큰. header 는 블록을 여는 on 이나 if."""
        self._nesting += 1
        try:
            if self._nesting > MAX_NESTING:
                raise self._wrong(header, "블록이 너무 깊이 겹쳤어요.", "조건을 and로 이어서 줄이세요.")
            if self._now.kind == "nl" and self._peek().kind == "{":
                gap = Span(self._span(self._last).end, self._span(self._peek()).start, 0, 0, 0, 0)
                self._next()
                self._wrong(self._now, "'{'는 같은 줄에 써야 해요.", "윗줄 끝으로 옮기세요.", replace("윗줄로 옮기기", gap, " "))
            if self._now.kind != "{" and self._opens_block(header):
                return self._loose_block(header)
            if self._now.kind != "{":
                raise self._unexpected("'{'가", "실행할 문장을 { }로 감싸세요.")
            if not self._now.text:  # 코드에는 없고 layout 이 넣은 것이다
                end = self._span(self._last).end
                self._wrong(self._last, "줄이 끝났는데 '{'가 없어요.", "실행할 문장을 { }로 감싸세요.",
                            Fix("'{' 넣기", (TextEdit(end, end, " {"),)))
            self._next()
            body: list[Statement] = []
            self._skip_lines()
            while self._now.kind not in ("}", "eof"):
                if statement := self._statement_or_skip():
                    body.append(statement)
                self._skip_lines()
            return tuple(body), self._next()
        finally:
            self._nesting -= 1

    def _opens_block(self, header: Token) -> bool:
        """여기서 블록이 시작하는지. { 를 빠뜨렸어도 다음 줄을 더 깊이 들여 썼으면 블록으로 본다."""
        now, after = self._now, self._peek()
        return now.kind in ("{", ":") or now.kind == "name" and now.text.lower() == "then" or now.kind == "nl" and (
            after.kind == "{" or after.kind not in ("eof", "}") and self._deeper(after, header))

    def _deeper(self, token: Token, header: Token) -> bool:
        return self._source.depth(token.start) > self._source.depth(header.start)

    def _statement_or_skip(self) -> Statement | None:
        start = self._at
        try:
            statement = self._statement()
            self._end_of_line()
            return statement
        except Wrong:
            self._recover()
            return self._broken_from(start)

    def _broken_from(self, start: int) -> BrokenStatement:
        first, second, third = (self._tokens[min(start + i, len(self._tokens) - 1)] for i in range(3))
        span = self._span(first, self._tokens[max(start, self._at - 1)])
        if first.kind == "name" and second.kind == "=":
            return BrokenStatement(span, defines=first.text)
        if second.kind == "name" and (first.kind == "signal" and third.kind == "=" or self._is_word("fn", first)):
            return BrokenStatement(span, defines=second.text)
        return BrokenStatement(span, calls=first.text if first.kind == "name" else "")

    def _statement(self) -> Statement:
        now, after = self._now, self._peek()
        if now.kind == "signal":
            return self._signal()
        if now.kind == "name":
            if after.kind == "=":
                return self._assign()
            if now.text == "if":
                return self._if()
            if after.kind == "(":
                return self._action()
        if now.kind == "error" or now.kind == "name" and after.kind == "error":
            raise Wrong
        raise self._not_a_statement()

    def _assign(self) -> Assign:
        name = self._next()
        self._next()
        value = self._expr()
        return Assign(self._span(name, value), name.text, self._span(name), value)

    def _signal(self) -> Signal:
        word = self._next()
        if self._now.kind != "name" or self._peek().kind != "=":
            raise self._wrong(word, "signal 뒤에는 신호의 이름과 =가 와야 해요.", "signal up = close > open처럼 쓰세요.")
        name = self._next()
        self._next()
        value = self._expr()
        return Signal(self._span(word, value), name.text, self._span(name), value)

    def _if(self) -> If:
        word = self._next()
        start = self._at
        try:
            condition = self._expr()
            if not self._opens_block(word):
                raise self._unexpected("'{'가", "if 조건 { }처럼 쓰세요.") if self._ends_line() else self._leftover()
        except Wrong:
            self._at = max(self._at, start)
            last = self._until_block()
            condition = Broken(self._span(self._tokens[start], last))
            if not self._opens_block(word):
                raise
        body, last = self._block(word)
        node = If(self._span(word, last), condition, body)
        if self._is_word("else") or self._now.kind == "nl" and self._is_word("else", self._peek()):
            self._else(word, condition)
        return node

    def _action(self) -> Action:
        call = self._postfix()
        if not isinstance(call, Call):
            raise self._wrong(call.span, "식만 있는 줄은 아무 일도 하지 않아요.", "이름 = 식처럼 이름을 붙이거나 signal로 내보내세요.")
        return Action(call.span, call)

    # ---- 다른 언어처럼 쓴 블록 -----------------------------------------------

    def _loose_block(self, header: Token) -> tuple[tuple[Statement, ...], Token]:
        """{ } 없이 쓴 블록. 뜻은 분명하므로 끝까지 읽고, 오류는 마지막에 하나로 묶어 적는다."""
        forgot = self._now.kind == "nl"
        where = self._span(self._last if forgot else self._next())
        mark = Span(where.end, where.end, 0, 0, 0, 0) if forgot else where
        body: list[Statement] = []
        if self._now.kind != "nl" and (statement := self._statement_or_skip()):
            body.append(statement)
        while self._now.kind == "nl" and self._peek().kind not in ("eof", "}") and self._deeper(self._peek(), header):
            self._next()
            if statement := self._statement_or_skip():
                body.append(statement)
        source, last = self._source, self._last
        if source.line_start(last.start) == source.line_start(header.start):
            self._loose.append(_Loose(where, mark, last.end, " }"))
        else:
            self._loose.append(_Loose(where, mark, source.line_end(last.end), f"\n{source.indent(header.start)}}}"))
        return tuple(body), last

    def _report_loose_blocks(self) -> None:
        """고칠 방법 하나로 모든 블록을 { }로 감싼다. 안쪽 블록이 먼저 적혀 있으므로 닫는 괄호는 적힌 순서대로 이어 붙인다."""
        if not self._loose:
            return
        self._report.blocks_guessed = True
        source, edits, closers = self._source, [], {}
        for block in self._loose:
            before = source.index(block.mark.start) - 1
            edits.append(TextEdit(block.mark.start, block.mark.end, "{" if source.text[before] in " \t" else " {"))
            closers[block.end] = closers.get(block.end, "") + block.closer
        edits += [TextEdit(source.utf16(at), source.utf16(at), text) for at, text in closers.items()]
        first = min(self._loose, key=lambda block: block.where.start)
        code, message = _OPENERS[source.cut(first.mark).lower()]
        self._report.error(code, first.where, message, "블록은 { }로 감싸세요.",
                           fixes=[Fix("중괄호로 감싸기", tuple(sorted(edits, key=lambda e: e.start)))])

    def _else(self, header: Token, condition: Expr) -> None:
        """else 는 없다. 앞의 조건을 모두 뒤집은 if 로 이어 쓰도록 고쳐 준다."""
        source, failed, edits = self._source, [condition], []
        self._take("nl")
        first, fixes = self._now, []
        try:
            while self._is_word("else"):
                before, word = self._last, self._next()
                text = "if " + " and ".join(map(self._opposite, failed))
                if self._is_word("if"):
                    self._next()
                    failed.append(self._expr())
                    text += f" and {self._term(failed[-1])}"
                start = word.start
                if source.line_start(before.start) == source.line_start(start):  # } else { 를 두 줄로 나눈다
                    start, text = before.end, f"\n{source.indent(header.start)}{text}"
                edits.append(TextEdit(source.utf16(start), source.utf16(self._last.end), text))
                self._block(word)
                if self._now.kind == "nl" and self._is_word("else", self._peek()):
                    self._next()
            fixes = [Fix("if로 바꾸기", tuple(edits))]
        except Wrong:
            self._recover()
        self._wrong(first, "else는 아직 없어요.", "if not (조건) { }를 따로 쓰세요.", *fixes, code="E_UNSUPPORTED")

    def _opposite(self, condition: Expr) -> str:
        """조건을 뒤집은 코드."""
        if isinstance(condition, Unary):
            return self._source.cut(condition.operand.span)
        return f"not {self._term(condition)}"

    def _term(self, condition: Expr) -> str:
        """and 로 이을 수 있게 쓴 조건."""
        text = self._source.cut(condition.span)
        return text if isinstance(condition, Name | Call | Group | Unary) else f"({text})"

    # ---- 줄을 잘못 쓴 곳 -----------------------------------------------------

    def _end_of_line(self) -> None:
        """문장이 끝났으면 줄도 끝나야 한다."""
        if not self._ends_line():
            raise self._leftover()

    def _leftover(self) -> Wrong:
        """식이 끝난 뒤에 무언가 더 있다."""
        now, after = self._now, self._peek()
        if wrong := self._miswritten():
            return wrong
        if self._is_word("if") and all(t.kind != "{" for t in self._rest_of_line()):
            return self._wrong(now, "if는 문장 뒤에 붙이지 않아요.", "if 조건 { } 안에 문장을 쓰세요.")
        if now.kind == "signal" or now.kind == "name" and (after.kind in ("=", "(") or now.text == "if"):
            at = self._span(now).start
            return self._wrong(now, "한 줄에는 문장을 하나만 쓸 수 있어요.", "줄을 바꿔 주세요.",
                               Fix("줄 바꾸기", (TextEdit(at, at, "\n" + self._source.indent(now.start)),)))
        return self._wrong(now, f"{named(show(now.text), '을/를')} 앞의 식과 이을 수 없어요.", "사이에 연산자를 쓰거나 줄을 바꾸세요.")

    def _not_a_statement(self) -> Wrong:
        now, after = self._now, self._peek()
        text = show(now.text)
        if now.kind == "name":
            if text == "else":
                return self._wrong(now, "else는 아직 없어요.", "if not (조건) { }를 따로 쓰세요.", code="E_UNSUPPORTED")
            if text in ("for", "while"):
                return self._wrong(now, "반복문은 없어요.", "봉마다 저절로 되풀이해요. 여러 봉은 sma, highest 같은 함수로 보세요.",
                                   code="E_UNSUPPORTED")
            if text in _DECLARES and after.kind == "name":
                gap = Span(self._span(now).start, self._span(after).start, 0, 0, 0, 0)
                return self._wrong(now, f"변수 앞에 {josa(text, '을/를')} 붙이지 않아요.", "이름 = 값으로 쓰세요.",
                                   replace(f"{text} 지우기", gap, ""))
            if text in ("guard", "fn", "strategy") and after.kind in ("name", "string", "{"):
                return self._wrong(now, f"{josa(text, '은/는')} on 블록 밖에 써야 해요.", "on 줄 위로 옮기세요.")
            if text in ACTIONS:
                return self._wrong(now, f"{text} 뒤의 값은 괄호로 감싸야 해요.", f"{EXAMPLES[text]}처럼 쓰세요.",
                                   *self._in_parentheses())
            if after.kind == "==":
                return self._wrong(after, "값에 이름을 붙일 때는 =를 한 번만 써요.", f"{text} = …로 쓰세요.",
                                   replace("=로 바꾸기", self._span(after), "="))
            if after.kind in ("+", "-", "*", "/") and self._peek(2).kind == "=":
                return self._wrong(after, "변수의 값은 바꿀 수 없어요.", "새 이름을 붙여 쓰세요.")
        if now.kind == "on":
            return self._wrong(now, "on 블록 안에 또 on을 쓸 수 없어요.", "on 블록은 하나만 쓰세요.")
        if now.kind == "{":
            return self._wrong(now, "앞에 if나 on이 없는 블록이에요.", "if 조건 { }처럼 쓰세요.")
        if now.kind in VALUES or now.kind in ("(", "[", "-", "not"):
            return self._wrong(now, "이 줄은 문장이 아니에요.", "이름 = 식, signal 이름 = 조건, if 조건 { } 가운데 하나로 쓰세요.")
        hint = "필요 없는 글자면 지우고, 앞줄에 이어지는 글이면 앞줄 끝에 붙여 쓰세요."
        if now.kind in (*COMPARISONS, *ARITHMETIC):
            hint = "앞줄의 식을 이으려면 식 전체를 괄호로 묶으세요."
        return self._wrong(now, f"줄을 {named(text, '으로/로')} 시작할 수 없어요.", hint)

    def _in_parentheses(self) -> list[Fix]:
        """`buy target 10shares` 를 `buy(target, 10shares)` 로. 값만 늘어놓은 줄이 아니면 고칠 방법이 분명하지 않다."""
        rest = self._rest_of_line()
        if not rest or any(t.kind not in (*VALUES, ",") for t in rest):
            return []
        values = ", ".join(t.text for t in rest if t.kind != ",")
        text = f"{self._now.text}({values})"
        return [replace(f"{show(text)} 쓰기", self._span(self._now, rest[-1]), text)]
