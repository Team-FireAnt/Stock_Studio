"""모름과 없음을 가른다 (검증 4, 9, 25)."""

from datetime import date

import numpy as np
from kit import (
    CONTRACT_TITLE,
    COVERED_FROM,
    OPENED_AT,
    SOURCE,
    BuildKit,
    create_contract_fields,
)
from scripted_reader import create_event

from knowledge_graph.building.coverage_builder import (
    CoverageStart,
    close_coverage,
    open_coverage,
)
from knowledge_graph.clock import now
from knowledge_graph.graph.coverage import NEWS
from knowledge_graph.graph.edges import (
    COMPANY,
    ISSUE_EDGE,
    SUBJECT_EDGE,
    Node,
)
from knowledge_graph.graph.relation_lookup import (
    find_customers,
    find_suppliers,
    find_supply_history,
    find_supply_rows,
    find_theme_members,
)
from knowledge_graph.graph.surroundings import find_surroundings
from knowledge_graph.kinds import CO_MOVEMENT, OWNERSHIP, SUPPLY, THEME
from knowledge_graph.moments import DAY, HOUR, SECOND
from knowledge_graph.parameters import Parameters
from knowledge_graph.prices.market_moves import MarketMoves
from knowledge_graph.scores.attention import find_usual_ratio
from knowledge_graph.scores.impact import calculate_impact, find_impact_period
from knowledge_graph.sources.collector_runner import SourceStatus
from knowledge_graph.strategies.feed import create_state
from knowledge_graph.strategies.strategy_copy import StrategyCopy

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

LAG_SECONDS = Parameters().news_lag_unknown_seconds


def test_v4_before_coverage_is_unknown_and_after_is_none(
    kit: BuildKit,
) -> None:
    graph, company = kit.graph, kit.find_place("가상소재")
    for find in (find_suppliers, find_customers, find_supply_rows):
        assert find(graph, company, COVERED_FROM - 1) is None
        assert find(graph, company, COVERED_FROM) == []
    history = find_supply_history(
        graph, company, COVERED_FROM - DAY, COVERED_FROM + DAY
    )
    found = [(item.suppliers, item.customers) for item in history]
    assert found == [(None, None), ((), ())]


def test_v4_company_not_in_list_is_unknown(kit: BuildKit) -> None:
    assert find_suppliers(kit.graph, None, OPENED_AT) is None
    assert find_supply_rows(kit.graph, None, OPENED_AT) is None


def test_v4_each_relation_kind_has_its_own_period(kit: BuildKit) -> None:
    """지분과 주가는 받은 적이 없고, 공시와 테마는 받고 있다."""
    center = Node(COMPANY, kit.find_place("가상소재"))
    found = find_surroundings(kit.graph, center, OPENED_AT)
    assert (found.count(SUPPLY), found.count(THEME)) == (0, 0)
    assert found.count(OWNERSHIP) is None
    assert found.count(CO_MOVEMENT) is None


def test_v4_theme_members_before_first_list_are_unknown(
    kit: BuildKit,
) -> None:
    assert find_theme_members(kit.graph, 0, COVERED_FROM - 1) is None


def test_v4_ratio_is_unknown_until_usual_period_passes(kit: BuildKit) -> None:
    """60일을 받기 전에는 0배가 아니라 모름이다."""
    company = kit.find_place("가상소재")
    first_known = COVERED_FROM + Parameters().attention_usual_days * DAY
    assert find_usual_ratio(kit.graph, company, first_known - 1) is None
    assert find_usual_ratio(kit.graph, company, first_known) == 0


def test_v9_waiting_news_turns_into_unknown(kit: BuildKit) -> None:
    """처리가 밀리는 동안에는 "소식 없음"이라고 하지 않는다."""
    arrived_at = now()
    kit.receive_article("가상소재, 새 공장 짓는다", "본문도 와 있다.")
    kit.run()
    assert kit.graph.coverage.is_known(NEWS, now())
    kit.clock.skip(LAG_SECONDS + 1)
    kit.run()
    assert not kit.graph.coverage.is_known(NEWS, now())
    assert not kit.graph.coverage.is_known(NEWS, arrived_at + SECOND)
    assert find_usual_ratio(kit.graph, 0, now()) is None
    copy = StrategyCopy()
    copy.receive(create_state(kit.graph, now()))
    assert not copy.is_known(NEWS)


def test_v9_known_again_after_catching_up(kit: BuildKit) -> None:
    title, body = "가상소재, 새 공장 짓는다", "가상소재가 새 공장을 짓는다."
    kit.receive_article(title, body)
    kit.clock.skip(LAG_SECONDS + 1)
    kit.run()
    assert not kit.graph.coverage.is_known(NEWS, now())
    event = create_event(body, companies=["가상소재"], kind="투자·증설")
    kit.reader.set_events(title, [event])
    kit.clock.skip(Parameters().reader_wait_seconds + 1)
    kit.run()
    assert kit.graph.coverage.is_known(NEWS, now())
    assert kit.fetch_value("SELECT count(*) FROM 지식.events") == 1


def test_v25_time_without_collecting_is_unknown(kit: BuildKit) -> None:
    """끊긴 것을 나중에 알아도, 그때로 물으면 "모름"이다."""
    closed_at = now()
    kit.clock.skip(3_600)
    start = CoverageStart(NEWS, SOURCE, now())
    with kit.workspace.open_batch(now()) as batch:
        close_coverage(kit.workspace, batch, start, closed_at, now())
    kit.clock.skip(3_600)
    opened_at = now()
    with kit.workspace.open_batch(opened_at) as batch:
        start = CoverageStart(NEWS, SOURCE, opened_at)
        open_coverage(kit.workspace, batch, start, opened_at)
    coverage = kit.graph.coverage
    assert coverage.is_known(NEWS, closed_at - 1)
    assert not coverage.is_known(NEWS, closed_at)
    assert not coverage.is_known(NEWS, opened_at - 1)
    assert coverage.is_known(NEWS, opened_at)


def test_v25_event_edges_are_unknown_while_cut_off(kit: BuildKit) -> None:
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
    kit.run()
    center = Node(COMPANY, kit.find_place("가상소재"))
    kit.clock.skip(60)
    before = find_surroundings(kit.graph, center, now())
    closed_at = now()
    kit.clock.skip(60)
    with kit.workspace.open_batch(now()) as batch:
        start = CoverageStart(NEWS, SOURCE, now())
        close_coverage(kit.workspace, batch, start, closed_at, now())
    after = find_surroundings(kit.graph, center, now())
    assert (before.count(ISSUE_EDGE), before.count(SUBJECT_EDGE)) == (0, 1)
    assert after.count(SUBJECT_EDGE) is None
    assert len(after.edges[SUBJECT_EDGE]) == 1


def test_v25_silent_source_is_closed_at_its_last_answer(
    kit: BuildKit,
) -> None:
    """수집기가 답하지 않으면 마지막으로 답한 때부터 "모름"이다."""
    last_good_at = now()
    silence = Parameters().source_silence_seconds
    kit.run([SourceStatus(SOURCE, (NEWS,), last_good_at)])
    assert kit.graph.coverage.is_known(NEWS, now())
    kit.clock.skip(silence + 5)
    kit.run([SourceStatus(SOURCE, (NEWS,), last_good_at)])
    assert not kit.graph.coverage.is_known(NEWS, last_good_at + SECOND)
    kit.clock.skip(60)
    kit.run([SourceStatus(SOURCE, (NEWS,), now())])
    assert kit.graph.coverage.is_known(NEWS, now())


def test_v4_impact_without_daily_row_is_unknown() -> None:
    """거래되지 않아 값이 없는 날이 끼면 0%가 아니라 모름이다."""
    moves = _create_moves([[1.0, 1.0], [2.0, np.nan]])
    period = find_impact_period(moves, OPENED_AT, 2, OPENED_AT + 3 * DAY, 20)
    assert calculate_impact(moves, 0, period) is not None
    assert calculate_impact(moves, 1, period) is None


def test_v4_impact_before_day_ends_is_unknown() -> None:
    moves = _create_moves([[1.0, 1.0], [2.0, 1.0]])
    evening = OPENED_AT + 11 * HOUR
    assert find_impact_period(moves, OPENED_AT, 1, evening - 1, 20) is None
    assert find_impact_period(moves, OPENED_AT, 1, evening, 20) is not None


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _create_moves(changes: list[list[float]]) -> MarketMoves:
    values = np.array(changes)
    return MarketMoves(
        days=(date(2026, 6, 1), date(2026, 6, 2)),
        changes=values,
        excess=values - np.nanmean(values, axis=1, keepdims=True),
        traded_values=np.ones(values.shape),
    )
