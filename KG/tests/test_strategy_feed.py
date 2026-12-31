"""전략에 주는 것 (검증 8, 15, 27)."""

from collections.abc import Iterable
from dataclasses import replace

import pytest
from busy_day import run_busy_day
from kit import (
    COMPANIES,
    CONTRACT_TITLE,
    OPENED_AT,
    BuildKit,
    create_contract_fields,
)
from scripted_reader import SCRIPTED_MODEL, create_event

from knowledge_graph.api.shapes import create_backtest_notes
from knowledge_graph.building.rebuild import BuildPlan, rebuild_graph
from knowledge_graph.clock import now
from knowledge_graph.graph.coverage import NEWS
from knowledge_graph.graph.graph import Graph
from knowledge_graph.moments import DAY, find_day
from knowledge_graph.parameters import Parameters
from knowledge_graph.prices.daily_prices import create_daily_prices
from knowledge_graph.reading.question_desk import QuestionDesk
from knowledge_graph.reading.stored_answers import StoredAnswerReader
from knowledge_graph.storage.graph_rows import read_graph_rows
from knowledge_graph.strategies.backtest import create_backtest
from knowledge_graph.strategies.changes import (
    Change,
    CoverageChange,
    EventChange,
    EventRemoval,
    RelationChange,
)
from knowledge_graph.strategies.feed import create_state, find_new_changes
from knowledge_graph.strategies.strategy_copy import StrategyCopy

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

TITLE = "가상소재, 새 공장 짓는다"
TEXT = "가상소재가 가상도시에 새 공장을 짓는다고 밝혔다."


def test_v8_event_reaches_strategy_only_after_body(kit: BuildKit) -> None:
    _set_factory_answer(kit)
    copy = _create_copy(kit)
    article = kit.receive_article(TITLE)
    kit.run()
    assert _count_events(kit) == 1
    assert _receive_events(kit, copy) == []
    kit.clock.skip(Parameters().body_timeout_seconds / 2)
    kit.receive_body(article, TEXT)
    kit.run()
    (change,) = _receive_events(kit, copy)
    assert (change.checked_by, change.is_late) == ("body", False)
    assert change.subjects == (kit.find_place("가상소재"),)
    assert change.scores[0].score == 1


def test_v8_live_summary_never_reaches_strategy(kit: BuildKit) -> None:
    """실시간으로 받은 요약은 나중에 백테스트해도 쓰지 않는다."""
    _set_factory_answer(kit)
    copy = _create_copy(kit)
    kit.receive_article(TITLE, summary=TEXT)
    kit.run()
    query = "SELECT checked, checked_by, live FROM 지식.events"
    assert kit.fetch_rows(query) == [(True, "summary", True)]
    assert _receive_events(kit, copy) == []
    backtest = create_backtest(kit.graph, OPENED_AT, now())
    assert _find_events(backtest.changes) == []
    assert create_backtest_notes(backtest) == []


def test_v8_old_summary_is_only_for_backtest(kit: BuildKit) -> None:
    """나중에 한꺼번에 받은 옛 기사는 백테스트에만 쓰고, 썼다고 알린다."""
    _set_factory_answer(kit)
    published_at = OPENED_AT - DAY
    kit.receive_article(
        TITLE, summary=TEXT, published_at=published_at, is_live=False
    )
    graph = _rebuild(kit, is_asking=True)
    backtest = create_backtest(graph, published_at - DAY, OPENED_AT)
    (change,) = _find_events(backtest.changes)
    assert change.checked_by == "summary"
    assert create_backtest_notes(backtest)[-1] == (
        "본문이 아니라 요약으로 확인한 뉴스가 들어 있습니다."
    )
    assert _find_events(create_state(graph, OPENED_AT).changes) == []


def test_v8_unsure_event_is_kept_from_strategy(kit: BuildKit) -> None:
    event = create_event(TEXT, companies=["가상소재"], unsure=True)
    kit.reader.set_events(TITLE, [event])
    copy = _create_copy(kit)
    kit.receive_article(TITLE, TEXT)
    kit.run()
    assert _count_events(kit) == 1
    assert _receive_events(kit, copy) == []


def test_v8_new_kind_waits_for_people(kit: BuildKit) -> None:
    """사람이 확인하지 않은 종류의 사건은 화면에만 보인다."""
    new_kind = {
        "name": "본사 이전",
        "meaning": "본사를 옮긴다",
        "reason": "맞는 종류가 없다",
    }
    event = create_event(TEXT, kind=None, new_kind=new_kind)
    kit.reader.set_events(TITLE, [event])
    copy = _create_copy(kit)
    kit.receive_article(TITLE, TEXT)
    kit.run()
    assert _count_events(kit) == 1
    assert _receive_events(kit, copy) == []


def test_v8_late_check_is_marked(kit: BuildKit) -> None:
    """너무 늦게 확인한 사건은 주문하지 않고 기록만 하게 알린다."""
    _set_factory_answer(kit)
    copy = _create_copy(kit)
    article = kit.receive_article(TITLE)
    kit.run()
    kit.clock.skip(Parameters().body_timeout_seconds + 1)
    kit.receive_body(article, TEXT)
    kit.run()
    (change,) = _receive_events(kit, copy)
    assert change.is_late


def test_v8_removal_is_told_only_for_known_event(kit: BuildKit) -> None:
    """합쳐져 없어진 사건은, 앞에 보낸 것이면 지우라고 알린다."""
    text = "가상소재가 가상전자와 20억 원 규모의 공급 계약을 맺었다."
    event = create_event(text, companies=["가상소재"], amount=2_000_000_000)
    kit.reader.set_events(TITLE, [event])
    kit.reader.set_same("20억 원", "계약금액(원): 2,000,000,000")
    copy = _create_copy(kit)
    kit.receive_article(TITLE, text)
    kit.run()
    (sent,) = _receive_events(kit, copy)
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
    kit.run()
    changes = _receive_events(kit, copy)
    removals = [item for item in changes if isinstance(item, EventRemoval)]
    assert [removal.event for removal in removals] == [sent.event]
    assert [event.checked_by for event in copy.events.values()] == [
        "disclosure"
    ]


def test_v15_backtest_repeats_live_order(kit: BuildKit) -> None:
    """실시간으로 하나씩 받은 것과, 뒤에 백테스트로 받은 것이 같다."""
    copy, received = _create_copy(kit), []
    pictures = {}
    for moment in run_busy_day(kit):
        part = find_new_changes(kit.graph, copy.last_no)
        copy.receive(part)
        received.extend(part.changes)
        pictures[moment] = _take_picture(copy, moment)
    backtest = create_backtest(kit.graph, OPENED_AT, max(pictures))
    assert {type(change) for change in received} == {
        EventChange,
        EventRemoval,
        RelationChange,
    }
    assert list(backtest.changes) == received
    replayed = StrategyCopy()
    replayed.apply(backtest.state)
    for moment, picture in pictures.items():
        later = [item for item in backtest.changes if item.at <= moment]
        replayed.apply(later)
        assert _take_picture(replayed, moment) == picture


def test_v15_rebuilt_graph_repeats_live_order(kit: BuildKit) -> None:
    """`원본`부터 다시 지어도 안 시각과 내용이 그대로다."""
    copy, received = _create_copy(kit), []
    for moment in run_busy_day(kit):
        part = find_new_changes(kit.graph, copy.last_no)
        copy.receive(part)
        received.extend(part.changes)
        last = moment
    graph = _rebuild(kit)
    backtest = create_backtest(graph, OPENED_AT, last)
    assert _hide_numbers(backtest.changes) == _hide_numbers(received)


def test_v15_can_start_from_any_day(kit: BuildKit) -> None:
    """중간부터 시작해도 그날 모습에 바뀐 것을 더하면 같아진다."""
    moments = list(run_busy_day(kit))
    expected = _take_picture(_replay(kit.graph, OPENED_AT, moments), -1)
    for start in moments[:-1]:
        copy = _replay(kit.graph, start, moments)
        assert _take_picture(copy, -1) == expected


def test_v15_unknown_period_is_told(kit: BuildKit) -> None:
    """뉴스가 없던 때는 "모름"이라고 결과에 함께 알린다."""
    first = OPENED_AT - 200 * DAY
    backtest = create_backtest(kit.graph, first, OPENED_AT)
    (period,) = backtest.unknown_periods
    assert (period.data, period.starts_at) == (NEWS, first)
    assert period.ends_at < OPENED_AT
    (note,) = create_backtest_notes(backtest)
    assert note.startswith(str(find_day(first)))
    assert note.endswith("뉴스 자료가 없어 그 조건을 '모름'으로 두었습니다.")
    copy = StrategyCopy()
    copy.apply(backtest.state)
    assert not copy.is_known(NEWS)
    copy.apply(backtest.changes)
    assert copy.is_known(NEWS)


def test_v27_event_dropped_after_body_never_reached_strategy(
    kit: BuildKit,
) -> None:
    """제목에서 만들었다가 본문을 읽고 뗀 사건은 보낸 적이 없다."""
    copy, received = _create_copy(kit), []
    for _ in run_busy_day(kit):
        part = find_new_changes(kit.graph, copy.last_no)
        copy.receive(part)
        received.extend(part.changes)
    dropped = {
        event
        for (event,) in kit.fetch_rows(
            "SELECT event_id FROM 지식.events "
            "WHERE status = 'removed' AND merged_into IS NULL"
        )
    }
    assert len(dropped) == 1
    told = {change.event for change in _find_events(received)}
    assert told.isdisjoint(dropped)


@pytest.mark.parametrize("is_backtest", (True, False))
def test_v8_expired_contract_is_seen_by_end_time(
    kit: BuildKit, is_backtest: bool
) -> None:
    """기간이 끝나는 것은 알리지 않는다. 받는 쪽이 끝나는 시각을 본다."""
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
    kit.run()
    copy = StrategyCopy()
    copy.receive(create_state(kit.graph, now(), is_backtest))
    (relation,) = copy.find_relations(now())
    assert copy.find_relations(relation.ends_at - 1) == [relation]
    assert copy.find_relations(relation.ends_at) == []


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _set_factory_answer(kit: BuildKit) -> None:
    for read_from, evidence in (
        ("title", TITLE),
        ("summary", TEXT),
        ("body", TEXT),
    ):
        event = create_event(evidence, companies=["가상소재"])
        kit.reader.set_events(TITLE, [event], read_from)


def _create_copy(kit: BuildKit) -> StrategyCopy:
    copy = StrategyCopy()
    copy.receive(create_state(kit.graph, now()))
    return copy


def _receive_events(
    kit: BuildKit, copy: StrategyCopy
) -> list[EventChange | EventRemoval]:
    part = find_new_changes(kit.graph, copy.last_no)
    copy.receive(part)
    return _find_events(part.changes)


def _find_events(
    changes: Iterable[Change],
) -> list[EventChange | EventRemoval]:
    return [
        change
        for change in changes
        if isinstance(change, EventChange | EventRemoval)
    ]


def _count_events(kit: BuildKit) -> int:
    return kit.fetch_value("SELECT count(*) FROM 지식.events")


def _take_picture(copy: StrategyCopy, at: int) -> dict[str, object]:
    """복사본에 지금 들어 있는 것 전부."""
    return {
        "relations": dict(copy.relations),
        "live": copy.find_relations(at),
        "events": dict(copy.events),
        "news": copy.is_known(NEWS),
    }


def _replay(graph: Graph, start: int, moments: list[int]) -> StrategyCopy:
    backtest = create_backtest(graph, start, moments[-1])
    copy = StrategyCopy()
    copy.apply(backtest.state)
    copy.apply(backtest.changes)
    return copy


def _rebuild(kit: BuildKit, is_asking: bool = False) -> Graph:
    """받아 둔 답만 쓴다. `is_asking`이면 정해 둔 답을 물어본다."""
    stored = StoredAnswerReader((SCRIPTED_MODEL,))
    reader = kit.reader if is_asking else stored
    desk = QuestionDesk(
        kit.connection, reader, Parameters().reader_give_up_count
    )
    prices = create_daily_prices(())
    rebuild_graph(
        kit.connection, BuildPlan(COMPANIES, (), prices, now()), desk
    )
    graph = Graph()
    graph.load(read_graph_rows(kit.connection))
    return graph


def _hide_numbers(changes: Iterable[Change]) -> list[Change]:
    """다시 지으면 번호가 새로 붙는다. 나온 순서로 바꿔 견준다."""
    order: dict[tuple[str, int], int] = {}
    hidden = []
    for change in changes:
        match change:
            case RelationChange():
                number = order.setdefault(
                    ("relation", change.relation), len(order)
                )
                hidden.append(replace(change, no=0, relation=number))
            case EventChange() | EventRemoval():
                number = order.setdefault(("event", change.event), len(order))
                hidden.append(replace(change, no=0, event=number))
            case CoverageChange():
                hidden.append(replace(change, no=0))
    return hidden
