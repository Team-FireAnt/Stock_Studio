"""식을 읽는다. 재귀 하강이고, 사칙연산은 순위로 묶는다(v0 명세 3장)."""
from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from ..contracts import Fix, TextEdit
from .cursor import Cursor, Wrong
from .korean import josa, named
from .lexer import VALUES, Token
from .nodes import (
    Argument, Attribute, Binary, Broken, Call, Expr, Group, Index, ListOf, Literal, Logic, Name, Node, Unary, Where,
)
from .report import Reporter, replace
from .source import show

MAX_NESTING = 40  # 괄호와 블록이 겹치는 깊이
MAX_HEIGHT = 100  # 식 하나를 나무로 그렸을 때의 높이. a + b + c … 처럼 길게 이은 식도 여기에 걸린다

COMPARISONS = ("==", "!=", "<", "<=", ">", ">=")
ARITHMETIC = {"+": 1, "-": 1, "*": 2, "/": 2}
_LITERALS = ("number", "krw", "shares", "ratio", "minutes", "string", "true", "false")
_CROSSES = ("crosses_above", "crosses_below")

N = TypeVar("N", bound=Node)


class Formulas(Cursor):
    def __init__(self, tokens: list[Token], report: Reporter):
        super().__init__(tokens, report)
        self._nesting = 0
        self._heights: dict[Node, int] = {}

    def _expr(self) -> Expr:
        base = self._or()
        if not self._is_word("where"):
            return base
        self._next()
        condition = self._or()
        return self._tree(Where(self._span(base, condition), base, condition), base, condition)

    def _or(self) -> Expr:
        return self._logic("or", self._and)

    def _and(self) -> Expr:
        return self._logic("and", self._not)

    def _logic(self, word: str, part: Callable[[], Expr]) -> Expr:
        terms = [part()]
        while self._take(word) or self._shouted(word):
            terms.append(part())
        if len(terms) == 1:
            return terms[0]
        return self._tree(Logic(self._span(terms[0], terms[-1]), word, tuple(terms)), *terms)

    def _shouted(self, word: str) -> Token | None:
        """`AND` 처럼 대문자로 쓴 예약어. 이름이 올 수 없는 자리에서만 부른다."""
        now = self._now
        if now.kind != "name" or now.text.lower() != word:
            return None
        self._wrong(now, f"{josa(word, '은/는')} 소문자로 써야 해요.", f"{now.text} 대신 {josa(word, '을/를')} 쓰세요.",
                    replace(f"{josa(word, '으로/로')} 바꾸기", self._span(now), word))
        return self._next()

    def _not(self) -> Expr:
        words = []
        while word := self._take("not") or self._peek().kind in VALUES and self._shouted("not"):
            words.append(word)
        value = self._comparison()
        for word in reversed(words):
            value = self._tree(Unary(self._span(word, value), "not", value), value)
        return value

    def _comparison(self) -> Expr:
        left = self._sum(0)
        now = self._now
        if self._is_word("is"):
            self._wrong(now, "is는 쓰지 않아요.", "같은지 보려면 ==를 쓰세요.", replace("==로 바꾸기", self._span(now), "=="),
                        code="E_UNSUPPORTED")
        elif now.kind == "name" and now.text in _CROSSES:
            return self._infix_cross(left)
        elif now.kind not in COMPARISONS:
            return left
        self._next()
        right = self._sum(0)
        if self._now.kind in COMPARISONS:
            middle = self._source.cut(right.span)
            raise self._wrong(self._now, "비교는 한 번에 하나만 할 수 있어요.",
                              f"and로 나누세요. 예: … {show(middle)} and {show(middle)} {self._now.text} …",
                              Fix("and로 나누기", (TextEdit(right.span.end, right.span.end, f" and {middle}"),)))
        operator = "==" if now.text == "is" else now.kind
        return self._tree(Binary(self._span(left, right), operator, left, right), left, right)

    def _infix_cross(self, left: Expr) -> Expr:
        """`close crosses_above highest(high, 20)`. 함수 호출로 고쳐 읽고, 지금 봉이 든 창이면 [1] 도 함께 넣어 준다."""
        word = self._next()
        right = self._sum(0)
        span = self._span(left, right)
        edits = [TextEdit(span.start, span.start, f"{word.text}("), TextEdit(left.span.end, right.span.start, ", "),
                 TextEdit(span.end, span.end, ")")]
        window, field = ("highest", "high") if word.text == "crosses_above" else ("lowest", "low")
        if isinstance(right, Call) and right.function == window and right.arguments:
            series = right.arguments[0].value
            if isinstance(series, Attribute | Name) and series.name == field:
                edits.insert(2, TextEdit(series.span.end, series.span.end, "[1]"))
        parts = [Argument(left.span, None, left), Argument(right.span, None, right)]
        self._wrong(word, f"{word.text}는 두 값 사이에 쓰지 않고 함수로 불러요.", f"{word.text}(a, b)처럼 쓰세요.",
                    Fix("함수로 바꾸기", tuple(edits)), code="E_UNSUPPORTED")
        return self._tree(Call(span, word.text, self._span(word), tuple(parts)), left, right)

    def _sum(self, rank: int) -> Expr:
        """순위가 rank 보다 높은 연산만 묶는다. 같은 순위는 왼쪽부터 묶는다."""
        left = self._unary()
        while ARITHMETIC.get(self._now.kind, 0) > rank:
            operator = self._next()
            right = self._sum(ARITHMETIC[operator.kind])
            whole = Binary(self._span(left, right), operator.kind, left, right)
            left = self._tree(whole, left, right)
        return left

    def _unary(self) -> Expr:
        if self._now.kind == "+":
            self._wrong(self._now, "숫자 앞에 +는 붙이지 않아요.", "+를 지우세요.", replace("+ 지우기", self._span(self._now), ""))
            self._next()
        signs = []
        while sign := self._take("-"):
            signs.append(sign)
        value = self._postfix()
        for sign in reversed(signs):
            value = self._tree(Unary(self._span(sign, value), "-", value), value)
        return value

    def _postfix(self) -> Expr:
        value = self._primary()
        while True:
            if self._take("."):
                if self._now.kind != "name":
                    raise self._unexpected("점 뒤에 이름이", "target.close처럼 쓰세요.")
                name = self._next()
                value = self._tree(Attribute(self._span(value, name), value, name.text, self._span(name)), value)
            elif opener := self._take("["):
                offset = self._nested(self._expr, opener)
                close = self._expect("]", "'['를 닫을 ']'가")
                value = self._tree(Index(self._span(value, close), value, offset), value, offset)
            else:
                return value

    def _primary(self) -> Expr:
        now = self._now
        if now.kind == "error":
            self._next()
            return Broken(self._span(now))
        if now.kind in _LITERALS:
            return self._literal(self._next())
        if now.kind == "name":
            self._next()
            return self._call(now) if self._now.kind == "(" else self._name(now)
        if now.kind == "(":
            return self._group()
        if now.kind == "[":
            return self._list()
        if now.kind == "not":
            raise self._wrong(now, "여기에는 not을 바로 쓸 수 없어요.", "(not 조건)처럼 괄호로 묶으세요.")
        raise self._unexpected("값이")

    def _name(self, token: Token) -> Name:
        return Name(self._span(token), token.text)

    def _literal(self, token: Token) -> Literal:
        if token.kind in ("true", "false"):
            return Literal(self._span(token), "bool", token.kind == "true")
        return Literal(self._span(token), token.kind, token.value, token.whole)

    def _group(self) -> Expr:
        opener = self._next()
        if self._now.kind == ")":
            raise self._wrong(self._span(opener, self._now), "괄호 안이 비어 있어요.", "식을 넣거나 괄호를 지우세요.")
        inner = self._nested(self._expr, opener)
        close = self._expect(")", "'('를 닫을 ')'가") if self._now.kind in ("nl", "eof", "}") else self._take(")")
        if close is None:
            raise self._leftover_inside(commas=False)
        return self._tree(Group(self._span(opener, close), inner), inner)

    def _list(self) -> ListOf:
        opener = self._next()
        items = self._many("]", self._expr, opener)
        close = self._next()
        if not items:
            raise self._wrong(self._span(opener, close), "목록이 비어 있어요.", '[stock("SK하이닉스"), stock("한미반도체")]처럼 종목을 넣으세요.')
        return self._tree(ListOf(self._span(opener, close), tuple(items)), *items)

    def _call(self, name: Token) -> Call:
        opener = self._next()
        arguments = self._many(")", self._argument, opener)
        close = self._next()
        return self._tree(Call(self._span(name, close), name.text, self._span(name), tuple(arguments)),
                          *(a.value for a in arguments))

    def _many(self, closer: str, part: Callable[[], N], opener: Token) -> list[N]:
        """쉼표로 나눈 것들. 닫는 괄호 바로 앞에서 멈춘다."""
        out: list[N] = []
        while self._now.kind != closer:
            out.append(self._nested(part, opener))
            comma = self._take(",")
            if comma and self._now.kind == closer:
                raise self._wrong(comma, "마지막 쉼표는 쓸 수 없어요.", "쉼표를 지우거나 뒤에 값을 더 쓰세요.",
                                  replace("쉼표 지우기", self._span(comma), ""))
            if not comma and self._now.kind != closer:
                raise self._leftover_inside(commas=True)
        return out

    def _argument(self) -> Argument:
        now = self._now
        if now.kind == "name" and self._peek().kind == "=":
            self._next()
            self._next()
            value = self._expr()
            return Argument(self._span(now, value), now.text, value)
        value = self._expr()
        return Argument(value.span, None, value)

    # ---- 크기 ---------------------------------------------------------------

    def _tree(self, node: N, *parts: Expr) -> N:
        """식 노드를 하나 쌓는다. 너무 높아지면 멈춘다."""
        height = 1 + max((self._heights.get(p, 0) for p in parts), default=0)
        if height > MAX_HEIGHT:
            raise self._wrong(node.span, "식이 너무 길거나 깊어요.", "중간 결과에 이름을 붙여 여러 줄로 나누세요.")
        self._heights[node] = height
        return node

    def _nested(self, parse: Callable[[], Expr], opener: Token) -> Expr:
        self._nesting += 1
        try:
            if self._nesting > MAX_NESTING:
                raise self._wrong(opener, "괄호가 너무 깊이 겹쳤어요.", "중간 결과에 이름을 붙여 여러 줄로 나누세요.")
            return parse()
        finally:
            self._nesting -= 1

    # ---- 식 뒤에 남은 것 ---------------------------------------------------------

    def _leftover_inside(self, *, commas: bool) -> Wrong:
        """괄호 안에서 식이 끝난 뒤에 무언가 더 있다. commas 는 쉼표로 값을 나누는 괄호인지."""
        now = self._now
        if wrong := self._miswritten():
            return wrong
        if commas and now.kind in (*VALUES, "[", "not"):
            end = self._span(self._last).end
            return self._wrong(now, "값과 값 사이에는 쉼표를 써야 해요.", f"{named(show(now.text), '이/가')} 앞의 값과 다른 값이면 쉼표로 나누세요.",
                               Fix("쉼표 넣기", (TextEdit(end, end, ","),)))
        return self._wrong(now, f"{named(show(now.text), '을/를')} 앞의 식과 이을 수 없어요.", "사이에 연산자를 쓰거나 괄호를 닫으세요.")

    def _miswritten(self) -> Wrong | None:
        """식 뒤에 왔을 때 무엇을 뜻했는지 아는 것."""
        now, after, last = self._now, self._peek(), self._last
        if now.kind == "error":
            return Wrong()
        if now.kind == "=":
            return self._wrong(now, "식 안에서 같은지 비교할 때는 =를 두 번 써요.", "값이 같은지 보려면 ==를 쓰세요.",
                               replace("==로 바꾸기", self._span(now), "=="))
        if now.kind == "(" and last.kind in _LITERALS:
            at = self._span(now).start
            return self._wrong(now, "곱하기 기호는 생략할 수 없어요.", "사이에 *를 쓰세요.", Fix("* 넣기", (TextEdit(at, at, " * "),)))
        if now.text in ("x", "X") and after.kind in _LITERALS:
            return self._wrong(now, "곱하기는 *로 써요.", "x 대신 *를 쓰세요.", replace("*로 바꾸기", self._span(now), "*"))
        if self._is_word("where"):
            return self._wrong(now, "where는 한 번만 쓸 수 있어요.", "조건을 and로 이으세요.",
                               replace("and로 바꾸기", self._span(now), "and"))
        return None
