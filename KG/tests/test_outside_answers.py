"""사람이 받아 둔 바깥 AI의 답과 겨루기(명세 8.3의 3번) (검증 1)."""

import json
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path

import pytest
from kit import COMPANIES, CONTRACT_TITLE, BuildKit, create_contract_fields
from made_graph import MadeLine
from made_study import MadeEvent, create_materials, parse_moves
from scripted_reader import create_event

from knowledge_graph.errors import GraphError
from knowledge_graph.kinds import SUPPLY
from knowledge_graph.measuring.contest import (
    EQUAL,
    OURS,
    OUTSIDE,
    RANDOM,
    ContestEvent,
)
from knowledge_graph.measuring.contest_runner import compete_outside
from knowledge_graph.measuring.outside_answers import (
    OutsidePicks,
    read_outside_picks,
    write_titles,
)
from knowledge_graph.measuring.periods import MOCK_EXAM, Period
from knowledge_graph.moments import HOUR, find_day_start
from knowledge_graph.parameters import Parameters
from knowledge_graph.scores.relatedness import EventStart

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

DAYS = (date(2026, 6, 1), date(2026, 6, 2), date(2026, 6, 3), date(2026, 6, 4))
PERIOD = Period(MOCK_EXAM, DAYS[0], DAYS[-1])
# 회사 0은 1과만 이어져 있다. 둘째 날에 0, 2, 3이 크게 움직였다.
LINES = (MadeLine(SUPPLY, 0, 1, 0.5),)
BIG = ("00000000", "10110000", "01000000", "00000000")
FIRST_EVENT = MadeEvent(find_day_start(DAYS[1]) + 8 * HOUR, subjects=(0,))
SECOND_EVENT = MadeEvent(find_day_start(DAYS[2]) + 8 * HOUR, subjects=(0,))


def test_outside_picks_are_counted_on_the_same_events() -> None:
    """첫 사건만 답했다. 다른 상대도 그 사건만으로 센다."""
    result = _compete({1: (2, 3)}, trained_until=DAYS[0]).result
    assert result.event_count == 1
    assert result.hits == {
        RANDOM: pytest.approx(2 * 2 / 7, abs=1e-6),
        EQUAL: pytest.approx(2 / 7, abs=1e-6),
        OURS: pytest.approx(2 / 7, abs=1e-6),
        OUTSIDE: 2,
    }


def test_v1_only_events_after_the_training_are_counted() -> None:
    """둘째 날까지 배웠으면 둘째 날의 일은 이미 알고 있을 수 있다."""
    answers = {1: (2, 3), 2: (1,)}
    assert _compete(answers, DAYS[0]).result.event_count == 2
    assert _compete(answers, DAYS[1]).result.event_count == 1
    assert _compete(answers, DAYS[2]) is None
    assert _compete({}, DAYS[0]) is None


def test_better_outside_picks_are_measured_like_a_relation() -> None:
    """2와 3은 둘 다 움직였고, 나머지 넷(4~7)은 하나도 움직이지 않았다."""
    found = _compete({1: (2, 3, -1)}, trained_until=DAYS[0])
    assert (found.gap.count, found.gap.gap) == (1, 100)
    assert _compete({1: (4, 5)}, trained_until=DAYS[0]).gap is None


def test_titles_for_asking_leave_out_articles_from_ls_and_naver(
    kit: BuildKit, tmp_path: Path
) -> None:
    """기사를 AI에 넣어도 되는지는 아직 답을 받지 못했다(명세 15절)."""
    disclosure = kit.receive_disclosure(
        CONTRACT_TITLE, create_contract_fields()
    )
    title = "가상기계, 가상도시에 새 공장 짓는다"
    event = create_event(title, kind="투자·증설", companies=["가상기계"])
    kit.reader.set_events(title, [event])
    article = kit.receive_article(title)
    kit.run()
    kit.connection.execute(
        "UPDATE 원본.articles SET source = 'ls' WHERE id = %s", [article]
    )
    path = tmp_path / "var" / "gpt_titles.json"
    events = [_create_contest_event(number) for number in _list_events(kit)]
    assert len(events) == 2
    assert write_titles(kit.connection, events, 5, path) == 1
    (written,) = json.loads(path.read_text(encoding="utf-8"))["titles"]
    assert written["source"] == f"disclosure:{disclosure.id}"
    assert written["company"] == COMPANIES[0].name


def test_answers_are_matched_by_name_and_code(
    kit: BuildKit, tmp_path: Path
) -> None:
    """목록에 없는 이름은 -1이다. 지어낸 회사일 수 있다."""
    disclosure = kit.receive_disclosure(
        CONTRACT_TITLE, create_contract_fields()
    )
    kit.run()
    path = tmp_path / "gpt_answers.json"
    names = ["(주)가상전자", "990030", "세상에없는회사"]
    _write_answers(path, f"disclosure:{disclosure.id}", names)
    found = read_outside_picks(kit.connection, kit.graph, path)
    (event,) = _list_events(kit)
    assert found == OutsidePicks(
        model="made-up-model",
        trained_until=date(2026, 5, 31),
        picks={
            event: (kit.find_place("가상전자"), kit.find_place("가상기계"), -1)
        },
    )


def test_missing_file_means_not_done(kit: BuildKit, tmp_path: Path) -> None:
    path = tmp_path / "gpt_answers.json"
    assert read_outside_picks(kit.connection, kit.graph, path) is None


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        "[]",
        '{"model": "x", "trained_until": "2026-05-31"}',
        '{"model": "x", "trained_until": "작년", "answers": []}',
        '{"model": "x", "trained_until": "2026-05-31", '
        '"answers": [{"source": "disclosure:none", "companies": []}]}',
    ],
)
def test_wrong_answer_file_is_refused(
    kit: BuildKit, tmp_path: Path, content: str
) -> None:
    path = tmp_path / "gpt_answers.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(GraphError, match="gpt_answers.json: expected"):
        read_outside_picks(kit.connection, kit.graph, path)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _compete(
    picks: Mapping[int, Sequence[int]], trained_until: date
) -> object:
    """둘째 날과 셋째 날에 회사 0이 공시했다. 두 곳씩 고른다."""
    big_moves = parse_moves(BIG)
    has_disclosed = big_moves * 0 == 1
    has_disclosed[1:3, 0] = True
    materials = create_materials(
        DAYS,
        big_moves,
        LINES,
        [FIRST_EVENT, SECOND_EVENT],
        has_disclosed=has_disclosed,
        parameters=Parameters(benchmark_pick_count=2),
        outside=OutsidePicks("made-up-model", trained_until, picks),
    )
    return compete_outside(materials, PERIOD, {}, {})


def _create_contest_event(number: int) -> ContestEvent:
    return ContestEvent(
        number, known_at=0, day=1, start=EventStart(()), chance=0
    )


def _list_events(kit: BuildKit) -> list[int]:
    query = "SELECT DISTINCT event_id FROM 지식.events ORDER BY 1"
    return [event for (event,) in kit.fetch_rows(query)]


def _write_answers(path: Path, source: str, names: Sequence[str]) -> None:
    content = {
        "model": "made-up-model",
        "trained_until": "2026-05-31",
        "answers": [{"source": source, "companies": names}],
    }
    path.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
