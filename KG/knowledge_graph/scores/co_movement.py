"""같이 움직인 정도와 테마 점수(명세 7.4, 7.5) (검증 4, 11).

둘 다 시장을 뺀 하루 등락률의 상관계수다. 같은 날 함께 움직인 것이지, 한쪽이
다른 쪽을 움직였다는 뜻이 아니다.
"""

from collections.abc import Sequence
from datetime import date

import numpy as np

from knowledge_graph.prices.market_moves import MarketMoves

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def find_window(
    moves: MarketMoves, month_start: date, day_count: int
) -> MarketMoves | None:
    """그달 첫 거래일의 전날까지 `day_count`거래일. 모자라면 None."""
    last = moves.find_first_day(month_start)
    if last < day_count:
        return None
    return moves.cut(last - day_count, last)


def find_complete(window: MarketMoves) -> np.ndarray:
    """하루도 빠지지 않고 거래된 회사의 자리."""
    return np.flatnonzero(~np.isnan(window.excess).any(axis=0))


def calculate_scores(window: MarketMoves) -> np.ndarray:
    """회사 짝마다의 상관계수. 모르면 NaN이다."""
    count = window.excess.shape[1]
    scores = np.full((count, count), np.nan)
    complete = find_complete(window)
    if len(complete) >= 2:
        scores[np.ix_(complete, complete)] = _correlate(
            window.excess[:, complete]
        )
    return np.round(scores, _DIGITS)


def calculate_pair_score(
    window: MarketMoves, first: int, second: int
) -> float | None:
    """두 회사만의 상관계수. 하루라도 거래되지 않은 회사가 있으면 None."""
    moves = window.excess[:, [first, second]]
    if np.isnan(moves).any():
        return None
    score = float(_correlate(moves)[0, 1])
    return None if np.isnan(score) else round(score, _DIGITS)


def calculate_theme_scores(
    window: MarketMoves, members: Sequence[int]
) -> dict[int, float]:
    """그 회사와, 그 회사를 뺀 나머지 평균의 상관계수. 모르는 회사는 뺀다."""
    complete = set(find_complete(window).tolist())
    known = [member for member in members if member in complete]
    if len(known) < 2:
        return {}
    moves = window.excess[:, known]
    others = (moves.sum(axis=1, keepdims=True) - moves) / (len(known) - 1)
    scores = [
        float(_correlate(np.column_stack((moves[:, i], others[:, i])))[0, 1])
        for i in range(len(known))
    ]
    return {
        member: round(score, _DIGITS)
        for member, score in zip(known, scores, strict=True)
        if not np.isnan(score)
    }


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_DIGITS = 4


def _correlate(moves: np.ndarray) -> np.ndarray:
    """하루도 움직이지 않은 회사는 상관계수가 없어 NaN이 된다."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.corrcoef(moves, rowvar=False)
