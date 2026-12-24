from dataclasses import dataclass
import re
import unicodedata


@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    line: int
    column: int


class CompileError(ValueError):
    def __init__(self, token, code, message):
        super().__init__(f"{token.line}:{token.column} {code} {message}")


NUMBER = re.compile(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:KRW|shares|%|m|(?:천만|천|만|억)[원주]?|[원주])?")
STRING = re.compile(r'"(?:[^"\\\r\n]|\\["\\])*"')
KEYWORDS = set("on signal and or not true false if guard".split())


def lex(source):
    offset = 0
    line = column = 1
    delimiters = []
    partners = {"(": ")", "[": "]", "{": "}"}
    while offset < len(source):
        char = source[offset]
        token = Token(char, char, line, column)
        if char in " \t":
            column += 1
            offset += 1
            continue
        if source.startswith("//", offset):
            end = source.find("\n", offset)
            offset = end if end >= 0 else len(source)
            continue
        if char == "\n":
            if not any(t.kind in "([" for t in delimiters):
                yield Token("NL", char, line, column)
            line += 1
            column = 1
            offset += 1
            continue
        if char == '"':
            match = STRING.match(source, offset)
            if not match:
                raise CompileError(token, "E_LITERAL", "문자열 또는 이스케이프가 올바르지 않습니다.")
            token = Token("string", match[0], line, column)
        elif char in "0123456789":
            match = NUMBER.match(source, offset)
            end = match.end()
            if end < len(source) and (("a" + source[end]).isidentifier() or source[end] in ".%"):
                raise CompileError(token, "E_LITERAL", "숫자 또는 단위 표기가 올바르지 않습니다.")
            token = Token("number", match[0], line, column)
        elif char.isidentifier():
            end = offset + 1
            while end < len(source) and ("a" + source[end]).isidentifier():
                end += 1
            name = source[offset:end]
            normalized = unicodedata.normalize("NFC", name)
            yield Token(normalized if normalized in KEYWORDS else "name", normalized, line, column)
            column += len(name)
            offset = end
            continue
        elif source[offset:offset + 2] in (">=", "<=", "==", "!="):
            pair = source[offset:offset + 2]
            token = Token(pair, pair, line, column)
        elif char not in "()[]{}.,=+-*/<>":
            raise CompileError(token, "E_LEX", f"알 수 없는 문자 {char!r}")
        if token.kind in partners:
            delimiters.append(token)
        if token.kind in partners.values():
            if not delimiters or partners[delimiters[-1].kind] != token.kind:
                expected = partners[delimiters[-1].kind] if delimiters else "없음"
                raise CompileError(token, "E_DELIMITER", f"기대하는 닫는 기호: {expected}")
            delimiters.pop()
        yield token
        column += len(token.text)
        offset += len(token.text)
    if delimiters:
        opened = delimiters[-1]
        raise CompileError(opened, "E_DELIMITER", f"{partners[opened.kind]}가 필요합니다.")
    yield Token("EOF", "", line, column)
