"""같은 일은 한 사건으로, 이어지는 일은 이슈로 묶는다 (검증 7, 21, 22)."""

import pytest
from kit import CONTRACT_TITLE, BuildKit, create_contract_fields
from scripted_reader import create_event

from knowledge_graph.clock import now
from knowledge_graph.graph.event_edges import (
    find_event_issues,
    find_issue_events,
)
from knowledge_graph.reading.amounts import (
    WrittenAmount,
    find_amounts,
    is_same_amount,
)
from knowledge_graph.reading.questions import SameEventQuestion

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

EVERY_TEXT = ""


def test_v7_contracts_of_other_amounts_stay_apart(kit: BuildKit) -> None:
    """AI가 무엇이든 같다고 해도, 금액이 다르면 묻지도 않는다."""
    kit.reader.set_same(EVERY_TEXT, EVERY_TEXT)
    for amount in ("2,000,000,000", "3,000,000,000"):
        kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields(amount))
        kit.run()
    text = "가상소재가 가상전자와 50억 원 규모의 공급 계약을 맺었다."
    _receive_supply_article(kit, "가상소재, 부품 공급 계약", text, 50)
    assert _count_active_events(kit) == 3
    assert _find_same_event_questions(kit) == []


def test_v7_other_counterparty_stays_apart(kit: BuildKit) -> None:
    kit.reader.set_same(EVERY_TEXT, EVERY_TEXT)
    for buyer in ("가상전자", "가상항공"):
        fields = create_contract_fields("2,000,000,000", buyer)
        kit.receive_disclosure(CONTRACT_TITLE, fields)
        kit.run()
    assert _count_active_events(kit) == 2
    assert _find_same_event_questions(kit) == []


def test_v7_same_amount_needs_yes_from_reader(kit: BuildKit) -> None:
    """금액이 같아도 AI가 근거를 대지 않으면 묶지 않는다."""
    kit.receive_disclosure(
        CONTRACT_TITLE, create_contract_fields("2,000,000,000")
    )
    kit.run()
    text = "가상소재가 부품을 20억 원에 납품하기로 했다."
    _receive_supply_article(kit, "가상소재, 부품 납품", text, 2)
    assert _count_active_events(kit) == 2
    assert len(_find_same_event_questions(kit)) == 1


def test_v21_war_articles_join_and_lead_to_next_event(kit: BuildKit) -> None:
    """회사가 하나도 없는 세상일도 한 사건으로 묶고 이슈로 잇는다."""
    texts = (
        "가상만에서 가상 전쟁이 시작됐다고 두 나라가 발표했다.",
        "두 나라의 가상 전쟁이 시작되면서 뱃길이 막혔다.",
        "가상 전쟁을 멈추기로 두 나라가 합의했다.",
    )
    kit.reader.set_same("전쟁이 시작됐다고", "전쟁이 시작되면서")
    for number, text in enumerate(texts):
        title = f"가상 전쟁 소식 {number}"
        event = create_event(text, kind="세상일", subject_name="가상 전쟁")
        kit.reader.set_events(title, [event])
        kit.receive_article(title, text)
        kit.run()
        kit.clock.skip(600)
    rows = kit.fetch_rows(
        "SELECT event_id, count(*) FROM 지식.event_sources "
        "GROUP BY event_id ORDER BY event_id"
    )
    assert [count for _, count in rows] == [2, 1]
    start, ceasefire = (event for event, _ in rows)
    (issue,) = find_event_issues(kit.graph, start, now())
    assert find_issue_events(kit.graph, issue, now()) == [start, ceasefire]
    assert kit.fetch_value("SELECT count(*) FROM 지식.event_links") == 0


def test_v21_other_war_is_not_joined(kit: BuildKit) -> None:
    """종류만 같고 이름이 다르면 사건으로도 이슈로도 잇지 않는다."""
    texts = {
        "가상 전쟁": "가상만에서 가상 전쟁이 시작됐다고 두 나라가 밝혔다.",
        "다른 전쟁": "먼 바다 건너 다른 전쟁은 석 달째 이어지고 있다.",
    }
    for name, text in texts.items():
        event = create_event(text, kind="세상일", subject_name=name)
        kit.reader.set_events(name, [event])
        kit.receive_article(name, text)
        kit.run()
    assert _count_active_events(kit) == 2
    assert kit.fetch_value("SELECT count(*) FROM 지식.issues") == 0


def test_v21_other_theme_is_another_event(kit: BuildKit) -> None:
    """테마가 둘 다 적혀 있는데 다르면 AI에게 묻지 않는다."""
    kit.reader.set_same(EVERY_TEXT, EVERY_TEXT)
    _create_themes(kit, ("가상배터리", "가상조선"))
    for theme in ("가상배터리", "가상조선"):
        text = f"정부가 {theme} 업종에 관세를 매긴다."
        event = create_event(text, kind="정책", themes=[theme])
        kit.reader.set_events(text, [event])
        kit.receive_article(text, text)
        kit.run()
    assert _count_active_events(kit) == 2
    assert _find_same_event_questions(kit) == []


def test_v22_disclosure_and_rounded_article_join(kit: BuildKit) -> None:
    amount = "201,812,345,678"
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields(amount))
    kit.run()
    text = "가상소재가 가상전자와 2,018억 원 규모의 공급 계약을 맺었다."
    kit.reader.set_same("2,018억 원", f"계약금액(원): {amount}")
    _receive_supply_article(kit, "가상소재, 대형 공급", text, 2_018)
    assert _count_active_events(kit) == 1
    assert kit.fetch_value("SELECT count(*) FROM 지식.event_sources") == 2
    amounts = kit.fetch_rows(
        "SELECT amount FROM 지식.events ORDER BY seq DESC LIMIT 1"
    )
    assert amounts == [(201_812_345_678,)]


def test_v22_far_amounts_stay_apart(kit: BuildKit) -> None:
    kit.reader.set_same(EVERY_TEXT, EVERY_TEXT)
    for number, (text, amount) in enumerate(
        (
            ("가상소재가 21조 원 규모의 계약을 맺었다.", 210_000),
            ("가상소재가 9조 3천억 원 규모의 계약을 맺었다.", 93_000),
        )
    ):
        _receive_supply_article(kit, f"가상소재 소식 {number}", text, amount)
    assert _count_active_events(kit) == 2
    assert _find_same_event_questions(kit) == []


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ("201,812,345,678원", "2,018억 원", True),
        ("201,892,345,678원", "2,018억 원", True),
        ("201,892,345,678원", "2,019억 원", True),
        ("201,892,345,678원", "2,020억 원", False),
        ("21조", "9조 3천억", False),
        ("9조 3천억", "9조 3,120억 원", True),
        ("30억 원", "3,000,000,000원", True),
        ("30억 원", "31억 원", False),
    ],
)
def test_v22_compares_up_to_rougher_digit(
    first: str, second: str, expected: bool
) -> None:
    one, other = _read_amount(first), _read_amount(second)
    for left, right in ((one, other), (other, one)):
        is_same = is_same_amount(
            left.value, left.unit, right.value, right.unit
        )
        assert is_same is expected


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _receive_supply_article(
    kit: BuildKit, title: str, text: str, hundred_millions: int
) -> None:
    """`hundred_millions`는 억 원이다."""
    event = create_event(
        text,
        companies=["가상소재"],
        amount=hundred_millions * 100_000_000,
        currency="KRW",
    )
    kit.reader.set_events(title, [event])
    kit.receive_article(title, text)
    kit.run()


def _create_themes(kit: BuildKit, names: tuple[str, ...]) -> None:
    with kit.workspace.open_batch(now()) as batch:
        for number, name in enumerate(names):
            batch.create(
                "themes",
                {
                    "code": f"T{number}",
                    "name": name,
                    "source": "sample",
                    "starts_at": now(),
                },
            )


def _count_active_events(kit: BuildKit) -> int:
    return kit.fetch_value(
        "SELECT count(*) FROM ("
        "  SELECT DISTINCT ON (event_id) status FROM 지식.events"
        "  ORDER BY event_id, seq DESC"
        ") AS latest WHERE status = 'active'"
    )


def _find_same_event_questions(kit: BuildKit) -> list[SameEventQuestion]:
    return [
        question
        for question in kit.reader.asked
        if isinstance(question, SameEventQuestion)
    ]


def _read_amount(text: str) -> WrittenAmount:
    (amount,) = find_amounts(text)
    return amount
