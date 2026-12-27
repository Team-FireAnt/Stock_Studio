"""공시와 기사를 물은 것에서 종류와 때를 고른다: "공급계약 공시", "18일 뉴스", "공시 몇 건이야?"."""
from __future__ import annotations

import re

from ..alchemy.korean import josa
from . import ask_words as words
from .ask_names import not_a_name
from .ask_question import Asked
from .facts import Block, Facts
from .facts_base import Span
from .facts_papers import Kind
from .names import Names

# 공시의 종류: (문장에 쓰는 이름, 물음의 낱말, 공시 제목의 낱말)
_KINDS: list[tuple[str, str, str]] = [
    ("공급계약", r"공급\s?계약|수주(?!\s?(?:잔[고액]|금액|규모))|계약", r"공급계약"), ("실적", r"실적|영업\s?이익|매출", r"실적|매출액|손익"),
    ("정기 보고서", r"(?:사업|분기|반기|정기)\s?보고서", r"(?:사업|분기|반기)보고서"), ("배당", r"배당", r"배당"),
    ("유상증자", r"유상\s?증자|유증", r"유상증자"), ("무상증자", r"무상\s?증자", r"무상증자"),
    ("자기주식", r"자사주|자기\s?주식", r"자기주식"), ("사채", r"사채|(?<![A-Za-z])(?:CB|BW)", r"사채"),
    ("기업설명회", r"기업\s?설명회|(?<![A-Za-z])(?i:IR)", r"기업설명회"),
    ("지분", r"지분|대주주|임원", r"소유상황|대량보유|최대주주"), ("주주총회", r"주총|주주\s?총회", r"주주총회"),
    ("합병·분할", r"합병|분할|액분", r"합병|분할"),
]
KIND_OF = r"(?<![가-힣A-Za-z0-9])([가-힣A-Za-z]{{2,10}})\s?(?:관련\s?)?(?:{})"


def narrowed(facts: Facts, names: Names, asked: Asked, topic: str) -> tuple[Kind | None, Span | None] | None:
    """공시(filings)나 기사(news)를 종류나 때를 정해서 물었거나 몇 건인지 물었으면 그 종류와 때. 아니면 None."""
    kind, span = kind_in(names, asked.text, topic), days_of(facts, asked)
    return (kind, span) if kind or span or asked.says(r"몇\s?(?:개|건|번)|개수") else None


def days_of(facts: Facts, asked: Asked) -> Span | None:
    """공시나 기사가 나온 때를 말했으면 그때. "18일에 왜 떨어졌어? 그날 뉴스 있어?"의 그날은 시세를 물은 그때다."""
    said = next((when.span for when in asked.whens if when.of == "papers"), None)
    if said or not (asked.why or asked.says(r"그\s?(?:날|때)|당시")):
        return said
    return asked.spans[0] if asked.spans else Span.of(facts.day) if asked.whens else None


def kind_in(names: Names, text: str, topic: str) -> Kind | None:
    """ "공급계약 공시"나 "HBM 뉴스"의 종류. _KINDS 에 없는 낱말이면 제목에 그 낱말이 있는 것을 찾는다."""
    noun = {"filings": "공시|소식", "news": "뉴스|기사|소식"}[topic]
    for name, said, titles in _KINDS:  # "실적이랑 공시"의 실적은 공시의 종류가 아니다
        alone = rf"(?<![랑고과와,]\s)(?:{said})(?!\s?(?:이?랑|하고|[과와,]|(?:관련\s?)?(?:공시|뉴스|기사)))"
        if re.search(rf"(?:{said})\s?(?:관련\s?)?(?:{noun})|{alone}", text):
            return Kind(name, titles if topic == "filings" else said)
    hit = re.search(KIND_OF.format(noun), text)
    if not hit or not_a_name(names, hit[1]):
        return None
    return Kind(f"제목에 {josa(f'‘{hit[1]}’', '이/가')} 있는", re.escape(hit[1]))


def last_filed(facts: Facts, asked: Asked) -> Block | None:
    """실적을 발표하는 날처럼 저장되지 않은 날을 물었을 때 대신 보여 줄, 그 종류의 마지막 공시."""
    if not asked.gaps or not asked.about or "filings" in asked.topics:
        return None
    kinds = [Kind(name, titles) for name, said, titles in _KINDS if asked.says(rf"(?:{said}).*(?:{words.WHICH_DATE})")]
    lines = [line for kind in kinds if (line := facts.last_filed(asked.about[0], kind))]
    return Block("물어본 공시", tuple(lines)) if lines else None
