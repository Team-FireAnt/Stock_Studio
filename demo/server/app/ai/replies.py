"""앞의 물음에 짧게 답한 말을 온전한 문장으로 만든다. "2프로 오르면"만 말해도 "언제 살까요?"의 답으로 읽는다.

앞의 물음은 화면이 그대로 돌려준 것이다(types.ts 의 AiStrategyRequest.asked). 서버는 앞의 대화를 기억하지 않는다.
"""
from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from os.path import commonprefix
from typing import Any

from ..alchemy.korean import josa

_NTH = re.compile(r"(?:맨\s?)?(?:(첫|두|둘|세|셋|네|넷)\s?(?:번째|째)|([1-4])\s?번(?:째)?|(마지막))(?:\s?(?:거|것|걸|꺼|선택|보기|조건))?(?:으로|로|이|가|만)?요?"
                  r"(?:\s?(?:해|할|하자|부탁|바꿔|가자|좋)[가-힣 ]*)?")
_YES = re.compile(r"(?:응|어|네|넵|예|그래|좋아|ㅇㅇ|ㅇㅋ|오케이|맞아|그렇게)요?(?:[ ,]*(?:그렇게 |바꿔 ?|해 ?)*(?:줘|주세요)요?)?")
_ALL = re.compile(r"(?:(?:둘|셋|넷)\s?다|모두|전부)(?:\s?(?:다|요|바꿔|해)[가-힣 ]*)?")
_END = re.compile(r"(?:(?:으로|로)?(?:해|하|바꿔|바꾸)?(?:주기|기|줘요?|주세요|자)|으로|로|만|요|은|는|이|가|을|를)$")
_SIZED = re.compile(r"(?:\d|[한두세네섯곱덟홉열])\s?주(?!간)|어치")
# 보기의 말을 다른 말로 갈아 끼워도 되는 물음
_OPEN = ("when", "also", "sell", "amount", "count", "surge", "jump", "max_slip", "alert", "stock")
_ASKED_OF = re.compile(r"(?:차트에 열려 있는 )?(.+?)(?:은|는) (?:언제|산 가격보다)")
# 보기는 카드의 문장이라서 이렇게 부르는 말이 그 안에 없다
_ALSO_CALLED = {"익절": r"산 가격보다 \S+ 오르면", "손절": r"산 가격보다 \S+ 내리면", "보유시간": r"산 지 \S+",
                "수량": r"\d주(?:씩)? 매수", "주식수": r"\d주(?:씩)? 매수", "금액": r"원어치",
                "추": r"더하기|따로", "새로": r"^새 전략", "새로써": r"^새 전략"}
_VALUE = re.compile(r"(-?(?:[\d.]+|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s?)(%|프로|퍼센트|배|주|종목|개|만\s?원(?:어치)?)(?:까지)?(?:\s?(?:이상|정도|쯤|만|으로|로))?요?")
_UNIT = {"프로": "%", "퍼센트": "%", "개": "종목"}
LATER = ("amount", "count", "surge", "jump", "max_slip", "if_unfilled", "title")  # 하나를 답한 뒤에도 남는 물음

type Questions = Sequence[dict[str, Any]]


def chosen(said: str, asked: Questions) -> tuple[dict[str, Any], str, str] | None:
    """보기의 글자를 그대로 말했거나 "두 번째 걸로"처럼 고른 것: (물음, 보기, 보낼 문장)."""
    said = said.strip(" .!~")
    if not asked or not said:
        return None
    for same in (_squeezed, _bare, _stem):  # 글자가 똑같은 것이 먼저다. "삼성전기"의 "기"를 끝말로 떼면 "삼성전자"와 같아진다
        for question in asked:
            for option in question["options"]:
                if same(option["label"]) == same(said):
                    return question, option["label"], option["message"]
    options = asked[0]["options"]
    at = len(options)
    if nth := _NTH.fullmatch(said):
        at = ("첫두둘세셋네넷".index(nth[1]) + 1) // 2 if nth[1] else int(nth[2]) - 1 if nth[2] else len(options) - 1
    elif _YES.fullmatch(said) and len(options) == 1:
        at = 0
    elif _ALL.fullmatch(said) and asked[0]["id"] == "which":
        return asked[0], said, "\n".join(option["message"] for option in options)
    return (asked[0], options[at]["label"], options[at]["message"]) if at < len(options) else None


def filled(said: str, asked: Questions, called: str = "", does: frozenset[str] = frozenset()) -> Iterator[tuple[dict[str, Any], str]]:
    """보기가 있던 자리에 이 말을 넣은 문장들. called 는 이 말에서 부른 종목의 이름이다."""
    said, value = said.strip(" .!~"), _value(said)
    for question in asked:
        if value and question["id"] in _OPEN and value[0][0] != "-" and not _takes(question, value):
            continue
        options, whose = question["options"], _ASKED_OF.match(question["text"])
        first, label = options[0]["message"], options[0]["label"].removesuffix("까지")
        done = {"when": "사기", "also": "사기", "sell": "팔기"}.get(question["id"])
        if done and does:  # "5% 오르면 3주 사 줘". 물어본 종목의 일이다
            if whose and not called:
                yield question, f"{'추가로 ' if question['id'] == 'also' and done in does else ''}{josa(whose[1], '은/는')} {said}"
        elif question["id"] == "then":
            yield question, f"{commonprefix([o['message'] for o in options]).rstrip()} {said}"
        elif question["id"] in _OPEN and label in first and (question["id"] != "stock" or called):
            whole = first.replace(label, called if question["id"] == "stock" else value[0] if value else said, 1)
            if question["id"] in ("when", "also") and _SIZED.search(said):
                whole = re.sub(r" \S+ 사 줘$", " 사 줘", whole)
            yield question, whole
        elif question["id"] in ("which", "how", "rewrite", "if_unfilled"):  # "익절만", "기아"
            meant = [o["message"] for o in options if _means(said, called, o["label"])]
            if 0 < len(meant) < len(options) and (len(meant) == 1 or question["id"] == "which"):
                yield question, "\n".join(meant)


def _means(said: str, called: str, label: str) -> bool:
    """이 보기를 부른 말인지. "손절"은 "산 가격보다 1% 내리면 모두 매도"를 부르는 말이다."""
    word, name = _stem(said), _squeezed(called)
    if kind := _ALSO_CALLED.get(word.removeprefix(name)):
        return name in _squeezed(label) and re.search(kind, label) is not None
    return any(w and w in _squeezed(label) for w in (word, name))


def takes_first(said: str, asked: Questions, called: str) -> bool:
    """이 말을 홀로 읽으면 다른 종목의 일이 되는지. "카카오는 언제 살까요?"에 "5% 오르면 사 줘"라고만 답하면 카카오의 일이다."""
    value = _value(said)
    return not called and any(q["id"] in ("when", "also", "sell") and _ASKED_OF.match(q["text"]) or _takes(q, value) for q in asked)


def sized(said: str) -> bool:
    """사는 양을 말했는지: "3% 오르면 20주"."""
    return _SIZED.search(said) is not None


def _value(text: str) -> tuple[str, str] | None:
    """값만 말했으면 (값, 단위): "7주로", "두 배", "0.5%까지"."""
    found = _VALUE.fullmatch(text.strip(" .!~"))
    unit = found and _UNIT.get(found[2], found[2][0])
    return found and (found[1] + found[2], unit + "까지" if unit == "%" and "까지" in found[0] else unit)


def _takes(question: dict[str, Any], value: tuple[str, str] | None) -> bool:
    """같은 단위의 값을 보기로 내는 물음인지. "7주"는 "얼마나 살까요? 10주"의 답이다."""
    return value is not None and any((mine := _value(o["label"])) and mine[1].startswith(value[1]) for o in question["options"])


def _squeezed(text: str) -> str:
    return re.sub(r"[\s“”‘’\"'.,]", "", text)


def _bare(text: str) -> str:
    """대답할 때 붙이는 끝말만 뗀 말: "삼성전기요", "삼성전자예요"."""
    return re.sub(r"(?:이에요|예요|이요|요)$", "", _squeezed(text))


def _stem(text: str) -> str:
    """조사와 끝말을 뗀 말: "알려만 주기"와 "알려만 줘"는 같은 말이다."""
    text, before = _squeezed(text).removeprefix("그냥").replace("알림", "알려"), ""
    while text != before:
        before, text = text, _END.sub("", text) or text
    return text
