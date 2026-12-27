"""글자를 토큰으로 자른다(v0 명세 1장).

틀린 글자를 만나면 오류를 적고 되도록 뜻하려던 토큰으로 바꿔 넘긴다. 그래야 그 하나 때문에 뒤의 문법 오류가 줄줄이 나오지 않는다.
뜻을 짐작할 수 없으면 `error` 토큰을 넘기고, 파서는 그 자리를 읽지 못한 식으로 둔다.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

from .korean import josa, named
from .report import Reporter, replace
from .source import quoted, show
from .words import COLORS

KEYWORDS = frozenset({"on", "signal", "and", "or", "not", "true", "false"})
UNITS = {"KRW": "krw", "shares": "shares", "%": "ratio", "m": "minutes"}
MAX_VALUE = 2**63 - 1

_SYMBOL = re.compile(r">=|<=|==|!=|[><=+\-*/()\[\]{},.:]")
_NUMBER = re.compile(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")
_DIGITS = re.compile(r"[0-9.]+")
_GROUPED = re.compile(r"[1-9][0-9]{0,2}(?:,[0-9]{3})+(?![0-9])(?:\.[0-9]+)?")  # 70,000
_STRING = re.compile(r'"((?:[^"\\\n]|\\["\\])*)"')
_COLOR = re.compile(r"#[0-9A-Fa-f]{6}(?![0-9A-Za-z_])")

# 흔히 쓰는 다른 표기 → (넣을 글자, 넘길 토큰)
_OTHER_SYMBOLS = {
    "&&": "and", "||": "or", "!": "not", "=>": ">=", "=<": "<=", "<>": "!=", "≥": ">=", "≤": "<=", "≠": "!=",
    "×": "*", "÷": "/", "−": "-", "–": "-",
}
_OTHER_SYMBOL = re.compile("|".join(re.escape(s) for s in _OTHER_SYMBOLS))
_QUOTES = {"'": "'", "‘": "’", "’": "’", "“": "”", "”": "”", "「": "」"}

_SCALES = {"십": 10, "백": 100, "천": 1_000, "만": 10_000, "십만": 100_000, "백만": 1_000_000, "천만": 10_000_000, "억": 10**8,
           "십억": 10**9, "백억": 10**10, "천억": 10**11, "조": 10**12}
# 한글 단위 → (이 언어의 단위, 곱할 수). 단위 없이 "3만"이라고만 쓰면 금액으로 본다
_KOREAN_UNITS = {"원": ("KRW", 1), "주": ("shares", 1), "분": ("m", 1), "시간": ("m", 60), "퍼센트": ("%", 1), "프로": ("%", 1),
                 "": ("KRW", 1), "봉": ("", 1), "개": ("", 1), "배": ("", 1), "종목": ("", 1)}
_LONGEST_FIRST = "|".join(sorted(_SCALES, key=len, reverse=True))
_KOREAN = re.compile(f"({_LONGEST_FIRST})?({'|'.join(u for u in _KOREAN_UNITS if u)}|)")
_OTHER_UNITS = {
    "krw": ("KRW", 1), "won": ("KRW", 1), "share": ("shares", 1), "shares": ("shares", 1), "pct": ("%", 1),
    "percent": ("%", 1), "min": ("m", 1), "mins": ("m", 1), "minute": ("m", 1), "minutes": ("m", 1), "h": ("m", 60),
    "hour": ("m", 60), "hours": ("m", 60),
}
_DAYS = ("d", "day", "days", "일")


@dataclass(frozen=True, slots=True)
class Token:
    """kind 는 name, 값의 종류(number krw shares ratio minutes string), nl, eof, error 이고 예약어와 기호는 그 글자다."""

    kind: str
    text: str
    start: int
    end: int
    value: int | str = 0
    whole: bool = False  # 소수점 없는 숫자


VALUES = frozenset({"number", "krw", "shares", "ratio", "minutes", "string", "true", "false", "name", "error"})


def _digit(c: str) -> bool:
    """0~9. 다른 문자의 숫자는 아니다."""
    return c.isascii() and c.isdigit()


class Lexer:
    def __init__(self, report: Reporter):
        self._report = report
        self._source = report.source
        self._text = report.source.text
        self._tokens: list[Token] = []
        self._depth = 0

    def run(self) -> list[Token]:
        at, text = 0, self._text
        while at < len(text):
            at = self._next(at)
        self._add("eof", at, at)
        return self._tokens

    def _add(self, kind: str, start: int, end: int, value: int | str = 0, whole: bool = False,
             text: str | None = None) -> int:
        self._tokens.append(Token(kind, self._text[start:end] if text is None else text, start, end, value, whole))
        return end

    def _error(self, code: str, start: int, end: int, message: str, hint: str = "", fix: str | None = None,
               label: str = "") -> None:
        span = self._source.span(start, end)
        fixes = () if fix is None else (replace(label or f"{josa(fix, '으로/로')} 바꾸기", span, fix),)
        self._report.error(code, span, message, hint, fixes=fixes)

    def _next(self, at: int) -> int:
        """토큰 하나를 읽고 다음 자리를 돌려준다."""
        text, c = self._text, self._text[at]
        if c in " \t":
            return at + 1
        if c == "\n" or text.startswith("\r\n", at):
            return self._add("nl", at, at + 1 + (c == "\r"))
        if text.startswith("//", at):
            return self._line_end(at)
        if text.startswith("/*", at):
            return self._block_comment(at)
        if _digit(c) or c == "." and _digit(text[at + 1 : at + 2]) and not self._after_value(at):
            return self._number(at)
        if c.isidentifier():
            return self._name(at)
        if c == '"' or c in _QUOTES:
            return self._string(at)
        if found := _OTHER_SYMBOL.match(text, at):
            if found[0] != "!" or not text.startswith("!=", at):
                return self._other_symbol(at, found[0])
        if found := _SYMBOL.match(text, at):
            self._depth += (c in "([") - (c in ")]")
            return self._add(found[0], at, found.end())
        return self._unknown(at)

    def _after_value(self, at: int) -> bool:
        """값 바로 뒤인지. `leader.1` 의 점은 소수점이 아니라 leader 에서 무언가를 읽으려는 점이다."""
        last = self._tokens[-1] if self._tokens else None
        return last is not None and last.end == at and (last.kind in VALUES or last.kind in (")", "]"))

    def _line_end(self, at: int) -> int:
        end = self._text.find("\n", at)
        end = len(self._text) if end < 0 else end
        return end - 1 if self._text[end - 1] == "\r" else end

    # ---- 이름 ---------------------------------------------------------------

    def _name(self, at: int) -> int:
        end = self._name_end(at)
        name = unicodedata.normalize("NFC", self._text[at:end])
        if self._join_unit(at, end, name):
            return end
        return self._add(name if name in KEYWORDS else "name", at, end, text=name)

    def _name_end(self, at: int) -> int:
        """이름에 쓸 수 있는 글자(XID_Continue)가 이어지는 데까지."""
        while at < len(self._text) and ("a" + self._text[at]).isidentifier():
            at += 1
        return at

    def _join_unit(self, at: int, end: int, name: str) -> bool:
        """`10 shares` 처럼 숫자와 띄어 쓴 단위. 숫자 바로 뒤에 이름이 오는 문법은 없으므로 단위로 본다."""
        last = self._tokens[-1] if self._tokens else None
        if last is None or last.kind != "number" or self._text[last.end : at].strip(" \t") or not _unit_of(name):
            return False
        self._tokens.pop()
        if name in UNITS:
            written = last.text + name
            self._error("E_LITERAL", last.start, end, "숫자와 단위는 붙여 써야 해요.", f"{josa(written, '으로/로')} 쓰세요.", written)
            self._literal(last.start, last.text, name, end)
        else:
            self._bad_suffix(last.start, last.text, name, end)
        return True

    # ---- 숫자 ---------------------------------------------------------------

    def _number(self, at: int) -> int:
        """숫자와 바로 뒤의 단위를 토큰 하나로 읽는다."""
        if (grouped := _GROUPED.match(self._text, at)) and (self._depth <= 0 or ",0" in grouped[0]):
            return self._grouped(at, grouped)
        end = _DIGITS.match(self._text, at).end()
        digits = self._text[at:end]
        suffix_end = self._name_end(end + self._text.startswith("%", end))
        suffix = self._text[end:suffix_end]
        if not _NUMBER.fullmatch(digits):
            return self._bad_digits(at, digits, suffix, suffix_end)
        if suffix and suffix not in UNITS:
            return self._bad_suffix(at, digits, suffix, suffix_end)
        return self._literal(at, digits, suffix, suffix_end)

    def _literal(self, at: int, digits: str, suffix: str, end: int) -> int:
        kind = UNITS.get(suffix, "number")
        whole, _, fraction = digits.partition(".")
        if fraction and kind in ("shares", "minutes"):
            what, right = ("수량", "10shares") if kind == "shares" else ("분", "10m")
            self._error("E_LITERAL", at, end, f"{what}에는 소수를 쓸 수 없어요.", f"{right}처럼 정수로 쓰세요.")
            return self._add("error", at, end)
        places = 4 if kind == "ratio" else 6  # 3% 는 0.03 이라 두 자리를 더 쓴다
        kept = fraction.rstrip("0")
        if len(kept) > places:
            self._error("E_LITERAL", at, end, f"소수점 아래 {places}자리까지만 쓸 수 있어요.", "아래 자리를 줄여 주세요.")
            return self._add("error", at, end)
        value = MAX_VALUE + 1 if len(whole) > 20 else int(whole + kept.ljust(places, "0"))
        if value > MAX_VALUE:
            self._error("E_LITERAL", at, end, "너무 큰 숫자예요.", f"{MAX_VALUE // 10**places:,}까지 쓸 수 있어요.")
            return self._add("error", at, end)
        return self._add(kind, at, end, value, not fraction)

    def _grouped(self, at: int, grouped: re.Match[str]) -> int:
        end = self._name_end(grouped.end())
        end = end + 1 if self._text.startswith("%", end) else end
        plain = self._text[at:end].replace(",", "")
        self._error("E_LITERAL", at, end, "숫자에는 쉼표를 넣을 수 없어요.", f"{josa(plain, '으로/로')} 쓰세요.", plain)
        digits = grouped[0].replace(",", "")
        suffix = self._text[grouped.end() : end]
        return self._literal(at, digits, suffix, end) if suffix in ("", *UNITS) else self._add("error", at, end)

    def _bad_digits(self, at: int, digits: str, suffix: str, end: int) -> int:
        fixed = re.sub("^0+(?=[0-9])", "", digits)
        if re.fullmatch(r"0[0-9]+(\.[0-9]+)?", digits):
            message, hint = "숫자는 0으로 시작할 수 없어요.", "앞의 0을 빼 주세요."
            if re.fullmatch("[0-9]{6}", digits) and not suffix:
                hint, fixed = "종목코드라면 큰따옴표로 감싸 주세요.", f'"{digits}"'
            elif re.fullmatch("0[0-9][0-5][0-9]", digits) and not suffix:
                hint, fixed = "시각이라면 큰따옴표로 감싸 주세요.", f'"{digits[:2]}:{digits[2:]}"'
        elif re.fullmatch(r"\.[0-9]+", digits):
            message, hint, fixed = "소수점 앞에도 숫자가 있어야 해요.", "앞에 0을 붙여 주세요.", "0" + digits
        elif re.fullmatch(r"[0-9]+\.", digits):
            message, hint, fixed = "소수점 뒤에도 숫자가 있어야 해요.", "점을 빼거나 뒤에 숫자를 쓰세요.", fixed[:-1]
        else:
            message, hint, fixed = f"{named(show(digits), '은/는')} 숫자로 읽을 수 없어요.", "점은 한 번만 쓸 수 있어요.", ""
        self._error("E_LITERAL", at, end, message, hint, fixed + suffix if fixed and suffix in ("", *UNITS) else None)
        return self._add("error", at, end)

    def _bad_suffix(self, at: int, digits: str, suffix: str, end: int) -> int:
        if unit := _unit_of(suffix):
            name, times = unit
            written = f"{Decimal(digits) * times:f}"
            written = (written.rstrip("0").rstrip(".") if "." in written else written) + name
            if suffix.isascii():
                self._error("E_LITERAL", at, end, f"{named(suffix, '이라는/라는')} 단위는 없어요.",
                            f"{josa(written, '으로/로')} 쓰세요.", written)
            else:
                self._error("E_UNSUPPORTED", at, end, "한글 단위는 아직 쓸 수 없어요.", f"{josa(written, '으로/로')} 쓰세요.", written)
            if found := _NUMBER.match(written):  # 뜻은 분명하므로 뒤의 검사는 이어서 한다
                return self._literal(at, found[0], written[found.end() :], end)
        elif found := re.fullmatch("([_0-9]+)(KRW|shares|m|)", suffix):
            plain = (digits + found[1]).replace("_", "")
            self._error("E_LITERAL", at, end, "숫자 안에는 밑줄을 넣을 수 없어요.", f"{josa(plain + found[2], '으로/로')} 쓰세요.",
                        plain + found[2])
            return self._literal(at, plain, found[2], end)
        elif re.fullmatch("[eE][0-9]*", suffix):
            self._error("E_LITERAL", at, end, "1e3 같은 지수 표기는 쓸 수 없어요.", "1000처럼 풀어 쓰세요.")
        else:
            hint = "시간은 분으로만 써요. 정규장 하루는 390m이에요." if suffix in _DAYS else "쓸 수 있는 단위는 KRW, shares, %, m이에요."
            self._error("E_LITERAL", at, end, f"{named(show(suffix), '이라는/라는')} 단위는 없어요.", hint)
        return self._add("error", at, end)

    # ---- 문자열 --------------------------------------------------------------

    def _string(self, at: int) -> int:
        if found := _STRING.match(self._text, at):
            return self._add("string", at, found.end(), re.sub(r"\\(.)", r"\1", found[1]))
        line_end = self._line_end(at)
        close = _QUOTES.get(self._text[at], '"')
        end = self._text.find(close, at + 1, line_end) + 1
        if self._text[at] == '"':  # 닫지 않았거나, 쓸 수 없는 \ 표기가 들어 있다
            body = self._text[at + 1 : line_end]
            closed = re.match(r'(?:[^"\\]|\\.)*"', body)
            if closed and re.search(r"\\", closed[0]):
                end = at + 1 + closed.end()
                self._error("E_LITERAL", at, end, '문자열 안에서는 \\"와 \\\\만 쓸 수 있어요.', "다른 \\ 표기는 지워 주세요.")
                return self._add("string", at, end, closed[0][:-1])
            end = at + 1 + len(re.sub(r"[\s)\],{]*(?://.*)?$", "", body))
            self._error("E_LITERAL", at, end, "문자열을 닫는 큰따옴표가 없어요.", "글자가 끝나는 곳에 큰따옴표를 붙여 주세요.",
                        self._text[at:end] + '"', "큰따옴표로 닫기")
            return self._add("string", at, end, self._text[at + 1 : end])
        if not end:
            self._error("E_SYNTAX", at, at + 1, "짝이 없는 따옴표가 있어요.", "문자열은 큰따옴표로 감싸 주세요.")
            return self._add("error", at, at + 1)
        content = self._text[at + 1 : end - 1]
        right = quoted(content)
        self._error("E_LITERAL", at, end, "문자열은 큰따옴표로 감싸야 해요.", f"이렇게 쓰세요: {show(right)}", right, "큰따옴표로 바꾸기")
        return self._add("string", at, end, content)

    # ---- 쓰지 않는 기호 --------------------------------------------------------

    def _other_symbol(self, at: int, written: str) -> int:
        meant = _OTHER_SYMBOLS[written]
        self._error("E_SYNTAX", at, at + len(written), f"'{written}' 기호는 쓰지 않아요.", f"이렇게 쓰세요: {meant}",
                    f"{meant} " if meant == "not" else meant, f"{meant} 쓰기")
        return self._add(meant, at, at + len(written), text=meant)

    def _block_comment(self, at: int) -> int:
        end = self._text.find("*/", at + 2)
        end = len(self._text) if end < 0 else end + 2
        self._error("E_SYNTAX", at, end, "주석은 /* */로 감싸지 않아요.", "줄마다 앞에 //를 붙여 주세요.")
        return end

    def _semicolon(self, at: int) -> int:
        """문장 뒤의 세미콜론. 같은 줄에 문장이 이어지면 줄을 바꾸고, 줄의 끝이면 지운다."""
        after = at + 1
        while self._text[after : after + 1] in (" ", "\t"):
            after += 1
        fix = replace("줄 바꾸기", self._source.span(at, after), "\n" + self._source.indent(at))
        if self._text[after : after + 1] in ("", "\r", "\n") or self._text.startswith("//", after):
            fix = replace("세미콜론 지우기", self._source.span(at, at + 1), "")
        self._report.error("E_SYNTAX", self._source.span(at, at + 1), "문장은 세미콜론이 아니라 줄바꿈으로 나눠요.",
                           "줄 끝의 세미콜론은 지우고, 뒤에 문장이 더 있으면 줄을 바꾸세요.", fixes=[fix])
        return self._add("nl", at, at + 1)

    def _unknown(self, at: int) -> int:
        text, c = self._text, self._text[at]
        last = self._tokens[-1] if self._tokens else None
        if c == "%" and last is not None and last.kind == "number" and not text[last.end : at].strip(" \t"):
            self._tokens.pop()
            self._error("E_LITERAL", last.start, at + 1, "숫자와 %는 붙여 써야 해요.", f"{last.text}%처럼 쓰세요.", last.text + "%")
            return self._literal(last.start, last.text, "%", at + 1)
        if c == "%":
            self._error("E_SYNTAX", at, at + 1, "나머지를 구하는 %는 없어요.", "%는 3%처럼 숫자 바로 뒤에 붙여 퍼센트로만 써요.")
            return self._add("error", at, at + 1)
        if c == ";":
            return self._semicolon(at)
        if color := _COLOR.match(text, at):
            self._error("E_UNSUPPORTED", at, color.end(), "색은 번호가 아니라 이름으로 써요.", f"쓸 수 있는 색: {', '.join(COLORS)}")
            return self._add("error", at, color.end())
        if c == "#":
            self._error("E_SYNTAX", at, at + 1, "주석은 #이 아니라 //로 시작해요.", "이렇게 쓰세요: // 설명", "//", "// 쓰기")
            return self._line_end(at)
        plain = unicodedata.normalize("NFKC", c)
        if not c.isprintable() or plain.isspace():
            self._error("E_SYNTAX", at, at + 1, f"보이지 않는 글자 {josa(f'U+{ord(c):04X}', '이/가')} 있어요.",
                        "지우거나 보통 빈칸으로 바꿔 주세요.", " ", "빈칸으로 바꾸기")
            return at + 1
        if plain != c and _SYMBOL.fullmatch(plain):  # 전각 기호
            self._error("E_SYNTAX", at, at + 1, f"'{c}'는 넓은 글자예요.", f"보통 글자로 쓰세요: {plain}", plain, f"{plain} 쓰기")
            self._depth += (plain in "([") - (plain in ")]")
            return self._add(plain, at, at + 1, text=plain)
        self._error("E_SYNTAX", at, at + 1, f"{named(show(c), '은/는')} 쓸 수 없는 글자예요.", "지워 주세요.", "", "지우기")
        return at + 1


def _unit_of(suffix: str) -> tuple[str, Decimal] | None:
    """한글 단위나 흔히 쓰는 다른 표기 → (이 언어의 단위, 곱할 수)."""
    if suffix.lower() in _OTHER_UNITS:
        unit, times = _OTHER_UNITS[suffix.lower()]
        return unit, Decimal(times)
    if suffix in UNITS:
        return suffix, Decimal(1)
    if suffix and (found := _KOREAN.fullmatch(suffix)):
        unit, times = _KOREAN_UNITS[found[2]]
        return unit, Decimal(times * _SCALES.get(found[1], 1))
    return None
