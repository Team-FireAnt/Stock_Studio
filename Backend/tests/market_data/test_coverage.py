"""받은 체결이 채운 구간. 같은 체결을 거르고 빠진 곳을 찾는 바탕이다."""

from __future__ import annotations

import random

import numpy as np

from market_data.coverage import Coverage


def test_matches_a_plain_set_in_any_order() -> None:
    """체결이 뒤섞이고 겹쳐 와도, 받은 번호를 모두 적어 둔 것과 답이 같다."""
    rng = random.Random(1)
    for _ in range(200):
        volumes = [rng.randint(1, 9) for _ in range(30)]
        ends = np.cumsum(volumes).tolist()
        trades = list(zip(ends, volumes, strict=True))
        arrivals = rng.sample(trades, rng.randint(1, len(trades)))
        arrivals += rng.choices(arrivals, k=5)
        rng.shuffle(arrivals)
        covered, seen, filled = Coverage(), set(), set()
        for cum_volume, volume in arrivals:
            assert covered.has(cum_volume) == (cum_volume in seen)
            assert covered.add(cum_volume, volume) == (cum_volume not in seen)
            seen.add(cum_volume)
            filled.update(range(cum_volume - volume + 1, cum_volume + 1))
        assert covered.last == max(seen)
        assert covered.missing == max(seen) - len(filled)
        assert {unit for before, start in covered.holes() for unit in range(before + 1, start + 1)} == set(range(1, max(seen) + 1)) - filled


def test_knows_whether_a_stretch_is_broken() -> None:
    """봉 하나가 온전한지는 그 앞 봉의 끝부터 자기 끝 바로 뒤까지로 안다."""
    covered = Coverage()
    assert not covered.is_broken(0, 0)
    for cum_volume, volume in ((10, 5), (20, 10), (40, 10), (50, 10)):  # 1~5와 21~30이 없다
        covered.add(cum_volume, volume)
    assert covered.is_broken(0, 10)
    assert not covered.is_broken(10, 15)
    assert covered.is_broken(10, 20)  # 바로 뒤가 비었다
    assert covered.is_broken(20, 40)
    assert not covered.is_broken(40, 50)
    covered.add(30, 10)
    assert not covered.is_broken(10, 20) and not covered.is_broken(20, 40)


def test_whole_day_at_once_equals_one_by_one() -> None:
    rng = np.random.default_rng(2)
    volume = rng.integers(1, 50, 5_000)
    cum_volume = np.cumsum(volume)
    keep = rng.random(5_000) > 0.05
    at_once = Coverage.of(cum_volume[keep], volume[keep])
    one_by_one = Coverage()
    for cum, size in zip(cum_volume[keep].tolist(), volume[keep].tolist(), strict=True):
        one_by_one.add(cum, size)
    assert (at_once.starts, at_once.ends) == (one_by_one.starts, one_by_one.ends)


def test_a_full_day_stays_small() -> None:
    covered = Coverage()
    for cum in range(1, 100_001):
        covered.add(cum, 1)
    assert (covered.starts, covered.ends) == ([0], [100_000])
