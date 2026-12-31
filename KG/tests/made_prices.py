"""지어낸 하루 봉. 진짜 주가가 아니다. 씨앗이 같으면 늘 같다."""

from collections.abc import Sequence
from datetime import date, timedelta

import numpy as np

from knowledge_graph.prices.daily_prices import DailyRow


def create_days(first: date, last: date) -> list[date]:
    """주말만 뺀다. 공휴일은 시험에 필요하지 않다."""
    count = (last - first).days + 1
    days = [first + timedelta(days=i) for i in range(count)]
    return [day for day in days if day.weekday() < 5]


def create_random_rows(
    codes: Sequence[str], days: Sequence[date], seed: int = 1
) -> list[DailyRow]:
    """함께 움직이는 몫과 따로 움직이는 몫을 더한다."""
    random = np.random.default_rng(seed)
    shared = random.normal(0, 0.01, (len(days), 1))
    own = random.normal(0, 0.02, (len(days), len(codes)))
    closes = np.round(10_000 * np.exp(np.cumsum(shared + own, axis=0)))
    volumes = random.integers(1_000, 100_000, (len(days), len(codes)))
    return [
        DailyRow(
            code=code,
            day=day,
            close=int(closes[i, j]),
            prev_close=int(closes[i - 1, j]) if i else None,
            volume=int(volumes[i, j]),
            traded_value=int(closes[i, j] * volumes[i, j]),
        )
        for j, code in enumerate(codes)
        for i, day in enumerate(days)
    ]
