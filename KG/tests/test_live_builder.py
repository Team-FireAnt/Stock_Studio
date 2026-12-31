"""새로 받은 것을 실시간으로 넣는 순서 (검증 2, 5, 8, 9, 25, 27)."""

from kit import (
    CONTRACT_TITLE,
    BuildKit,
    create_contract_fields,
)
from scripted_reader import create_event


def test_disclosure_becomes_event_and_relation(kit: BuildKit) -> None:
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
    kit.run()
    rows = kit.fetch_rows(
        "SELECT checked_by, amount FROM 지식.events ORDER BY seq"
    )
    assert rows == [("disclosure", 2_000_000_000)]
    assert kit.fetch_value("SELECT count(*) FROM 지식.relations") == 1


def test_article_joins_event_of_same_amount(kit: BuildKit) -> None:
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
    title = "가상소재, 가상전자에 부품 공급"
    text = "가상소재는 가상전자와 20억 원 규모의 공급 계약을 맺었다고 밝혔다."
    event = create_event(text, companies=["가상소재"], amount=2_000_000_000)
    kit.reader.set_events(title, [event])
    kit.reader.set_same("20억 원 규모", "계약금액(원): 2,000,000,000")
    kit.receive_article(title, text)
    kit.run()
    rows = kit.fetch_rows(
        "SELECT event_id, article_id, disclosure_id FROM 지식.event_sources"
    )
    assert len({row[0] for row in rows}) == 1
    assert len(rows) == 2
