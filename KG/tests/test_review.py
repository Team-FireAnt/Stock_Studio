"""사람이 쓰는 명령. 잰 것은 제안일 뿐이고 승인해야 쓴다 (검증 2, 8, 17)."""

import json
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from kit import (
    COMPANIES,
    CONTRACT_TITLE,
    BuildKit,
    create_contract_fields,
)
from made_prices import create_days, create_random_rows
from scripted_reader import create_event

from knowledge_graph.clock import now
from knowledge_graph.errors import GraphError, SecondWriterError
from knowledge_graph.kinds import KIND_CHECKING, KIND_PASSED, SUPPLY, THEME
from knowledge_graph.measuring.study_records import (
    MADE_UP,
    REAL,
    WHAT_KIND,
    WHAT_PROPOSAL,
    WHAT_SPLIT,
    find_criteria,
)
from knowledge_graph.moments import parse_moment
from knowledge_graph.parameters import Parameters
from knowledge_graph.prices.daily_prices import FixedPrices
from knowledge_graph.review import run_review
from knowledge_graph.settings import SQL_FOLDER
from knowledge_graph.source_rows import ThemeMember
from knowledge_graph.sources.source_store import save_theme_members
from knowledge_graph.storage.database import (
    LAST_COLUMN,
    connect_database,
    update_tables,
)
from knowledge_graph.storage.experiment_rows import (
    Experiment,
    read_experiments,
    save_experiments,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

type Review = Callable[..., str]

CHOICE = ("--by", "가상 팀원", "--why", "시험")


@pytest.fixture
def review(kit: BuildKit, tmp_path: Path) -> Review:
    """builder를 끄고 부르는 것과 같게 한다. 보여 준 글을 돌려준다."""
    prices = _create_prices(frozenset({"990010", "990020"}))

    def run(*arguments: str) -> str:
        kit.workspace.close()
        lines = run_review(kit.connection, prices, tmp_path, arguments)
        return "\n".join(lines)

    return run


def test_list_shows_everything_that_waits(
    kit: BuildKit, review: Review
) -> None:
    """새 종류, 찾지 못한 이름, 표에 없는 공시 제목."""
    _receive_new_kind(kit, "우주 임무")
    kit.receive_disclosure(
        CONTRACT_TITLE, create_contract_fields(buyer="세상에없는회사")
    )
    for title in ("가상사항 자율공시", "가상사항자율공시", "다른 가상사항"):
        kit.receive_disclosure(title)
    kit.run()
    shown = review()
    assert "  우주 임무 (1건): 지어낸 뜻" in shown
    assert "이름 '세상에없는회사'" in shown
    assert "[표에 없는 공시 제목] 2가지, 3건" in shown
    assert "  2건 가상사항자율공시" in shown
    assert f"  {SUPPLY}: {KIND_CHECKING}" in shown
    assert "[제안] 아직 없다" in shown
    assert review("list", "--all") == shown


def test_kind_is_due_after_enough_events(
    kit: BuildKit, review: Review
) -> None:
    review("set", "new_kind_review_count", "1", *CHOICE)
    kit.restart()
    _receive_new_kind(kit, "우주 임무")
    assert "* 우주 임무 (1건)" in review()


def test_v8_added_kind_is_no_longer_waiting(
    kit: BuildKit, review: Review
) -> None:
    _receive_new_kind(kit, "우주 임무")
    _receive_new_kind(kit, "가상 요금")
    assert "넣었다" in review("kind", "add", "우주 임무", *CHOICE)
    assert "합쳤다" in review("kind", "merge", "가상 요금", "계약", *CHOICE)
    assert "[새 종류] 0개" in review()
    assert "버렸다" in review("kind", "drop", "우주 임무", *CHOICE)
    rows = kit.fetch_rows(
        "SELECT status, approved_by FROM 지식.event_kinds "
        "WHERE name = '우주 임무' ORDER BY seq"
    )
    assert rows == [
        ("새 종류", None),
        ("확인됨", "가상 팀원"),
        ("버림", "가상 팀원"),
    ]


def test_resolved_items_leave_the_list(kit: BuildKit, review: Review) -> None:
    kit.receive_disclosure(
        CONTRACT_TITLE, create_contract_fields(buyer="세상에없는회사")
    )
    kit.run()
    query = "SELECT max(id) FROM 지식.unresolved"
    number = str(kit.fetch_value(query))
    with pytest.raises(GraphError, match="expected a number from the list"):
        review("resolve", number, "999")
    assert "세상에없는회사" in review()
    assert "1줄" in review("resolve", number)
    assert "세상에없는회사" not in review()


def test_choosing_needs_the_builder_to_be_off(
    kit: BuildKit, review: Review, tmp_path: Path
) -> None:
    """번호를 붙이는 프로그램은 하나뿐이다. 보기만 하는 것은 괜찮다."""
    prices, choosing = FixedPrices(), ["set", "max_hops", "1", *CHOICE]
    with connect_database(kit.url) as other:
        run_review(other, prices, tmp_path, ["list"])
        with pytest.raises(SecondWriterError):
            run_review(other, prices, tmp_path, choosing)


def test_v17_made_up_study_is_marked_and_cannot_be_approved(
    kit: BuildKit, review: Review
) -> None:
    """지어낸 자료로 나온 것은 저절로도, 사람이 시켜도 반영되지 않는다."""
    _receive_contracts(kit)
    shown = review("measure")
    assert "지어낸 자료로 쟀다" in shown
    assert "GPT에게 묻기: 하지 않음" in shown
    rows = kit.fetch_rows(
        "SELECT what, period, values ->> 'data' FROM 지식.experiments"
    )
    assert {data for _, _, data in rows} == {MADE_UP}
    assert {period for _, period, _ in rows} == {"연습", "모의고사"}
    (proposal,) = read_experiments(kit.connection, WHAT_PROPOSAL)
    with pytest.raises(GraphError, match="made-up data"):
        review("approve", str(proposal.number), *CHOICE)
    query = "SELECT DISTINCT status FROM 지식.relation_kinds"
    assert kit.fetch_rows(query) == [(KIND_CHECKING,)]
    with pytest.raises(GraphError, match="expected a proposal measured with"):
        review("measure", "--real-exam")
    with pytest.raises(GraphError, match="expected real data"):
        review("split", THEME)


def test_every_result_is_saved_with_its_conditions(
    kit: BuildKit, review: Review
) -> None:
    """사건이 하나도 없던 것도, 명세와 어긋난 점도 적는다."""
    _receive_contracts(kit)
    review("measure")
    found = read_experiments(kit.connection, WHAT_KIND)
    assert {item.values["kind"] for item in found} == {SUPPLY, "same_customer"}
    assert len(found) == 4
    for item in found:
        assert item.values["criteria"] == find_criteria(Parameters())
        assert "표준오차" in item.values["method"]
        assert any("주식 수" in limit for limit in item.values["limits"])
        assert set(item.result) == {
            "same_day",
            "next_day",
            "same_day_only",
            "next_day_only",
            "same_day_same_event",
            "next_day_same_event",
            "old_same_day",
            "old_next_day",
        }


def test_split_day_is_written_before_measuring(
    kit: BuildKit, review: Review
) -> None:
    """재고 나서 다시 나누면 크게 알리고 기록에도 남긴다."""
    _receive_themes(kit)
    _receive_contracts(kit)
    _mark_as_real(kit)
    assert "theme: 재지 않음" in review("measure")
    assert "주의" not in review("split", THEME, "2026-06-10")
    shown = review("measure")
    assert "theme: 확인 중" in shown
    assert "모의고사 구간을 2번째 봤다" in shown
    (first, last) = [
        (item.values["first_day"], item.values["last_day"])
        for item in read_experiments(kit.connection, WHAT_KIND)
        if item.values["kind"] == THEME
    ]
    assert first == ("2026-06-01", "2026-06-09")
    assert last == ("2026-06-10", "2026-06-20")
    assert "이미 잰 뒤에 다시 나눴다" in review("split", THEME, "2026-06-12")
    splits = read_experiments(kit.connection, WHAT_SPLIT)
    assert [item.values["is_late"] for item in splits] == [False, True]


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ((SUPPLY,), "invalid choice"),
        ((THEME, "2026-06-01"), "expected a day after 2026-06-01"),
        ((THEME, "6월"), "invalid"),
        (("co_mention",), "expected relations to split"),
    ],
)
def test_wrong_split_is_refused(
    kit: BuildKit,
    review: Review,
    capsys: pytest.CaptureFixture[str],
    arguments: tuple[str, ...],
    message: str,
) -> None:
    _receive_themes(kit)
    _mark_as_real(kit)
    with pytest.raises((GraphError, SystemExit)) as refused:
        review("split", *arguments)
    assert message in str(refused.value) + capsys.readouterr().err
    assert read_experiments(kit.connection, WHAT_SPLIT) == []


def test_v17_approved_proposal_is_used_from_then_on(
    kit: BuildKit, review: Review
) -> None:
    number = _save_proposal(kit)
    before = now()
    assert f"승인하려면 approve {number}" in review()
    shown = review("approve", str(number), "hop_decay", *CHOICE)
    assert "hop_decay를 승인했다. 지금부터" in shown
    assert "진짜 시험(2025~2026년)은 아직 보지 않았다" in shown
    assert "hop_decay" not in review("list").split("[제안]")[1]
    review("approve", str(number), *CHOICE)
    assert "지금 쓰는 것과 다른 것이 없다" in review()
    kit.clock.skip(1)
    kit.restart()
    parameters, kinds = kit.graph.parameters, kit.graph.relation_kinds
    place = kinds.find_place(SUPPLY)
    assert parameters.find(before).hop_decay == 0.5
    assert kinds.find_row(place, before).status == KIND_CHECKING
    assert parameters.find(now()).hop_decay == 0.4
    assert kinds.find_row(place, now()).status == KIND_PASSED
    assert kinds.find_row(place, now()).gap == 12


def test_v17_proposal_can_start_on_a_later_day(
    kit: BuildKit, review: Review
) -> None:
    number = _save_proposal(kit)
    later = ("--from", "2026-07-01")
    assert "2026-07-01부터" in review("approve", str(number), *CHOICE, *later)
    kit.restart()
    start = parse_moment("2026-07-01T00:00:00+09:00")
    assert kit.graph.parameters.find(start - 1).hop_decay == 0.5
    assert kit.graph.parameters.find(start).hop_decay == 0.4


def test_old_proposals_cannot_be_approved(
    kit: BuildKit, review: Review
) -> None:
    """더 나중의 제안이 있거나, 그 뒤에 재는 기준이 바뀌었다."""
    first, second = _save_proposal(kit), _save_proposal(kit)
    with pytest.raises(GraphError, match="a newer proposal exists"):
        review("approve", str(first), *CHOICE)
    with pytest.raises(GraphError, match="expected names among"):
        review("approve", str(second), "max_hops", *CHOICE)
    shown = review("set", "relation_pass_gap", "5", *CHOICE)
    assert "처음부터 다시 재야 한다" in shown
    with pytest.raises(GraphError, match="measure again"):
        review("approve", str(second), *CHOICE)


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("co_movement_min", "0.4", "wait for the data of 2027"),
        ("hop_decay", "2", "at most 1.0"),
        ("hop_decay", "많이", "expected JSON"),
        ("없는이름", "1", "expected a known name"),
    ],
)
def test_wrong_value_is_refused(
    review: Review, name: str, value: str, message: str
) -> None:
    with pytest.raises(GraphError, match=message):
        review("set", name, value, *CHOICE)


def test_real_exam_needs_to_know_the_evening_stocks(
    kit: BuildKit, review: Review, tmp_path: Path
) -> None:
    """1분봉이 없으면 거절한다. 거절되면 본 것이 아니라서 다시 볼 수 있다."""
    _receive_contracts(kit)
    _mark_as_real(kit)
    review("measure")
    prices = _create_prices(evening_codes=frozenset())
    with pytest.raises(GraphError, match="before 09:00"):
        run_review(
            kit.connection, prices, tmp_path, ["measure", "--real-exam"]
        )
    found = read_experiments(kit.connection, WHAT_KIND)
    assert {item.period for item in found} == {"연습", "모의고사"}
    assert "진짜 시험이다" in review("measure", "--real-exam")


def test_real_exam_is_seen_only_once(kit: BuildKit, review: Review) -> None:
    """이미 봤던 숫자가 있다는 것과, 2027년에 다시 본다는 것도 적는다."""
    _receive_contracts(kit)
    _mark_as_real(kit)
    review("measure")
    shown = review("measure", "--real-exam")
    assert "진짜 시험이다" in shown
    assert "2027년 자료가 쌓이면" in shown
    assert "고객사의 움직임" in shown
    rows = [
        item
        for item in read_experiments(kit.connection, WHAT_KIND)
        if item.period == "진짜 시험"
    ]
    assert {item.values["kind"] for item in rows} == {
        SUPPLY,
        "ownership",
        "same_customer",
    }
    limits = "\n".join(rows[0].values["limits"])
    assert "이미 봤다" in limits
    assert "2025-03-31까지의 날이 걸린 사건은 세지 않았다" in limits
    assert "더 늦게 들어간" in limits
    with pytest.raises(GraphError, match="taken on 2026-06-20"):
        review("measure", "--real-exam")


def test_titles_are_written_for_a_person_to_ask(
    kit: BuildKit, review: Review, tmp_path: Path
) -> None:
    _receive_contracts(kit)
    shown = review("titles")
    written = json.loads((tmp_path / "gpt_titles.json").read_text())
    assert len(written["titles"]) > 0
    assert f"제목 {len(written['titles'])}개" in shown


def test_old_database_gets_the_new_table(kit: BuildKit) -> None:
    """앞서 만든 DB에도 나중에 더한 표가 생긴다. 있던 줄은 그대로다."""
    connection = kit.connection
    last_file = sorted(SQL_FOLDER.glob("*.sql"))[-1].read_text("utf-8")
    schema, table, column = LAST_COLUMN
    assert f"CREATE TABLE IF NOT EXISTS {schema}.{table} (" in last_file
    assert column in last_file
    query = "SELECT count(*), count(approved_by) FROM 지식.relation_kinds"
    before = connection.execute(query).fetchone()
    connection.execute(f"DROP TABLE {schema}.{table}")
    update_tables(connection)
    added = f"SELECT count({column}) FROM {schema}.{table}"
    assert connection.execute(added).fetchone() == (0,)
    assert connection.execute(query).fetchone() == before


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _create_prices(evening_codes: frozenset[str]) -> FixedPrices:
    codes = [company.code for company in COMPANIES]
    days = create_days(date(2025, 1, 2), date(2026, 6, 1))
    return FixedPrices(
        create_random_rows(codes, days),
        dict.fromkeys(codes, 1_000),
        evening_codes,
    )


def _receive_new_kind(kit: BuildKit, name: str) -> None:
    title = f"가상기계, {name} 소식"
    new_kind = {"name": name, "meaning": "지어낸 뜻", "reason": "맞지 않음"}
    event = create_event(
        title, companies=["가상기계"], kind=None, new_kind=new_kind
    )
    kit.reader.set_events(title, [event])
    kit.receive_article(title)
    kit.run()


def _receive_contracts(kit: BuildKit) -> None:
    """6월 1일에 두 회사가 공시하고, 6월 20일이 된다."""
    for buyer in ("가상전자", "가상기계"):
        kit.receive_disclosure(
            CONTRACT_TITLE, create_contract_fields(buyer=buyer)
        )
    kit.receive_disclosure(
        CONTRACT_TITLE, create_contract_fields(), code=COMPANIES[3].code
    )
    kit.run()
    kit.clock.set(parse_moment("2026-06-20T10:00:00+09:00"))


def _receive_themes(kit: BuildKit) -> None:
    members = [
        ThemeMember(
            day=date(2026, 6, 1),
            theme_code="T1",
            theme_name="가상테마",
            stock=company.code,
            source="sample",
            received_at=now(),
        )
        for company in COMPANIES[:3]
    ]
    save_theme_members(kit.connection, members)
    kit.run()


def _mark_as_real(kit: BuildKit) -> None:
    """내용은 지어낸 것이지만, 진짜 곳에서 받은 것으로 적는다."""
    for table, source in (
        ("disclosures", "dart"),
        ("articles", "ls"),
        ("theme_members", "ls"),
    ):
        kit.connection.execute(f"UPDATE 원본.{table} SET source = '{source}'")


def _save_proposal(kit: BuildKit) -> int:
    """진짜 자료로 재서 나온 것처럼 적은 제안. 번호를 돌려준다."""
    values: Mapping[str, Any] = {
        "data": REAL,
        "criteria": find_criteria(Parameters()),
        "statuses": [
            {"name": SUPPLY, "status": KIND_PASSED, "gap": 12, "count": 400}
        ],
        "values": {"hop_decay": 0.4},
    }
    proposal = Experiment(
        what=WHAT_PROPOSAL,
        period="모의고사",
        values=values,
        result={"judged": {SUPPLY: KIND_PASSED}},
        count=300,
    )
    (number,) = save_experiments(kit.connection, [proposal], now())
    return number
