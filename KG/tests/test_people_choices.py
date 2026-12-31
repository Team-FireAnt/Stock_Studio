"""사람이 고른 것은 그때부터만 쓰인다 (검증 2, 8, 17, 28)."""

import pytest
from busy_day import run_busy_day
from kit import (
    COMPANIES,
    CONTRACT_TITLE,
    CORRECTION_TITLE,
    TERMINATION_TITLE,
    BuildKit,
    create_contract_fields,
)
from known_answers import collect_answers
from scripted_reader import SCRIPTED_MODEL, create_event

from knowledge_graph.building.people_choices import (
    Choice,
    RelationStatus,
    add_event_kind,
    drop_event_kind,
    merge_event_kind,
    save_approved,
)
from knowledge_graph.building.rebuild import BuildPlan, rebuild_graph
from knowledge_graph.clock import now
from knowledge_graph.errors import GraphError
from knowledge_graph.kinds import KIND_PASSED, SUPPLY
from knowledge_graph.moments import DAY
from knowledge_graph.parameters import Parameters, check_value
from knowledge_graph.prices.daily_prices import create_daily_prices
from knowledge_graph.reading.question_desk import QuestionDesk
from knowledge_graph.reading.stored_answers import StoredAnswerReader
from knowledge_graph.storage.review_rows import read_open_items, resolve_item
from knowledge_graph.strategies.changes import EventChange
from knowledge_graph.strategies.feed import find_new_changes

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

CHOICE = Choice("김가상", "시험에서 고름")
SCALE = "supply_strength_scale"
MOVED = "본사 이전"


def test_v17_new_scale_rewrites_only_live_contracts(kit: BuildKit) -> None:
    """매출의 2%와 1%인 계약. 기준이 30%에서 10%로 바뀐다."""
    fields = create_contract_fields("2,000,000,000")
    kit.receive_disclosure(CONTRACT_TITLE, fields)
    over = create_contract_fields(
        "1,000,000,000", "가상항공", 시작일="2025-06-01", 종료일="2026-05-31"
    )
    kit.receive_disclosure(CONTRACT_TITLE, over, code="990030")
    ended = create_contract_fields("3,000,000,000", "가상건설")
    kit.receive_disclosure(CONTRACT_TITLE, ended, code="990040")
    kit.run()
    _terminate(kit, "가상건설", "990040")
    before = _read_strengths(kit)
    save_approved(kit.workspace, (), {SCALE: 0.1}, CHOICE)
    after = _read_strengths(kit)
    assert after[: len(before)] == before
    assert after[len(before) :] == [("990010", None, pytest.approx(0.2))]


def test_v17_answers_before_new_scale_stay(kit: BuildKit) -> None:
    """온갖 일이 있던 날을 만든 뒤 세 값을 모두 바꾸고 다시 묻는다."""
    moments = list(run_busy_day(kit))[:-1]
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
    kit.run()
    moments.append(now())
    asked = {at: collect_answers(kit.graph, at) for at in moments}
    kinds = {**Parameters().relation_kind_value, SUPPLY: 0.5}
    values = {"relation_kind_value": kinds, "hop_decay": 0.2, SCALE: 0.05}
    status = RelationStatus(SUPPLY, KIND_PASSED, 6.5, 410)
    save_approved(kit.workspace, [status], values, CHOICE)
    kit.clock.skip(1)
    for at, answers in asked.items():
        assert collect_answers(kit.graph, at) == answers
    assert collect_answers(kit.graph, now())["near"] != answers["near"]


def test_v17_approval_is_written_with_its_reason(kit: BuildKit) -> None:
    status = RelationStatus(SUPPLY, KIND_PASSED, 6.5, 410)
    save_approved(kit.workspace, [status], {"hop_decay": 0.2}, CHOICE)
    query = (
        "SELECT status, gap, count, reason, approved_by "
        "FROM 지식.relation_kinds WHERE name = 'supply' ORDER BY seq"
    )
    first, second = kit.fetch_rows(query)
    assert first == ("확인 중", None, None, None, None)
    assert second == ("합격", 6.5, 410, "시험에서 고름", "김가상")
    query = (
        "SELECT value, reason, approved_by FROM 지식.parameters "
        "WHERE name = 'hop_decay' ORDER BY seq"
    )
    assert kit.fetch_rows(query)[1:] == [(0.2, "시험에서 고름", "김가상")]


def test_v17_choice_for_later_waits_for_its_day(kit: BuildKit) -> None:
    later = Choice("김가상", "다음 날부터", now() + DAY)
    save_approved(kit.workspace, (), {"hop_decay": 0.2}, later)
    parameters = kit.graph.parameters
    assert parameters.find(now()).hop_decay == Parameters().hop_decay
    assert parameters.find(later.starts_at).hop_decay == 0.2
    with pytest.raises(GraphError, match="last choice starts"):
        save_approved(kit.workspace, (), {"hop_decay": 0.3}, CHOICE)


def test_v17_rebuild_repeats_the_same_strengths(kit: BuildKit) -> None:
    """바꾼 뒤에 나온 정정도 새 기준으로 매긴다. 다시 지어도 같다."""
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
    kit.run()
    save_approved(kit.workspace, (), {SCALE: 0.1}, CHOICE)
    kit.clock.skip(60)
    changes = {"정정관련 공시서류제출일": "2026-06-01"}
    fields = create_contract_fields("4,000,000,000", **changes)
    kit.receive_disclosure(CORRECTION_TITLE, fields)
    kit.run()
    query = (
        "SELECT known_at, strength_back FROM 지식.relations ORDER BY seq"
    )
    before = kit.fetch_rows(query)
    assert [strength for _, strength in before] == pytest.approx(
        [0.02 / 0.3, 0.02 / 0.1, 0.04 / 0.1]
    )
    _rebuild(kit)
    assert kit.fetch_rows(query) == before


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("hop_decay", 1.5),
        ("hop_decay", "0.5"),
        ("hop_decay", True),
        (SCALE, 0),
        ("max_hops", 1.5),
        ("relation_kind_value", {SUPPLY: 1.0}),
        ("overseas_keywords", "반도체"),
        ("hop_decai", 0.5),
    ],
)
def test_wrong_value_is_refused(name: str, value: object) -> None:
    """옛 줄을 지울 수 없어서 넣기 전에 거른다."""
    with pytest.raises(GraphError, match=name):
        check_value(name, value)


@pytest.mark.parametrize(
    ("values", "choice", "message"),
    [
        ({"hop_decay": 0.2}, Choice("김가상", "어제부터", 1), "after now"),
        ({"hop_decay": 0.2}, Choice("김가상", " "), "reason"),
        ({SCALE: 0.1}, Choice("김가상", "나중에", 2**61), "start now"),
        ({"co_movement_min": 0.2}, CHOICE, "last exam is over"),
    ],
)
def test_v17_wrong_choice_changes_nothing(
    kit: BuildKit, values: dict, choice: Choice, message: str
) -> None:
    count = kit.fetch_value("SELECT count(*) FROM 지식.changes")
    with pytest.raises(GraphError, match=message):
        save_approved(kit.workspace, (), values, choice)
    assert kit.fetch_value("SELECT count(*) FROM 지식.changes") == count


def test_v8_added_kind_reaches_strategy_and_reader(kit: BuildKit) -> None:
    """넣기 전에 안 사건은 그대로 두고, 뒤의 사건부터 준다."""
    _receive_moved(kit, "가상소재")
    add_event_kind(kit.workspace, MOVED, CHOICE, "본사를 옮기는 일")
    kit.clock.skip(1)
    last_change = kit.graph.last_change
    _receive_moved(kit, "가상기계")
    question = kit.reader.asked[-1]
    kinds = {kind.name: kind.meaning for kind in question.kinds}
    assert kinds[MOVED] == "본사를 옮기는 일"
    assert _find_kinds(kit, last_change) == [MOVED]
    assert _find_kinds(kit, 0) == [MOVED]


def test_v8_merged_kind_keeps_its_first_name(kit: BuildKit) -> None:
    _receive_moved(kit, "가상소재")
    merge_event_kind(kit.workspace, MOVED, "투자·증설", CHOICE)
    kit.clock.skip(1)
    _receive_moved(kit, "가상기계")
    query = (
        "SELECT DISTINCT k.name FROM 지식.events e "
        "JOIN 지식.event_kinds k ON k.id = e.kind_id"
    )
    assert kit.fetch_rows(query) == [(MOVED,)]
    assert _find_kinds(kit, 0) == ["투자·증설"]


def test_v8_dropped_kind_never_reaches_strategy(kit: BuildKit) -> None:
    _receive_moved(kit, "가상소재")
    drop_event_kind(kit.workspace, MOVED, CHOICE)
    kit.clock.skip(1)
    _receive_moved(kit, "가상기계")
    assert _find_kinds(kit, 0) == []
    with pytest.raises(GraphError, match="fixed by the spec"):
        drop_event_kind(kit.workspace, "계약", CHOICE)
    with pytest.raises(GraphError, match="another confirmed kind"):
        merge_event_kind(kit.workspace, MOVED, MOVED, CHOICE)


def test_resolved_names_stay_resolved_after_rebuild(kit: BuildKit) -> None:
    """같은 이름은 한 번만 보면 된다. 그 뒤에 또 나온 것은 다시 보인다."""
    for code in ("990010", "990030"):
        fields = create_contract_fields(buyer="가상해외")
        kit.receive_disclosure(CONTRACT_TITLE, fields, code=code)
    kit.run()
    (item,) = read_open_items(kit.connection)
    assert (item.count, item.item.text) == (2, "가상해외")
    assert resolve_item(kit.connection, item.number, now()) == 2
    _rebuild(kit)
    assert read_open_items(kit.connection) == []
    with pytest.raises(GraphError, match="from the list"):
        resolve_item(kit.connection, item.number, now())
    kit.restart()
    fields = create_contract_fields(buyer="가상해외")
    kit.receive_disclosure(CONTRACT_TITLE, fields, code="990040")
    kit.run()
    assert [item.count for item in read_open_items(kit.connection)] == [1]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _terminate(kit: BuildKit, buyer: str, code: str) -> None:
    kit.clock.skip(60)
    fields = {
        "판매ㆍ공급계약 내용": "가상 부품 공급",
        "해지금액(원)": "3,000,000,000",
        "계약상대방": buyer,
        "관련공시": f"2026-06-01 {CONTRACT_TITLE}",
    }
    kit.receive_disclosure(TERMINATION_TITLE, fields, code=code)
    kit.run()


def _read_strengths(kit: BuildKit) -> list[tuple]:
    """줄마다 파는 회사의 코드와, 사는 쪽과 파는 쪽의 굵기."""
    return kit.fetch_rows(
        "SELECT c.code, r.strength, r.strength_back FROM 지식.relations r "
        "JOIN 지식.companies c ON c.id = r.from_company_id ORDER BY r.seq"
    )


def _rebuild(kit: BuildKit) -> None:
    kit.workspace.close()
    reader = StoredAnswerReader((SCRIPTED_MODEL,))
    desk = QuestionDesk(
        kit.connection, reader, Parameters().reader_give_up_count
    )
    plan = BuildPlan(COMPANIES, (), create_daily_prices(()), now())
    rebuild_graph(kit.connection, plan, desk)


def _receive_moved(kit: BuildKit, company: str) -> None:
    """맞는 종류가 없는 기사 하나."""
    title, text = f"{company} 이사", f"{company}가 본사를 옮긴다고 밝혔다."
    new_kind = {"name": MOVED, "meaning": "본사", "reason": "맞는 것이 없다"}
    event = create_event(
        text, companies=[company], kind=None, new_kind=new_kind
    )
    kit.reader.set_events(title, [event])
    kit.receive_article(title, text)
    kit.run()


def _find_kinds(kit: BuildKit, after: int) -> list[str]:
    changes = find_new_changes(kit.graph, after).changes
    return [item.kind for item in changes if isinstance(item, EventChange)]
