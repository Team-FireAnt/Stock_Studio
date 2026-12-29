from random import Random

import pytest

from knowledge_graph.price_reaction.excess_return import MissingReason
from knowledge_graph.price_reaction.usual_range import (
    MoveSize,
    UsualRange,
    compare_with_usual,
    create_usual_ranges,
    get_quiet_excesses,
)
from knowledge_graph.tests.price_helpers import create_moves

# 순서를 섞어서, 자리와 크기가 서로 상관없게 한다.
EXCESSES = [(i * 7 % 240 - 120) / 1000 for i in range(240)]


def find_usual_range(excesses, position):
    return create_usual_ranges([*excesses, 0.0])[position]


def test_v19_twelve_days_on_each_side_of_240():
    usual = find_usual_range(EXCESSES, 240)
    sizes = [compare_with_usual(excess, usual) for excess in EXCESSES]
    assert sizes.count(MoveSize.BIG_UP) == 12
    assert sizes.count(MoveSize.BIG_DOWN) == 12


def test_v18_does_not_look_at_the_event_or_later():
    usual = find_usual_range([*EXCESSES, *[0.3] * 9], 240)
    assert usual == find_usual_range(EXCESSES, 240)


def test_v19_looks_back_240_days_only():
    usual = find_usual_range([0.3] * 50 + EXCESSES, 290)
    assert usual == find_usual_range(EXCESSES, 240)


def test_v19_every_position_is_like_sorting_again():
    picker = Random(1)
    excesses = [
        picker.choice([None, picker.randint(-9, 9) / 100])
        for _ in range(900)
    ]
    for position, usual in enumerate(create_usual_ranges(excesses)):
        past = sorted(
            excess for excess in excesses[max(0, position - 240):position]
            if excess is not None
        )
        if len(past) < 120:
            assert usual is None
            continue
        count = len(past) // 20
        assert usual == UsualRange(past[count - 1], past[-count], len(past))


def test_v17_disclosure_and_missing_days_are_not_quiet():
    moves = [*create_moves([0.1, 0.2, 0.3]), MissingReason.NO_PRICE]
    assert get_quiet_excesses(moves, {1}) == [0.1, None, 0.3, None]


@pytest.mark.parametrize("usable, is_known", [(119, False), (120, True)])
def test_v20_too_few_days_is_unknown(usable, is_known):
    excesses = [0.01] * usable + [None] * (240 - usable)
    assert (find_usual_range(excesses, 240) is not None) is is_known


def test_v20_unknown_usual_gives_unknown_size():
    assert compare_with_usual(0.3, None) is MoveSize.UNKNOWN


@pytest.mark.parametrize("excess, expected", [
    (0.05, MoveSize.BIG_UP), (0.049, MoveSize.USUAL),
    (-0.039, MoveSize.USUAL), (-0.04, MoveSize.BIG_DOWN),
])
def test_v19_limits_are_included(excess, expected):
    usual = UsualRange(-0.04, 0.05, 240)
    assert compare_with_usual(excess, usual) is expected
