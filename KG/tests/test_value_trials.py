"""몇 칸까지 갈지와, 금액을 모르는 공급의 굵기 고르기(명세 13.1).

누가 언제 움직였는지 손으로 정해 두어서 맞힌 수를 안다 (검증 1, 17).
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest
from kit import BuildKit
from made_graph import MadeLine
from made_study import MadeEvent, create_materials

from knowledge_graph.clock import now
from knowledge_graph.errors import GraphError
from knowledge_graph.kinds import OWNERSHIP, SUPPLY
from knowledge_graph.measuring.contest import EQUAL, OURS
from knowledge_graph.measuring.contest_runner import (
    HOP_DECAY,
    KIND_VALUE,
    LEARNED_NAMES,
    MAX_HOPS,
    SUPPLY_SCALE,
    SUPPLY_UNKNOWN,
)
from knowledge_graph.measuring.materials import Materials
from knowledge_graph.measuring.periods import REAL_PERIOD
from knowledge_graph.measuring.real_exam import take_real_exam
from knowledge_graph.measuring.study import Study, run_study
from knowledge_graph.measuring.study_plan import plan_made_up_study
from knowledge_graph.measuring.study_records import (
    WHAT_MAX_HOPS,
    WHAT_PROPOSAL,
    WHAT_UNKNOWN,
    create_study_experiments,
)
from knowledge_graph.measuring.value_trials import ValueTrial
from knowledge_graph.moments import HOUR, find_day_start
from knowledge_graph.parameters import Parameters, check_value
from knowledge_graph.prices.daily_prices import FixedPrices
from knowledge_graph.review import run_review
from knowledge_graph.reviewing import measure_commands
from knowledge_graph.storage.experiment_rows import read_experiments

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 둘씩 고른다. 회사 0의 소식에는 3을 늘 고르고, 둘째로 두 칸까지 가면 2를,
# 한 칸만 가면 1을 고른다. 회사 4의 소식에는 5를 늘 고르고, 둘째로 금액을
# 모르는 공급이 0.15보다 굵으면 7을, 가늘면 6을 고른다.
LINES = (
    MadeLine(SUPPLY, 0, 3, 0.9),
    MadeLine(SUPPLY, 3, 2, 0.9),
    MadeLine(OWNERSHIP, 0, 1, 0.2),
    MadeLine(SUPPLY, 4, 5, 0.9),
    MadeLine(OWNERSHIP, 4, 6, 0.15),
    MadeLine(SUPPLY, 4, 7, np.nan),
)
ONE_HOP_PARTNER, TWO_HOP_PARTNER = 1, 2
KNOWN_PARTNER, UNKNOWN_PARTNER = 6, 7
# 첫날은 견줄 앞날이 없어 비워 둔다. 앞뒤 여섯 날이 연습과 모의고사다.
HALF = 6
EVENT_COUNT = 2 * HALF


@pytest.mark.parametrize(
    ("name", "other", "now_partner", "chosen"),
    [
        (MAX_HOPS, ONE_HOP_PARTNER, TWO_HOP_PARTNER, 1),
        # 0.2와 0.3은 똑같이 맞힌다. 지금 값 0.1에 가까운 0.2다
        (SUPPLY_UNKNOWN, UNKNOWN_PARTNER, KNOWN_PARTNER, 0.2),
    ],
)
@pytest.mark.parametrize(
    ("other_moves", "now_moves", "is_changed"),
    [
        pytest.param((5, 4), (2, 2), True, id="better-in-both"),
        pytest.param((5, 3), (2, 3), True, id="same-in-mock"),
        pytest.param((5, 2), (2, 3), False, id="worse-in-mock"),
        pytest.param((2, 5), (4, 1), False, id="worse-in-practice"),
        pytest.param((3, 5), (3, 1), False, id="same-in-practice"),
    ],
)
def test_value_changes_only_when_better(
    name: str,
    other: int,
    now_partner: int,
    chosen: float,
    other_moves: tuple[int, int],
    now_moves: tuple[int, int],
    is_changed: bool,
) -> None:
    """연습에서 더 맞히고 모의고사에서 덜 맞히지 않을 때만 바꾼다."""
    moves = {other: other_moves, now_partner: now_moves}
    trial = _find_trial(_study(_create_made(moves)), name)
    now_used = getattr(Parameters(), name)
    counts = trial.practice.event_count, trial.mock.event_count
    assert counts == (EVENT_COUNT, EVENT_COUNT)
    for part, place in ((trial.practice, 0), (trial.mock, 1)):
        assert part.hits[chosen] == other_moves[place]
        assert part.hits[now_used] == now_moves[place]
    assert trial.chosen == (chosen if is_changed else now_used)


def test_all_choices_are_tried_with_the_value_in_use() -> None:
    """후보에 없는 값을 쓰고 있으면 그것도 함께 겨룬다. 이기면 그대로다."""
    moves = {KNOWN_PARTNER: (5, 5), TWO_HOP_PARTNER: (5, 5)}
    values = {SUPPLY_UNKNOWN: 0.12, MAX_HOPS: 3}
    study = _study(_create_made(moves, **values))
    hops, unknown = study.trials[1:]
    assert list(hops.practice.hits) == [1, 2, 3]
    assert list(unknown.practice.hits) == [0.05, 0.1, 0.12, 0.2, 0.3]
    assert (hops.chosen, unknown.chosen) == (3, 0.12)


def test_events_out_of_reach_for_some_values_are_counted_for_all() -> None:
    """금액을 모르는 공급뿐이라, 0.15보다 가늘게 보면 이어지지 않는다."""
    moves = {UNKNOWN_PARTNER: (4, 4)}
    materials = _create_made(
        moves, lines=LINES[-1:], min_path_score=0.15, benchmark_event_count=6
    )
    trial = _find_trial(_study(materials), SUPPLY_UNKNOWN)
    assert trial.practice.event_count == trial.mock.event_count == HALF
    # 못 고른 자리는 아무거나 고른 몫이다. 일곱 곳 가운데 하나가 움직였다
    hits = trial.practice.hits
    assert hits[0.1] == pytest.approx(4 * 2 / 7, abs=1e-6)
    assert hits[0.2] == pytest.approx(4 * (1 + 1 / 7), abs=1e-6)
    assert trial.chosen == 0.2


@pytest.mark.parametrize("skipped_half", [0, 1])
def test_too_few_events_in_either_period_choose_nothing(
    skipped_half: int,
) -> None:
    """한 구간이라도 정한 횟수에서 하나 모자라면 고르지 않는다."""
    moves = {ONE_HOP_PARTNER: (5, 5), UNKNOWN_PARTNER: (5, 5)}
    full = _create_made(moves)
    assert [trial.chosen for trial in _study(full).trials] == [0.3, 1, 0.2]
    short = _create_made(moves, skipped_day=1 + skipped_half * HALF)
    study = _study(short)
    assert [trial.chosen for trial in study.trials] == [None] * 3
    for name in (MAX_HOPS, SUPPLY_UNKNOWN):
        assert study.learned[name] == getattr(Parameters(), name)


def test_later_value_is_chosen_with_the_ones_before_it() -> None:
    """한 칸으로 정했으면, 굵기를 고를 때도 한 칸만 간다."""
    moves = {ONE_HOP_PARTNER: (5, 4), UNKNOWN_PARTNER: (3, 3)}
    study = _study(_create_made(moves, hop_decay=0.6))
    scale, hops, unknown = study.trials
    assert [trial.name for trial in study.trials] == [
        SUPPLY_SCALE,
        MAX_HOPS,
        SUPPLY_UNKNOWN,
    ]
    # 첫째는 시작값으로 겨루고, 그 뒤로는 못 정한 것만 지금 값을 쓴다
    assert scale.others[HOP_DECAY] == 0.5
    assert hops.others[HOP_DECAY] == unknown.others[HOP_DECAY] == 0.6
    assert hops.others[SUPPLY_UNKNOWN] == 0.1
    assert unknown.others[MAX_HOPS] == 1
    assert unknown.practice.hits[0.1] == hops.practice.hits[1] == 5
    assert unknown.practice.hits[0.2] == 5 + 3


def test_both_values_are_proposed_when_they_beat_equal_values() -> None:
    moves = {ONE_HOP_PARTNER: (5, 4), UNKNOWN_PARTNER: (3, 3)}
    study = _study(_create_made(moves))
    assert study.contest.hits[EQUAL] == 0
    assert study.contest.hits[OURS] == 4 + 3
    assert study.proposal.values == {MAX_HOPS: 1, SUPPLY_UNKNOWN: 0.2}


def test_new_values_that_only_tie_with_equal_values_are_thrown_away() -> None:
    """연습에서 나아 골랐지만, 모의고사에서는 똑같은 값과 비겼다."""
    moves = {ONE_HOP_PARTNER: (5, 0), UNKNOWN_PARTNER: (3, 0)}
    study = _study(_create_made(moves))
    assert (study.learned[MAX_HOPS], study.learned[SUPPLY_UNKNOWN]) == (1, 0.2)
    assert study.contest.hits[EQUAL] == study.contest.hits[OURS] == 0
    assert study.proposal.values == {}


def test_all_five_values_go_back_when_they_do_not_beat_equal_values() -> None:
    """앞서 승인해 쓰던 것도 다섯 모두 시작값으로 되돌리자고 한다."""
    start = Parameters()
    used = {
        KIND_VALUE: {**start.relation_kind_value, SUPPLY: 0.9},
        HOP_DECAY: 0.7,
        SUPPLY_SCALE: 0.5,
        MAX_HOPS: 1,
        SUPPLY_UNKNOWN: 0.2,
    }
    study = _study(_create_made({}, **used))
    assert not study.contest.is_ours_ahead()
    assert study.proposal.values == {
        name: getattr(start, name) for name in LEARNED_NAMES
    }
    assert set(study.proposal.values) == set(used)


def test_every_tried_value_is_recorded() -> None:
    """떨어진 값도, 그때 함께 쓴 나머지 값도 적는다."""
    moves = {ONE_HOP_PARTNER: (5, 4), KNOWN_PARTNER: (3, 3)}
    materials = _create_made(moves)
    records = create_study_experiments(materials, _study(materials))
    found = {(item.what, item.period): item for item in records}
    hops = found[WHAT_MAX_HOPS, "연습"]
    assert hops.result == {"hits": {"1": 5 + 3, "2": 3}}
    assert (hops.values["tried"], hops.values["now"]) == ([1, 2], 2)
    unknown = found[WHAT_UNKNOWN, "모의고사"]
    assert unknown.result["hits"] == {
        "0.05": 4 + 3,
        "0.1": 4 + 3,
        "0.2": 4,
        "0.3": 4,
    }
    assert unknown.values["others"][MAX_HOPS] == 1
    assert unknown.count == EVENT_COUNT


def test_real_exam_uses_all_five_values() -> None:
    """지어낸 2025년. 제안에 없는 값은 지금 쓰는 값이다."""
    moves = {ONE_HOP_PARTNER: (5, 4), UNKNOWN_PARTNER: (3, 3)}
    first_day = date(2025, 6, 1)
    assert REAL_PERIOD.first_day <= first_day
    made = _create_made(moves, first_day=first_day, hop_decay=0.6)
    proposal = create_study_experiments(made, _study(made))[-1]
    # 저녁에 거래된 종목을 모르면 마지막 시험을 보지 못한다
    real = replace(
        made, is_made_up=False, evening_codes=frozenset({"990000"})
    )
    exam = take_real_exam(real, proposal)
    assert exam.learned == {
        KIND_VALUE: Parameters().relation_kind_value,
        HOP_DECAY: 0.6,
        SUPPLY_SCALE: 0.3,
        MAX_HOPS: 1,
        SUPPLY_UNKNOWN: 0.2,
    }
    assert exam.contest.hits[EQUAL] == 0
    assert exam.contest.hits[OURS] > 0


def test_v17_measure_shows_and_saves_both_values(
    kit: BuildKit, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """명령을 처음부터 끝까지 돌린다. 아무것도 바뀌지 않고 승인도 안 된다."""
    moves = {ONE_HOP_PARTNER: (5, 4), UNKNOWN_PARTNER: (3, 3)}
    materials = _create_made(moves)
    monkeypatch.setattr(
        measure_commands, "read_materials", lambda *_: materials
    )
    kit.clock.set(materials.at)
    kit.workspace.close()

    def review(*arguments: str) -> str:
        lines = run_review(
            kit.connection, FixedPrices(), tmp_path, arguments
        )
        return "\n".join(lines)

    shown = review("measure")
    head = "맞힌 수(연습 12건/모의고사 12건)"
    assert f"max_hops: {head} 1: 5.0/4.0, 2: 0.0/0.0 → 1" in shown
    assert (
        f"supply_unknown_strength: {head} 0.05: 5.0/4.0, 0.1: 5.0/4.0, "
        "0.2: 8.0/7.0, 0.3: 8.0/7.0 → 0.2"
    ) in shown
    (proposal,) = read_experiments(kit.connection, WHAT_PROPOSAL)
    assert proposal.values["values"] == {MAX_HOPS: 1, SUPPLY_UNKNOWN: 0.2}
    waiting = review("list").split("[제안]")[1]
    assert MAX_HOPS in waiting and SUPPLY_UNKNOWN in waiting
    with pytest.raises(GraphError, match="made-up data"):
        review("approve", str(proposal.number), "--by", "가상", "--why", "시험")
    kit.restart()
    used = kit.graph.parameters.find(now())
    assert (used.max_hops, used.supply_unknown_strength) == (2, 0.1)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("max_hops_choices", [1, 1.5]),
        ("max_hops_choices", [0, 1]),
        ("supply_unknown_choices", [0, 0.1]),
        ("supply_unknown_choices", [0.1, 1.1]),
    ],
)
def test_wrong_choices_are_refused(name: str, value: Sequence[float]) -> None:
    """0은 있는 관계를 없애는 셈이라 해 보지 않는다."""
    with pytest.raises(GraphError, match=name):
        check_value(name, value)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_COMPANY_COUNT = 8
_SUBJECTS = (0, 4)
# 관계의 쓸모는 재지 못하게 해서, 보려는 두 값만 달라진다
_SMALL = {
    "relation_pass_count": 1_000_000,
    "benchmark_event_count": EVENT_COUNT,
    "benchmark_pick_count": 2,
}


def _create_made(
    moves: dict[int, tuple[int, int]],
    *,
    lines: Sequence[MadeLine] = LINES,
    first_day: date = date(2026, 3, 1),
    skipped_day: int | None = None,
    **values: object,
) -> Materials:
    """`moves`는 회사마다 연습과 모의고사에서 크게 움직인 날수다.

    `skipped_day`에는 회사 0의 소식이 없다.
    """
    count = 1 + 2 * HALF
    days = [first_day + timedelta(days=i) for i in range(count)]
    big_moves = np.zeros((count, _COMPANY_COUNT))
    for company, half_counts in moves.items():
        for half, moved in enumerate(half_counts):
            start = 1 + half * HALF
            big_moves[start : start + moved, company] = 1
    has_disclosed = np.zeros(big_moves.shape, bool)
    has_disclosed[1:, _SUBJECTS] = True
    events = [
        MadeEvent(find_day_start(days[i]) + 8 * HOUR, subjects=(subject,))
        for i in range(1, count)
        for subject in _SUBJECTS
        if (i, subject) != (skipped_day, 0)
    ]
    return create_materials(
        days,
        big_moves,
        lines,
        events,
        has_disclosed=has_disclosed,
        parameters=Parameters(**{**_SMALL, **values}),
    )


def _study(materials: Materials) -> Study:
    last_day = materials.records.stock_days.days[-1]
    plan = plan_made_up_study(materials.records, last_day)
    return run_study(materials, plan)


def _find_trial(study: Study, name: str) -> ValueTrial:
    return next(trial for trial in study.trials if trial.name == name)
