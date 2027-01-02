"""이겨야 할 상대와 겨루기(명세 8.3). 답을 손으로 셀 수 있다 (검증 1, 11)."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date

import numpy as np
import pytest
from busy_day import run_busy_day
from kit import CONTRACT_TITLE, BuildKit, create_contract_fields
from made_graph import MadeLine
from made_study import (
    FIRST_LINE,
    MadeEvent,
    create_made_closes,
    create_materials,
    parse_moves,
)

from knowledge_graph.disclosures.supply_contract import ContractTerms
from knowledge_graph.graph.graph import Graph
from knowledge_graph.kinds import (
    KIND_CHECKING,
    KIND_FAILED,
    OWNERSHIP,
    SUPPLY,
    THEME,
)
from knowledge_graph.measuring.contest import (
    EQUAL,
    OURS,
    RANDOM,
    ContestResult,
    count_hits,
)
from knowledge_graph.measuring.contest_runner import (
    compete,
    create_value_graph,
    list_events,
    pick_all,
)
from knowledge_graph.measuring.materials import Materials
from knowledge_graph.measuring.periods import MOCK_EXAM, Period
from knowledge_graph.measuring.supply_scale import (
    SupplyLine,
    create_scale_graph,
    read_supply_lines,
)
from knowledge_graph.measuring.value_trials import choose_value
from knowledge_graph.moments import HOUR, find_day_start
from knowledge_graph.parameters import Parameters
from knowledge_graph.storage.graph_rows import read_graph_rows
from knowledge_graph.trading_calendar import find_day_close

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

DAYS = (date(2026, 6, 1), date(2026, 6, 2), date(2026, 6, 3), date(2026, 6, 4))
PERIOD = Period(MOCK_EXAM, DAYS[0], DAYS[-1])
# 회사 0이 1, 2와 거래하고 3과 테마가 같다. 4~7은 아무 사이도 아니다.
LINES = (
    MadeLine(SUPPLY, 0, 1, 0.5),
    MadeLine(SUPPLY, 2, 0, 0.5),
    MadeLine(THEME, 0, 0, 1.0),
    MadeLine(THEME, 3, 0, 1.0),
)
BIG = ("00000000", "11011000", "00100011", "0000000?")
# 둘째 날과 셋째 날, 장이 열리기 전
FIRST = find_day_start(DAYS[1]) + 8 * HOUR
SECOND = find_day_start(DAYS[2]) + 8 * HOUR


def test_picks_leave_out_the_subject_and_break_ties_by_money() -> None:
    """1과 2는 점수가 같다. 전날 거래대금이 큰 2가 앞이다."""
    materials = _create_materials([MadeEvent(FIRST, subjects=(0,))])
    assert _pick(materials, pick_count=5) == [(3, 2, 1)]
    assert _pick(materials, pick_count=2) == [(3, 2)]
    later = _create_materials([MadeEvent(SECOND, subjects=(0,))])
    assert _pick(later, pick_count=5) == [(3, 1, 2)]


def test_event_about_a_theme_starts_from_its_members() -> None:
    """테마의 회사 0과 3이 먼저고, 0과 거래하는 1과 2는 두 칸이다."""
    materials = _create_materials([MadeEvent(SECOND, themes=(0,))])
    assert _pick(materials, pick_count=5) == [(0, 3, 1, 2)]


def test_v1_picks_use_only_what_was_known_at_that_moment() -> None:
    event = MadeEvent(FIRST, subjects=(0,))
    for known_at, picks in ((FIRST, (4, 3)), (FIRST + 1, (3,))):
        line = MadeLine(OWNERSHIP, 0, 4, 1.0, known_at=known_at)
        materials = _create_materials([event], lines=(*LINES[2:], line))
        assert set(_pick(materials, pick_count=5)[0]) == set(picks)


def test_events_that_cannot_be_counted_are_left_out() -> None:
    """아직 열리지 않은 장, 견줄 앞날이 없는 첫날, 출발할 곳이 없는 사건."""
    events = [
        MadeEvent(find_day_close(DAYS[0]) - 1, subjects=(0,)),
        MadeEvent(FIRST, mentioned=(1,)),
        MadeEvent(SECOND, subjects=(1,)),
        MadeEvent(find_day_close(DAYS[3]), subjects=(2,)),
    ]
    found = list_events(_create_materials(events), PERIOD)
    assert [(event.start.subjects, event.day) for event in found] == [((1,), 2)]
    day = Period(MOCK_EXAM, DAYS[0], DAYS[1])
    assert list_events(_create_materials(events), day) == []


def test_empty_places_are_counted_as_picking_anyone() -> None:
    """둘째 날에는 주인공을 뺀 일곱 곳 가운데 1, 3, 4가 크게 움직였다."""
    materials = _create_materials([MadeEvent(FIRST, subjects=(0,))])
    assert _count(materials, [(3, 2)], pick_count=2) == 1
    assert _count(materials, [(3, 2, 1)], pick_count=3) == 2
    assert _count(materials, [(3, 2, 1)], pick_count=5) == pytest.approx(
        2 + 2 * 3 / 7
    )
    assert _count(materials, [()], pick_count=5) == pytest.approx(5 * 3 / 7)


def test_made_up_company_is_a_wrong_answer() -> None:
    """없는 회사(-1)를 댄 자리는 아무거나 고른 것으로 쳐 주지 않는다."""
    materials = _create_materials([MadeEvent(FIRST, subjects=(0,))])
    assert _count(materials, [(-1, 3)], pick_count=2) == 1


def test_unknown_move_is_not_a_hit() -> None:
    known_at = find_day_start(DAYS[3])
    materials = _create_materials([MadeEvent(known_at, subjects=(0,))])
    assert _count(materials, [(7,)], pick_count=1) == 0


def test_evening_event_is_counted_on_the_day_of_each_company() -> None:
    """둘째 날 17시의 사건이다. 1과 2만 저녁에 거래할 수 있다.

    1은 둘째 날에, 3과 7은 셋째 날에 잰다. 3이 둘째 날에 움직인 것은 사건보다
    먼저다. 주인공 0을 뺀 일곱 곳에서는 둘째 날의 1과 셋째 날의 6, 7이 크게
    움직였다.
    """
    event = MadeEvent(FIRST + 9 * HOUR, subjects=(0,))
    materials = _create_materials([event])
    has_evening = np.zeros((len(DAYS), 8), bool)
    has_evening[:, 1:3] = True
    news_days = replace(
        materials.records.news_days,
        closes=create_made_closes(DAYS, has_evening),
    )
    records = replace(materials.records, news_days=news_days)
    materials = replace(materials, records=records)
    assert _count(materials, [(1, 3)], pick_count=2) == 1
    assert _count(materials, [(7,)], pick_count=1) == 1
    assert _count(materials, [()], pick_count=7) == pytest.approx(3)
    day = Period(MOCK_EXAM, DAYS[0], DAYS[1])
    assert list_events(materials, day) == []


def test_event_on_a_day_with_unknown_closes_is_left_out() -> None:
    """저녁 거래가 어느 회사의 종가에 들었는지 둘째 날만 모른다."""
    events = [MadeEvent(at, subjects=(0,)) for at in (FIRST, SECOND)]
    materials = _create_materials(events)
    news_days = materials.records.news_days
    is_unclear = np.array([False, True, False, False])
    closes = replace(news_days.closes, is_unclear=is_unclear)
    records = replace(
        materials.records, news_days=replace(news_days, closes=closes)
    )
    found = list_events(replace(materials, records=records), PERIOD)
    assert [event.day for event in found] == [2]


def test_latest_events_with_a_linked_company_are_counted() -> None:
    """마지막 사건의 주인공 5는 이어진 곳이 없다. 가릴 것이 없어 뺀다."""
    events = [
        MadeEvent(FIRST, subjects=(0,)),
        MadeEvent(SECOND, subjects=(0,)),
        MadeEvent(SECOND + 1, subjects=(5,)),
    ]
    values = {"benchmark_event_count": 1, "benchmark_pick_count": 1}
    materials = _create_materials(events, **values)
    result = compete(materials, PERIOD, _SAME_VALUES, {})
    # 셋째 날에는 3이 움직이지 않았고, 일곱 곳 가운데 2, 6, 7이 움직였다
    assert result.event_count == 1
    assert result.hits == {
        RANDOM: pytest.approx(3 / 7, abs=1e-6),
        EQUAL: 0,
        OURS: 0,
    }
    assert not result.is_ours_ahead()


def test_learned_values_are_ahead_only_with_more_hits() -> None:
    """공급을 높게 치면 둘째 날 크게 움직인 1을 먼저 고른다."""
    lines = (MadeLine(SUPPLY, 0, 1, 0.5), MadeLine(OWNERSHIP, 0, 2, 0.8))
    event = MadeEvent(FIRST, subjects=(0,))
    values = {"benchmark_event_count": 1, "benchmark_pick_count": 1}
    materials = _create_materials([event], lines, **values)
    kinds = {SUPPLY: 1.0, OWNERSHIP: 0.5}
    learned = {**_SAME_VALUES, "relation_kind_value": kinds}
    result = compete(materials, PERIOD, learned, {})
    assert (result.hits[EQUAL], result.hits[OURS]) == (0, 1)
    assert result.is_ours_ahead()
    assert not ContestResult(1, 1, {EQUAL: 1, OURS: 1}).is_ours_ahead()


def test_v12_failed_kind_is_left_out_of_the_trial_only() -> None:
    materials = _create_materials([MadeEvent(FIRST, subjects=(0,))])
    trial = create_value_graph(
        materials, Parameters(hop_decay=0.1), {SUPPLY: KIND_FAILED}
    )
    events = list_events(materials, PERIOD)
    assert pick_all(materials, trial, events) == [(3,)]
    kinds = materials.graph.relation_kinds
    place = kinds.find_place(SUPPLY)
    assert kinds.find_row(place, FIRST).status == KIND_CHECKING
    assert materials.graph.parameters.find(FIRST).hop_decay == 0.5


def test_other_scale_is_calculated_from_the_contract() -> None:
    """한 해 20억을, 매출 100억인 곳이 매출 1,000억인 곳에서 산다."""
    terms = ContractTerms(
        disclosure_id="made-up",
        seller_code="990000",
        disclosed_on=DAYS[0],
        content=None,
        buyer_text=None,
        amount=2_000_000_000,
        seller_revenue=100_000_000_000,
        buyer_revenue=10_000_000_000,
        contracted_on=None,
        starts_on=date(2026, 1, 1),
        ends_on=date(2026, 12, 31),
        corrected_days=(),
        related_days=(),
    )
    rows = _create_materials([]).rows
    lines = {
        FIRST_LINE: SupplyLine(terms, is_only_buyer=True),
        FIRST_LINE + 1: SupplyLine(terms, is_only_buyer=False),
    }
    for scale, strengths in ((0.4, (0.5, 0.05)), (0.1, (1.0, 0.2))):
        relations = create_scale_graph(rows, lines, scale).relations
        found = (relations["strength"][0], relations["strength_back"][0])
        assert found == pytest.approx(strengths)
        assert np.isnan(relations["strength"][1])
        assert relations["strength"][2] == 1.0


def test_same_scale_gives_the_strengths_in_use(kit: BuildKit) -> None:
    """공시에서 다시 셈한 굵기가 실제로 적힌 굵기와 하나도 다르지 않다."""
    assert len(list(run_busy_day(kit))) > 10
    for buyer, amount in (
        ("가상전자, 가상기계", "3,000,000,000"),
        ("가상화학", "-"),
        ("가상항공", "9,000,000,000"),
    ):
        fields = create_contract_fields(amount, buyer)
        kit.receive_disclosure(CONTRACT_TITLE, fields)
        kit.run()
    rows = read_graph_rows(kit.connection)
    lines = read_supply_lines(kit.connection)
    now_used = Parameters().supply_strength_scale
    graph = create_scale_graph(rows, lines, now_used)
    stored = Graph()
    stored.load(rows)
    assert len(lines) > 5
    for name in ("strength", "strength_back"):
        np.testing.assert_array_equal(
            graph.relations[name], stored.relations[name]
        )
    other = create_scale_graph(rows, lines, now_used / 2)
    assert not np.array_equal(
        other.relations["strength_back"],
        stored.relations["strength_back"],
        equal_nan=True,
    )


@pytest.mark.parametrize(
    ("practice", "mock", "chosen"),
    [
        ({0.1: 9, 0.3: 7, 0.5: 8}, {0.1: 5, 0.3: 5, 0.5: 9}, 0.1),
        ({0.1: 9, 0.3: 7, 0.5: 8}, {0.1: 4, 0.3: 5, 0.5: 9}, 0.3),
        ({0.1: 7, 0.3: 7, 0.5: 7}, {0.1: 9, 0.3: 5, 0.5: 9}, 0.3),
        ({0.1: 9, 0.3: 7, 0.5: 9}, {0.1: 9, 0.3: 5, 0.5: 9}, 0.1),
    ],
)
def test_scale_changes_only_when_better(
    practice: dict, mock: dict, chosen: float
) -> None:
    """연습에서 더 맞히고 모의고사에서 덜 맞히지 않을 때만 바꾼다."""
    now_used = 0.3 if chosen == 0.3 else 0.25
    if now_used != 0.3:
        practice, mock = {**practice, 0.25: 7}, {**mock, 0.25: 5}
    assert choose_value(practice, mock, now_used) == chosen


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _create_materials(
    events: Sequence[MadeEvent],
    lines: Sequence[MadeLine] = LINES,
    **values: float,
) -> Materials:
    """거래대금은 번호가 큰 회사일수록 크다. 다만 다음 날부터는 거꾸로다."""
    traded_values = np.tile(np.arange(8.0), (len(DAYS), 1))
    traded_values[1:] = traded_values[1:, ::-1]
    return create_materials(
        DAYS,
        parse_moves(BIG),
        lines,
        events,
        traded_values=traded_values,
        parameters=Parameters(**values),
    )


def _pick(materials: Materials, pick_count: int) -> list[tuple[int, ...]]:
    parameters = replace(
        materials.parameters, benchmark_pick_count=pick_count
    )
    chosen = replace(materials, parameters=parameters)
    return pick_all(chosen, chosen.graph, list_events(chosen, PERIOD))


def _count(
    materials: Materials, picks: Sequence[tuple[int, ...]], pick_count: int
) -> float:
    return count_hits(
        materials.records,
        list_events(materials, PERIOD),
        picks,
        pick_count,
    )


_SAME_VALUES = {
    "relation_kind_value": Parameters().relation_kind_value,
    "hop_decay": 0.5,
    "supply_strength_scale": 0.3,
}
