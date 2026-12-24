from dataclasses import dataclass

from .lexer import CompileError, Token, lex


@dataclass(frozen=True)
class Expr:
    op: str
    token: Token
    args: tuple = ()


PRIORITY = {"or": 1, "and": 2, "==": 4, "!=": 4, "<": 4, ">": 4,
            "<=": 4, ">=": 4, "+": 5, "-": 5, "*": 6, "/": 6}


class Parser:
    def __init__(self, source):
        self.tokens = iter(lex(source.replace("\r\n", "\n")))
        self.current = next(self.tokens)

    def take(self, kind=None):
        token = self.current
        if kind is not None and token.kind != kind:
            raise CompileError(token, "E_SYNTAX", f"{kind!r} 필요. 입력: {token.text!r}")
        if token.kind != "EOF":
            self.current = next(self.tokens)
        return token

    def accept(self, kind):
        if self.current.kind == kind:
            return self.take()
        return None

    def lines(self):
        while self.accept("NL"):
            pass

    def program(self):
        self.lines()
        guard = None
        if self.accept("guard"):
            self.take("{")
            self.lines()
            name = self.take("name")
            if name.text != "stop_loss":
                raise CompileError(name, "E_GUARD", "stop_loss 설정이 필요합니다.")
            self.take("=")
            guard = self.expression()
            self.lines()
            self.take("}")
            self.lines()
        self.take("on")
        handler = self.take("name")
        if handler.text not in ("bar_close", "candle"):
            raise CompileError(handler, "E_SYNTAX", "bar_close 또는 candle 핸들러가 필요합니다.")
        self.take("(")
        period = self.take("number")
        self.take(")")
        statements = self.block()
        self.lines()
        self.take("EOF")
        return period, guard, statements

    def block(self):
        self.take("{")
        self.lines()
        statements = []
        while self.current.kind != "}":
            statements.append(self.statement())
            if self.current.kind != "}":
                self.take("NL")
                self.lines()
        self.take("}")
        return statements

    def statement(self):
        if token := self.accept("if"):
            condition = self.expression()
            return "if", token, (condition, self.block())
        signal = self.accept("signal")
        name = self.take("name")
        if not signal and self.current.kind == "(":
            return "call", name, self.call(name)
        self.take("=")
        return "signal" if signal else "bind", name, self.expression()

    def call(self, token):
        self.take("(")
        arguments = []
        if self.current.kind != ")":
            arguments.append(self.expression())
            while self.accept(","):
                arguments.append(self.expression())
        self.take(")")
        return Expr("call", token, tuple(arguments))

    def expression(self, minimum=1):
        token = self.take()
        if token.kind in {"-", "not"}:
            if token.kind == "not" and minimum > 3:
                raise CompileError(token, "E_SYNTAX", "not 표현식을 괄호로 묶으세요.")
            left = Expr("neg" if token.kind == "-" else "not", token,
                        (self.expression(7 if token.kind == "-" else 3),))
        else:
            left = self.primary(token)
        compared = False
        while (priority := PRIORITY.get(self.current.kind, 0)) >= minimum:
            operator = self.take()
            if priority == 4 and compared:
                raise CompileError(operator, "E_SYNTAX", "비교를 and로 연결하세요.")
            right = self.expression(priority + 1)
            left = Expr(operator.kind, operator, (left, right))
            compared = priority == 4
        return left

    def primary(self, token):
        if token.kind == "(":
            node = self.expression()
            self.take(")")
        elif token.kind in {"number", "string", "true", "false"}:
            node = Expr("literal", token)
        elif token.kind == "name":
            if self.current.kind == "(":
                node = self.call(token)
            else:
                path = token.text
                while self.accept("."):
                    path += "." + self.take("name").text
                node = Expr("name", token, (path,))
        else:
            raise CompileError(token, "E_SYNTAX", "수식이 필요합니다.")
        while bracket := self.accept("["):
            offset = self.expression()
            self.take("]")
            node = Expr("history", bracket, (node, offset))
        return node
