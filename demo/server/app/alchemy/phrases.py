"""검사를 마친 조건을 한국어 문장으로 읽는다. 조건 카드, 신호등, 그림의 이름이 모두 이 문장을 쓴다."""
from __future__ import annotations

from typing import Literal as OneOf

from .korean import josa
from .nodes import Expr, Name
from .nouns import DEEP, MARKET_NAMES, NOBODY, SIGNS, Nouns, Parts, join, said, symbol_of, tail, times_of
from .source import show
from .units import BOOL, DURATION, MONEY, NUMBER, QUANTITY, RATIO, TIME
from .values import CROSSES, WINDOWS, Value, is_change

# 더 클 때와 더 작을 때 쓰는 말. 뒤에 "지 않음"이나 "거나 같음"을 붙이도록 줄기만 적는다
_DEGREES = {QUANTITY: ("많", "적"), MONEY: ("많", "적"), DURATION: ("길", "짧"), TIME: ("늦", "이르")}
_RISES = ("오르", "내리")
_ENDED = {"길": "김", "이르": "이름", "크": "큼", "오르": "오름", "내리": "내림"}  # 다른 줄기는 "음"을 붙여 문장을 끝낸다
FLIPPED = {"lt": "gt", "le": "ge", "gt": "lt", "ge": "le", "eq": "eq", "ne": "ne"}
OPPOSITE = {"lt": "ge", "le": "gt", "gt": "le", "ge": "lt", "eq": "ne", "ne": "eq"}
# 문장의 끝 → (뒤의 말을 꾸밀 때, 다음 문장과 이을 때). "오름" → "오른 구간", "오르고 …"
_ENDINGS = (
    ("오름", "오른", "오르고"), ("내림", "내린", "내리고"), ("높음", "높은", "높고"), ("낮음", "낮은", "낮고"), ("많음", "많은", "많고"),
    ("적음", "적은", "적고"), ("큼", "큰", "크고"), ("작음", "작은", "작고"), ("김", "긴", "길고"), ("짧음", "짧은", "짧고"),
    ("늦음", "늦은", "늦고"), ("이름", "이른", "이르고"), ("같음", "같은", "같고"), ("다름", "다른", "다르고"),
    ("지남", "지난", "지나고"), ("넘어섬", "넘어선", "넘어서고"), ("내려감", "내려간", "내려가고"),
    ("맞지 않음", "맞지 않는", "맞지 않고"), ("않음", "않은", "않고"), ("있음", "있는", "있고"), ("었음", "었던", "었고"),
    ("맞음", "맞는", "맞고"), ("아님", "아닌", "아니고"), ("임", "인", "이고"), ("", "인", "이고"),
)


def bend(sentence: Parts, how: OneOf["꾸밈", "이음"]) -> Parts:
    """ "~함"으로 끝나는 문장을 뒤의 말에 맞게 바꾼다."""
    last = sentence[-1]
    if not isinstance(last, str):
        return join(sentence, "인" if how == "꾸밈" else "이고")
    end, before_noun, link = next(e for e in _ENDINGS if last.endswith(e[0]))
    return join(sentence[:-1], last.removesuffix(end) + (before_noun if how == "꾸밈" else link))


class Phrases(Nouns):
    _only_text = False  # 카드가 아닌 글로 읽는 중인지. 카드에는 0% 도 눌러서 고칠 수 있게 남긴다

    def label(self, value: Value, node: Expr) -> str:
        """그림에 이름을 안 붙였을 때 보여 줄 이름. 변수를 그렸으면 그 변수의 이름이다."""
        if isinstance(node, Name) and value.op != "field":
            return node.name
        return show(self.told(value) if value.type == BOOL else said(self.noun(value)))

    def told(self, value: Value, *, above: bool = False) -> str:
        """조건 하나를 고칠 자리 없이 글로만. 0% 와 견준 것은 "전날보다 오름"이라고 줄여 읽는다."""
        self._only_text = True
        text = said(self.sentence(value, above=above))
        self._only_text = False
        return text

    def sentence(self, value: Value, *, negated: bool = False, above: bool = False) -> Parts:
        """조건 하나를 "~함"으로 끝나는 문장으로 읽는다. above 는 within 안의 조건을 바로 위의 카드에 따로 적었는지."""
        self._depth += 1
        parts = self._sentence(value, negated, above) if self._depth <= DEEP else []
        self._depth -= 1
        return parts or [f"{josa(self._as_written(value), '이/가')} {'맞지 않음' if negated else '맞음'}"]

    def _sentence(self, value: Value, negated: bool, above: bool) -> Parts:
        op, args = value.op, value.args
        if value.const is not None:
            return ["언제나 맞음" if value.const != negated else "언제나 맞지 않음"]
        if op == "not":
            return self.sentence(args[0], negated=not negated, above=above)
        if op in FLIPPED:
            return self._comparison(op, *args, negated)
        if op in CROSSES:
            return self._crossing(op, *args, negated)
        if op == "holding":
            return [f"{josa(self.stock(value.data) or '이 종목', '을/를')} 갖고 있{'지 않음' if negated else '음'}"]
        if op == "within":
            what = ["위 조건이"] if above else join(bend(self.sentence(args[0]), "꾸밈"), " 적이")
            return join(what, " ", self.chip(value.given[0]), " 안에 ", "없었음" if negated else "있었음")
        if op == "between_time":
            start, end = (self.chip(v, kind="time") for v in value.given)
            # 봉 하나만 가리키면 글에서는 시각을 한 번만 말한다. 카드에서는 둘 다 눌러서 고칠 수 있게 남긴다
            if self._only_text and value.data[0] == value.data[1] and not negated:
                return join("시각이 ", start)
            return join("시각이 ", start, "부터 ", end, " 사이", "가 아님" if negated else "")
        if op == "lag":
            when = ["직전 봉에서"] if value.data == 1 else join(self.bars(value.given[0]), " 전에")
            return join(when, " ", self.sentence(args[0], negated=negated))
        if op in ("and", "or"):
            *firsts, last = self._listed(args)
            linked = [bend(s, "이음") for s in firsts]
            if op == "or":
                linked = [join(s[:-1], s[-1].removesuffix("고") + "거나") for s in linked]
            whole = join(*(piece for s in linked for piece in (s, " ")), last)
            return join(bend(whole, "꾸밈"), " 때가 아님") if negated else whole
        return []

    def _listed(self, terms: tuple[Value, ...]) -> list[Parts]:
        """and 나 or 로 이은 조건들. 종목이 같으면 이름은 한 번만 부른다."""
        outer, out = self._said, []
        for term in terms:
            out.append(self.sentence(term))
            self._said = symbol_of(term)
        self._said = outer
        return out

    # ---- 비교 ---------------------------------------------------------------

    def _comparison(self, op: str, a: Value, b: Value, negated: bool) -> Parts:
        if turned(a, b):
            op, a, b = FLIPPED[op], b, a
        if negated and op in ("eq", "ne"):
            op, negated = OPPOSITE[op], False
        if b.type == RATIO and b.const is not None and op not in ("eq", "ne") and (change := self._change(a)):
            if b.const:
                return self._changed(op, *change, b, negated)
            if self._only_text:  # 카드에 "[0%] 넘게 내림"이라고 쓰면, 0 을 3 으로 고쳤을 때 뜻이 거꾸로 된다
                return _unchanged(OPPOSITE[op] if negated else op, *change)
        if a.op == "position" and a.data[1] == "held" and b.const is not None:
            op = OPPOSITE[op] if negated else op
            rest = {"ge": " 이상 지남", "gt": " 넘게 지남", "lt": "이 안 지남", "le": "을 넘지 않음", "eq": "이 지남", "ne": "이 아님"}[op]
            return join(josa(self.stock(a.data[0]) or "이 종목", "을/를"), " 산 지 ", self.chip(b), rest)
        if a.type == BOOL:
            whether = [join(bend(s, "꾸밈"), "지") for s in self._listed((a, b))]
            return join(whether[0], "와 ", whether[1], "가 같음" if op == "eq" else "가 다름")
        if a.op == "text" and a.data[1] == "market" and b.const in MARKET_NAMES and op in ("eq", "ne"):
            return [f"{MARKET_NAMES[b.const]} 종목{'임' if op == 'eq' else '이 아님'}"]
        known, counted = symbol_of(a), a.op == "count" and b.const is not None
        subject = tail(self.group(a.args[0]) if counted else self.noun(a), "이/가")
        if times := self._multiple(a, b, known):
            words = {"ge": " 이상", "gt": " 초과", "le": " 이하", "lt": " 미만"}
            if op in words:
                return join(subject, " ", times, words[OPPOSITE[op] if negated else op])
        other = self._window(b, known, same_as=a.data[1]) if self._averages(a, b) else self.noun(b, known)
        if counted:
            other = join(other, "종목")
            if op in ("eq", "ne"):
                return join(subject, " ", other, "임" if op == "eq" else "이 아님")
        if op in ("eq", "ne"):
            return join(subject, " ", tail(other, "과/와"), " 같음" if op == "eq" else " 다름")
        if op in ("ge", "le") and b.const is not None:
            words = (" 이상", " 이하") if not negated else (" 미만", " 초과")
            return join(subject, " ", other, words[op == "le"])
        stem = self._degree(a)[op in ("lt", "le")]
        ending = stem + "지 않음" if negated else stem + "거나 같음" if op in ("ge", "le") else _ended(stem)
        return join(subject, " ", other, "보다 ", ending)

    def _degree(self, value: Value) -> tuple[str, str]:
        """더 클 때와 더 작을 때 쓰는 말. 가격은 높고 낮고, 수량은 많고 적고, 계산한 값은 크고 작다."""
        if value.op == "count":
            return "많", "적"
        if value.op in (*SIGNS, "neg", "abs") and not times_of(value) and not is_change(value):
            return "크", "작"
        return _DEGREES.get(value.type, ("높", "낮"))

    def _averages(self, a: Value, b: Value) -> bool:
        """`volume > sma(volume[1], 20)` 처럼 자기 평균과 견주는지."""
        of = b.args[0] if b.op in ("sma", "ema") else b
        return a.op == of.op == "field" and b is not of and a.data[:2] == of.data[:2]

    def multiple(self, a: Value, b: Value) -> tuple[Value, Value, bool] | None:
        """`a > 평균 * 3` 이면 (몇 배, 평균, a 자신의 평균인지). 배수를 곱한 모양이 아니면 None."""
        found = times_of(b)
        return (*found, self._averages(a, found[1])) if found else None

    def _multiple(self, a: Value, b: Value, known: str | None) -> Parts | None:
        found = self.multiple(a, b)
        if found is None:
            return None
        times, whole, own = found
        noun = self._window(whole, known, same_as=a.data[1]) if own else self.noun(whole, known, rank=9)
        return join(tail(noun, "의/의"), " ", self.chip(times), "배" if times.type == NUMBER else "")

    def _change(self, value: Value) -> tuple[Parts, str, tuple[str, str]] | None:
        """오르내린 비율이면 (주어, 무엇과 견주는지, 더 클 때와 더 작을 때 쓰는 말).

        전날 대비 등락률은 "전날보다 3% 오름"으로, `(a - b) / b` 는 "종가가 시가보다 3% 높음"으로 읽는다.
        """
        if value.op == "index":
            return [josa(MARKET_NAMES[value.data], "이/가") + " "], "전날", _RISES
        if value.op == "field" and value.data[1:] == ("change_from_prev_close_pct", 0):
            name = self._owner(value.data[0], NOBODY).rstrip()
            return [name and josa(name, "이/가") + " "], "전날", _RISES
        if is_change(value):
            now, before = value.args[0].args
            subject = join(tail(self.noun(now), "이/가"), " ")
            return subject, said(self.noun(before, symbol_of(now))), self._degree(now)
        return None

    def _changed(self, op: str, subject: Parts, before: str, stems: tuple[str, str], b: Value, negated: bool) -> Parts:
        up = b.const > 0
        if up == (op in ("lt", "le")):  # "3% 미만"은 "3% 이상 오르지 않음"
            op, negated = OPPOSITE[op], not negated
        stem = stems[not up]
        return join(subject, before, "보다 ", self.chip(b, signed=False), " 이상 " if op in ("ge", "le") else " 넘게 ",
                    stem + "지 않음" if negated else _ended(stem))

    def _crossing(self, op: str, a: Value, b: Value, negated: bool) -> Parts:
        known = symbol_of(a)
        name = self._owner(a.data[0], NOBODY).rstrip() if a.op == "field" and a.data[1:] == ("close", 0) else ""
        subject = tail([name] if name else self.noun(a), "이/가")
        other = self.noun(b, known)
        if op == "crosses_above":
            return join(subject, " ", tail(other, "을/를"), " 넘어서지 않음" if negated else " 넘어섬")
        return join(subject, " ", other, " 아래로 내려가지 않음" if negated else " 아래로 내려감")


def turned(a: Value, b: Value) -> bool:
    """견주는 두 값의 자리를 바꾸어 읽을지. "70,000원이 종가보다 낮음"이 아니라 "종가가 70,000원보다 높음"이라고 읽는다."""
    if a.const is not None:
        return b.const is None
    now = b.op == "field" and b.data[2] == 0
    return now and (a.op in WINDOWS or a.op == "position" or a.op == "field" and a.data[2] > 0)


def _ended(stem: str) -> str:
    """ "높" → "높음", "크" → "큼" """
    return _ENDED.get(stem, stem + "음")


def _unchanged(op: str, subject: Parts, before: str, stems: tuple[str, str]) -> Parts:
    """0% 와 견준 등락률: "코스피가 전날보다 오름". 이상과 이하는 반대쪽이 아니라고 읽는다."""
    up, down = stems
    ending = {"gt": _ended(up), "lt": _ended(down), "ge": down + "지 않음", "le": up + "지 않음"}[op]
    return join(subject, before, "보다 ", ending)
