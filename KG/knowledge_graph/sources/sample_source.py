"""지어낸 시험 자료를 받은 것처럼 `원본`의 모양으로 바꾼다.

회사, 테마, 계약, 기사는 모두 `Backend/shared/sample_companies.json`에서
온다. 계약마다 공시의 표를 만든다. 진짜 공시의 표를 베낀 것이 아니다.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from knowledge_graph.moments import (
    find_day,
    find_day_start,
    parse_moment,
)
from knowledge_graph.settings import SAMPLE_FILE
from knowledge_graph.source_rows import (
    Article,
    Disclosure,
    ListedCompany,
    ThemeMember,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SampleData:
    companies: tuple[ListedCompany, ...]
    disclosures: tuple[Disclosure, ...]
    articles: tuple[Article, ...]
    theme_members: tuple[ThemeMember, ...]


def read_sample(path: Path = SAMPLE_FILE) -> SampleData:
    sample = json.loads(path.read_text(encoding="utf-8"))
    revenues = {
        company["code"]: company["yearly_revenue"]
        for company in sample["companies"]
    }
    return SampleData(
        companies=_create_companies(sample["companies"]),
        disclosures=_create_disclosures(sample["contracts"], revenues),
        articles=tuple(_create_article(item) for item in sample["news"]),
        theme_members=_create_theme_members(sample["themes"]),
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_SOURCE = "sample"
_LINK = "https://example.com"
_CONTRACT_TITLE = "단일판매ㆍ공급계약체결"
_TERMINATION_TITLE = "단일판매ㆍ공급계약해지"
_CORRECTION_MARK = "[기재정정]"


def _create_companies(
    companies: Sequence[Mapping[str, Any]],
) -> tuple[ListedCompany, ...]:
    return tuple(
        ListedCompany(
            code=company["code"],
            name=company["name"],
            name_en=company.get("name_en"),
            market=company["market"],
        )
        for company in companies
    )


def _create_disclosures(
    contracts: Sequence[Mapping[str, Any]], revenues: Mapping[str, int]
) -> tuple[Disclosure, ...]:
    disclosures = []
    for contract in contracts:
        disclosures.append(_create_first(contract, revenues))
        if contract["corrected"] is not None:
            disclosures.append(_create_correction(contract, revenues))
        if contract["terminated_at"] is not None:
            disclosures.append(_create_termination(contract))
    return tuple(disclosures)


def _create_first(
    contract: Mapping[str, Any], revenues: Mapping[str, int]
) -> Disclosure:
    return _create_disclosure(
        contract,
        suffix="",
        title=_CONTRACT_TITLE,
        published_at=contract["disclosed_at"],
        fields=_create_contract_fields(contract, revenues),
    )


def _create_correction(
    contract: Mapping[str, Any], revenues: Mapping[str, int]
) -> Disclosure:
    corrected = contract["corrected"]
    changed = {
        **contract,
        "amount": corrected["amount"],
        "ends_on": corrected["ends_on"],
    }
    first_day = str(_find_disclosed_day(contract))
    return _create_disclosure(
        contract,
        suffix="-2",
        title=_CORRECTION_MARK + _CONTRACT_TITLE,
        published_at=corrected["at"],
        fields=(
            ("정정관련 공시서류제출일", first_day),
            *_create_contract_fields(changed, revenues),
        ),
    )


def _create_termination(contract: Mapping[str, Any]) -> Disclosure:
    first_day = str(_find_disclosed_day(contract))
    terminated_on = find_day(parse_moment(contract["terminated_at"]))
    return _create_disclosure(
        contract,
        suffix="-3",
        title=_TERMINATION_TITLE,
        published_at=contract["terminated_at"],
        fields=(
            ("판매ㆍ공급계약 내용", contract["product"]),
            ("해지금액(원)", f"{contract['amount']:,}"),
            ("계약상대방", contract["buyer_text"]),
            ("시작일", contract["starts_on"]),
            ("종료일", contract["ends_on"]),
            ("해지일자", str(terminated_on)),
            ("관련공시", f"{first_day} {_CONTRACT_TITLE}"),
        ),
    )


def _create_disclosure(
    contract: Mapping[str, Any],
    *,
    suffix: str,
    title: str,
    published_at: str,
    fields: tuple[tuple[str, str], ...],
) -> Disclosure:
    disclosure_id = f"{_SOURCE}-{contract['id']}{suffix}"
    moment = parse_moment(published_at)
    return Disclosure(
        id=disclosure_id,
        source=_SOURCE,
        company_code=contract["seller"],
        title=title,
        published_at=moment,
        received_at=moment,
        fields=fields,
        link=f"{_LINK}/disclosures/{disclosure_id}",
        is_live=False,
    )


def _create_contract_fields(
    contract: Mapping[str, Any], revenues: Mapping[str, int]
) -> tuple[tuple[str, str], ...]:
    seller_revenue = revenues[contract["seller"]]
    buyer_revenue = revenues.get(contract["buyer"])
    percent = contract["amount"] / seller_revenue * 100
    return (
        ("판매ㆍ공급계약 내용", contract["product"]),
        ("세부내용", ", ".join(contract["keywords"])),
        ("계약금액(원)", f"{contract['amount']:,}"),
        ("최근 매출액(원)", f"{seller_revenue:,}"),
        ("매출액 대비(%)", f"{percent:.2f}"),
        ("계약상대방", contract["buyer_text"]),
        ("최근 매출액(원)", _format_number(buyer_revenue)),
        ("시작일", contract["starts_on"]),
        ("종료일", contract["ends_on"]),
        ("계약(수주)일자", str(_find_disclosed_day(contract))),
    )


def _format_number(value: int | None) -> str:
    return "-" if value is None else f"{value:,}"


def _find_disclosed_day(contract: Mapping[str, Any]) -> date:
    return find_day(parse_moment(contract["disclosed_at"]))


def _create_article(news: Mapping[str, Any]) -> Article:
    moment = parse_moment(news["at"])
    return Article(
        source=_SOURCE,
        source_id=news["id"],
        published_at=moment,
        received_at=moment,
        title=news["title"],
        summary=news["summary"],
        press=news["press"],
        link=f"{_LINK}/news/{news['id']}",
        codes=tuple(news["codes"]),
        is_live=False,
        body=news["body"],
    )


def _create_theme_members(
    themes: Sequence[Mapping[str, Any]],
) -> tuple[ThemeMember, ...]:
    return tuple(
        ThemeMember(
            day=date.fromisoformat(theme["starts_on"]),
            theme_code=theme["id"],
            theme_name=theme["name"],
            stock=code,
            source=_SOURCE,
            received_at=find_day_start(date.fromisoformat(theme["starts_on"])),
        )
        for theme in themes
        for code in theme["codes"]
    )
