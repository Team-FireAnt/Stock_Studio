"""AI가 아니다. 정해 둔 규칙으로 답하는 시험용 읽기.

지어낸 시험 기사를 읽을 때만 쓴다. 진짜 기사를 이것으로 읽으면 안 된다.
같은 기사에는 늘 같은 답을 해서 시험 결과가 흔들리지 않는다. 답의 모양은
진짜 AI와 같고, 코드의 확인도 똑같이 거친다.
"""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import product
from typing import Any

from knowledge_graph.kinds import (
    SKIP_COMMENTARY,
    SKIP_PRICE_ONLY,
    STAGE_CANCELLED,
    STAGE_CONFIRMED,
    STAGE_ONGOING,
    STAGE_RUMOR,
)
from knowledge_graph.reading.amounts import find_amounts, is_same_amount
from knowledge_graph.reading.article_reader import ReaderAnswer
from knowledge_graph.reading.questions import (
    ArticleQuestion,
    SameEventQuestion,
)
from knowledge_graph.reading.written_text import split_sentences

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

FIXED_RULE_MODEL = "fixed-rules"


class FixedRuleReader:
    """`companies`와 `themes`는 글에서 찾아볼 이름이다."""

    def __init__(
        self, companies: Sequence[str], themes: Sequence[str] = ()
    ) -> None:
        self._companies = tuple(companies)
        self._themes = tuple(themes)

    @property
    def models(self) -> tuple[str, ...]:
        return (FIXED_RULE_MODEL,)

    def read_article(self, question: ArticleQuestion) -> ReaderAnswer:
        text = question.source_text
        rule = _find_rule(question.title) or _find_rule(text)
        if rule is None:
            is_price_story = _PRICE_WORDS.search(text) is not None
            reason = SKIP_PRICE_ONLY if is_price_story else SKIP_COMMENTARY
            return _create_answer({"skip": reason, "events": []})
        names = _find_names(self._companies, text)
        event = _create_event(question, rule, names)
        if not names:
            event["themes"] = _find_names(self._themes, text)
        return _create_answer({"skip": None, "events": [event]})

    def compare_events(self, question: SameEventQuestion) -> ReaderAnswer:
        """같은 금액이나, 같은 회사와의 해지가 양쪽에 있으면 "예"다."""
        pair = _find_same_amount(question) or self._find_same_end(question)
        if pair is None:
            answer = {"same": "모름"}
            pair = None, None
        else:
            answer = {"same": "예"}
        evidence = {"evidence_new": pair[0], "evidence_known": pair[1]}
        return _create_answer({**answer, **evidence})

    def _find_same_end(
        self, question: SameEventQuestion
    ) -> tuple[str, str] | None:
        """양쪽 글이 모두 해지를 말하고 나온 회사가 겹치는가."""
        new_names = set(_find_names(self._companies, question.new_text))
        known_names = _find_names(self._companies, question.known_text)
        sentences = [
            _find_matching_sentence(_CANCEL_WORDS, text)
            for text in (question.new_text, question.known_text)
        ]
        if not new_names.intersection(known_names) or None in sentences:
            return None
        return sentences[0] or "", sentences[1] or ""


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Rule:
    """제목에 이 말이 있으면 이 종류다."""

    words: re.Pattern[str]
    kind: str | None


_NEW_KIND = {
    "name": "요금·수수료",
    "meaning": "회사가 받는 요금이나 수수료를 바꿈",
    "reason": "맺은 계약도 새 제품도 아님",
}
# 앞에 있는 것부터 견준다
_RULES = (
    _Rule(re.compile(r"임상|품목 허가|판매 허가"), "임상·허가"),
    _Rule(re.compile(r"정부|관세|보조금"), "정책"),
    _Rule(re.compile(r"전쟁|금리|환율|유가|지진"), "세상일"),
    _Rule(re.compile(r"정전|화재|리콜|해킹|중단|장애"), "사고"),
    _Rule(re.compile(r"수수료|요금"), None),
    _Rule(re.compile(r"파업|노사"), "노사"),
    _Rule(re.compile(r"소송|재판|기소|과징금"), "소송·제재"),
    _Rule(re.compile(r"대표이사|승계|사임"), "경영진"),
    _Rule(re.compile(r"공급|수주|계약|협약"), "계약"),
    _Rule(re.compile(r"증설|공장|투자"), "투자·증설"),
    _Rule(re.compile(r"공개|출시|신제품|특허"), "제품·기술"),
    _Rule(re.compile(r"실적|영업이익"), "실적"),
    _Rule(re.compile(r"유상증자|전환사채"), "자금 조달"),
    _Rule(re.compile(r"배당|자사주"), "주주환원"),
    _Rule(re.compile(r"인수|합병|지분"), "인수·지분"),
)
_CANCEL_WORDS = re.compile(r"해지|철회|취소")
_STAGE_WORDS = (
    (_CANCEL_WORDS, STAGE_CANCELLED),
    (re.compile(r"소문|전해졌다"), STAGE_RUMOR),
    (re.compile(r"검토|협상|추진"), STAGE_ONGOING),
)
_PRICE_WORDS = re.compile(r"급등|급락|강세|약세|주가")
_TABLE_AMOUNT = re.compile(r"계약금액\(원\): ([\d,]+)")


def _create_answer(answer: dict[str, Any]) -> ReaderAnswer:
    text = json.dumps(answer, ensure_ascii=False)
    return ReaderAnswer(text, FIXED_RULE_MODEL)


def _find_rule(text: str) -> _Rule | None:
    return next((rule for rule in _RULES if rule.words.search(text)), None)


def _find_names(names: Sequence[str], text: str) -> list[str]:
    """글에 나온 순서대로."""
    places = {name: text.find(name) for name in names if name in text}
    return sorted(places, key=lambda name: places[name])


def _create_event(
    question: ArticleQuestion, rule: _Rule, names: Sequence[str]
) -> dict[str, Any]:
    """첫 회사가 주인공이고, 계약이면 다음 회사가 상대다."""
    text = question.source_text
    has_partner = rule.kind == "계약" and len(names) > 1
    amounts = find_amounts(text) if rule.kind == "계약" else ()
    others = list(names[2:] if has_partner else names[1:])
    return {
        "companies": list(names[:1]),
        "mentioned": others,
        "themes": [],
        "people": [],
        "date": None,
        "what": question.title,
        "kind": rule.kind,
        "new_kind": _NEW_KIND if rule.kind is None else None,
        "stage": _find_stage(question.title),
        "amount": int(amounts[0].value) if amounts else None,
        "currency": amounts[0].currency if amounts else None,
        "counterparty": names[1] if has_partner else None,
        "subject_name": None,
        "unsure": False,
        "evidence": _find_matching_sentence(rule.words, text),
    }


def _find_stage(title: str) -> str:
    for words, stage in _STAGE_WORDS:
        if words.search(title):
            return stage
    return STAGE_CONFIRMED


def _find_matching_sentence(
    words: re.Pattern[str], text: str
) -> str | None:
    """제목보다 본문의 문장을 먼저 고른다."""
    sentences = split_sentences(text)
    for sentence in (*sentences[1:], sentences[0]):
        if words.search(sentence):
            return sentence
    return None


def _find_same_amount(
    question: SameEventQuestion,
) -> tuple[str, str] | None:
    pairs = product(
        split_sentences(question.new_text),
        split_sentences(question.known_text),
    )
    return next((pair for pair in pairs if _has_same_amount(*pair)), None)


def _has_same_amount(first: str, second: str) -> bool:
    others = _find_all_amounts(second)
    return any(
        is_same_amount(amount.value, amount.unit, other.value, other.unit)
        for amount in _find_all_amounts(first)
        for other in others
    )


def _find_all_amounts(text: str) -> tuple:
    """공시의 표에는 숫자 뒤에 "원"이 없어서 붙여서 읽는다."""
    from_table = [f"{match}원" for match in _TABLE_AMOUNT.findall(text)]
    return find_amounts(text) + find_amounts(" ".join(from_table))
