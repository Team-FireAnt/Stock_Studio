"""파급력의 숫자를 HTTP로 받는다(명세 6절) (검증 1, 4).

주가는 지어낸 것이고, 답은 손으로 셈할 수 있다.
"""

from collections.abc import Mapping
from datetime import date

import pytest
from conftest import open_client
from kit import (
    COMPANIES,
    CONTRACT_TITLE,
    OPENED_AT,
    BuildKit,
    create_contract_fields,
)

from knowledge_graph.moments import DAY, HOUR, count_seconds
from knowledge_graph.prices.daily_prices import DailyRow, FixedPrices

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def test_impact_is_compared_with_the_same_market(kit: BuildKit) -> None:
    """코스닥 세 곳이 +10%, 0%, -1%면 시장은 +3%, 주인공은 +7%p다."""
    event = _receive_contract(kit)
    changes = {"990010": 10, "990030": 0, "990060": -1, "990020": 6}
    answer = _ask(kit, _create_rows(_EVENT_DAY, changes), event)
    assert answer["first_day"] == answer["last_day"] == "2026-06-01"
    shown = {item["name"]: item for item in answer["companies"]}
    subject = shown["가상소재"]
    assert subject["id"] == "company:990010"
    assert (subject["change"], subject["market_change"]) == (10, 3)
    assert subject["excess"] == 7
    assert next(iter(shown)) == "가상소재"
    buyer = shown["가상전자"]
    assert (buyer["change"], buyer["market_change"]) == (6, 2)
    assert buyer["excess"] == 4


def test_v4_impact_without_a_price_is_null(kit: BuildKit) -> None:
    """거래가 멈춘 회사는 0이 아니라 모름이고, 나머지는 답한다."""
    event = _receive_contract(kit)
    rows = _create_rows(_EVENT_DAY, {"990010": 10, "990020": None})
    companies = _ask(kit, rows, event)["companies"]
    shown = {item["name"]: item["excess"] for item in companies}
    assert shown["가상소재"] is not None
    assert shown["가상전자"] is None


@pytest.mark.parametrize(
    ("day", "hour"), [(date(2026, 5, 29), 23), (date(2026, 6, 1), 19)]
)
def test_v1_impact_is_unknown_until_the_day_ends(
    kit: BuildKit, day: date, hour: int
) -> None:
    """하루 봉이 아직 없거나, 있어도 그 시각에는 아직 나오지 않았다."""
    event = _receive_contract(kit)
    at = OPENED_AT + (hour - 9) * HOUR
    answer = _ask(kit, _create_rows(day, {}), event, at)
    assert answer["companies"] is None
    assert answer["first_day"] is None


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_EVENT_DAY = date(2026, 6, 1)
_BASE = 10_000


def _receive_contract(kit: BuildKit) -> int:
    """월요일 아침에 990010이 990020과 맺은 계약. 사건의 번호를 돌려준다."""
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
    kit.run()
    return kit.fetch_value("SELECT event_id FROM 지식.events")


def _create_rows(
    day: date, changes: Mapping[str, int | None]
) -> list[DailyRow]:
    """등락률(%)을 정한 하루. None이면 거래가 없던 것이고 나머지는 0이다."""
    rows = []
    for company in COMPANIES:
        change = changes.get(company.code, 0)
        rows.append(
            DailyRow(
                code=company.code,
                day=day,
                close=_BASE + _BASE * (change or 0) // 100,
                prev_close=_BASE,
                volume=0 if change is None else 1,
                traded_value=0,
            )
        )
    return rows


def _ask(
    kit: BuildKit,
    rows: list[DailyRow],
    event: int,
    at: int = OPENED_AT + DAY,
) -> dict:
    kit.clock.set(max(at, OPENED_AT + HOUR))
    address = f"/graph/impact?id=event:{event}&at={count_seconds(at)}"
    with open_client(kit.url, FixedPrices(rows)) as client:
        response = client.get(address)
    assert response.status_code == 200
    return response.json()
