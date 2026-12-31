"""지어낸 관계 (검증 20).

정정, 해지, 달마다 다시 셈한 점수로 옛 줄이 쌓인 모습까지 만든다. 살아 있는
줄은 100줄에 두세 줄뿐이고 나머지는 모두 옛 줄이다.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np
from made_companies import CompanyPool

from knowledge_graph.kinds import (
    CO_MENTION,
    CO_MOVEMENT,
    OWNERSHIP,
    SUPPLY,
    THEME,
)
from knowledge_graph.moments import DAY, FOREVER, HOUR, find_day_start

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

type Columns = Mapping[str, np.ndarray]


@dataclass(frozen=True)
class RelationSize:
    """그렇게 정한 까닭은 README.md에 있다. `rows`는 옛 줄까지 센 것이다."""

    rows: int = 623_100
    contracts: int = 20_000
    holdings: int = 2_500
    themes: int = 300
    theme_members: int = 6_000
    theme_months: int = 48
    mention_pairs: int = 7_000
    movement_pairs: int = 2_400


class RelationMaker:
    """`now`까지 알려진 관계를 만든다. 회사와 테마는 자리로 적는다."""

    def __init__(
        self,
        random: np.random.Generator,
        pool: CompanyPool,
        size: RelationSize,
        now: int,
    ) -> None:
        self._random = random
        self._pool = pool
        self._size = size
        self._now = now
        self.theme_members = self._choose_theme_members()

    def create(self) -> dict[str, Columns]:
        """종류마다. 같이 움직임의 오래된 줄을 덜어 줄 수를 맞춘다."""
        made = {
            SUPPLY: self._create_contracts(),
            OWNERSHIP: self._create_holdings(),
            THEME: self._create_themes(),
            CO_MENTION: self._create_mentions(),
        }
        rest = self._size.rows - sum(map(_count, made.values()))
        return {**made, CO_MOVEMENT: self._create_movements(rest)}

    def _choose_theme_members(self) -> list[np.ndarray]:
        """테마마다 속한 회사. 큰 테마는 몇 개뿐이다."""
        sizes = self._random.lognormal(0.0, _THEME_SPREAD, self._size.themes)
        sizes *= self._size.theme_members / sizes.sum()
        counts = np.clip(sizes.round(), _MIN_MEMBERS, _MAX_MEMBERS)
        return [
            self._pool.choose_members(int(count), _THEME_SLOPE)
            for count in counts
        ]

    def _create_contracts(self) -> Columns:
        """파는 회사는 고르고, 사는 회사는 큰 곳에 몰린다."""
        count = self._size.contracts
        sellers, buyers = self._choose_pairs(count, _SELLER_SLOPE, 1.0)
        signed_at = self._choose_moments(count, _FIRST_CONTRACT_DAY)
        ends_at = _find_start(signed_at) + self._choose_periods(count)
        corrections = self._random.geometric(1 - _CORRECTION_RATE, count) - 1
        is_ended = self._random.random(count) < _TERMINATION_RATE
        versions = self._create_versions(
            signed_at, 1 + corrections + is_ended, _CORRECTION_GAP
        )
        relation = versions["relation"]
        strength, back = self._weigh_contracts(sellers, buyers, relation)
        return {
            **versions,
            "is_active": ~(is_ended[relation] & versions["is_last"]),
            "starts_at": _find_start(signed_at)[relation],
            "ends_at": ends_at[relation],
            "from_company": sellers[relation],
            "to_company": buyers[relation],
            "strength": strength,
            "strength_back": back,
        }

    def _weigh_contracts(
        self, sellers: np.ndarray, buyers: np.ndarray, relation: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """명세 7.2의 굵기. 정정하면 금액이 조금 바뀐다."""
        count, sales = len(sellers), self._pool.sales
        shares = self._random.lognormal(_AMOUNT_CENTER, 0.8, count)
        shares = np.maximum(shares, _MIN_AMOUNT)[relation]
        shares *= self._random.uniform(0.9, 1.1, len(relation))
        ratio = (sales[sellers] / sales[buyers])[relation]
        is_unknown = (self._random.random(count) < _UNKNOWN_RATE)[relation]
        return (
            np.where(is_unknown, np.nan, np.minimum(1, shares * ratio)),
            np.where(is_unknown, np.nan, np.minimum(1, shares)),
        )

    def _create_holdings(self) -> Columns:
        """보고서가 나올 때마다 지분율이 조금씩 바뀐다."""
        count = self._size.holdings
        holders, held = self._choose_pairs(count, _HOLDER_SLOPE, 0.0)
        first = self._choose_moments(count, _FIRST_CONTRACT_DAY)
        lengths = 1 + self._random.poisson(_REPORT_COUNT, count)
        versions = self._create_versions(first, lengths, _REPORT_GAP)
        relation = versions["relation"]
        is_ended = self._random.random(count) < _SOLD_RATE
        shares = 0.05 + self._random.beta(1.2, 3.0, count) * 0.6
        noise = self._random.normal(0, 0.005, len(relation))
        strength = np.clip(shares[relation] + noise, 0.05, 1.0)
        return {
            **versions,
            "is_active": ~(is_ended[relation] & versions["is_last"]),
            "from_company": holders[relation],
            "to_company": held[relation],
            "strength": strength,
            "strength_back": strength,
        }

    def _create_themes(self) -> Columns:
        """속한 회사마다 매달 새 점수. 드물게 나중에 들어오거나 빠진다."""
        themes = np.repeat(
            np.arange(len(self.theme_members)),
            [len(members) for members in self.theme_members],
        )
        count, months = len(themes), self._size.theme_months
        is_late = self._random.random(count) < _MOVED_RATE
        is_ended = self._random.random(count) < _MOVED_RATE
        middle = self._random.integers(1, months - 1, (2, count))
        first = np.where(is_late, middle.min(0), 0)
        last = np.where(is_ended, middle.max(0) + 1, months)
        rows = self._create_months(first, last, months)
        scores = self._random.normal(0.4, 0.2, count)
        is_unknown = self._random.random(count) < _UNKNOWN_RATE
        scores[is_unknown] = np.nan
        relation = rows["relation"]
        noise = self._random.normal(0, _MONTH_NOISE, len(relation))
        strength = np.clip(scores[relation] + noise, -0.3, 0.95)
        return {
            **rows,
            "from_company": np.concatenate(self.theme_members)[relation],
            "to_theme": themes[relation],
            "strength": strength,
            "strength_back": strength,
        }

    def _create_mentions(self) -> Columns:
        """함께 나올 때마다 바뀌고, 60일 동안 함께 안 나오면 끝난다."""
        count = self._size.mention_pairs
        pairs = np.sort(self._choose_pairs(count, _NEWS_SLOPE, 0.5), axis=0)
        first = self._choose_moments(count, _FIRST_NEWS_DAY)
        lengths = 2 + self._random.poisson(_MENTION_COUNT, count)
        versions = self._create_versions(first, lengths, _MENTION_GAP)
        relation = versions["relation"]
        shares = self._random.beta(1.5, 3.0, len(relation))
        return {
            **versions,
            "is_active": ~versions["is_last"],
            "from_company": pairs[0][relation],
            "to_company": pairs[1][relation],
            "strength": shares,
            "strength_back": shares,
        }

    def _create_movements(self, row_count: int) -> Columns:
        """매달 다시 셈한다. 정확히 `row_count`줄이 되게 옛 줄을 던다."""
        live = self._size.movement_pairs
        months = row_count // live + _SPARE_MONTHS
        count = live * months // _MOVEMENT_MONTHS
        pairs = np.sort(self._choose_similar_pairs(count), axis=0)
        first = self._random.integers(-_MOVEMENT_MONTHS, months, count)
        last = first + self._random.geometric(1 / _MOVEMENT_MONTHS, count)
        first, last = np.maximum(first, 0), np.minimum(last, months)
        rows = self._create_months(first, last, months)
        relation = rows["relation"]
        scores = 0.6 + self._random.exponential(0.07, count)
        noise = self._random.normal(0, 0.03, len(relation))
        strength = np.clip(scores[relation] + noise, 0.6, 0.95)
        columns = {
            **rows,
            "from_company": pairs[0][relation],
            "to_company": pairs[1][relation],
            "strength": strength,
            "strength_back": strength,
        }
        kept = np.argsort(rows["known_at"], kind="stable")[-row_count:]
        return {name: column[kept] for name, column in columns.items()}

    def _choose_similar_pairs(self, count: int) -> np.ndarray:
        """열에 일곱은 같은 테마의 두 회사, 나머지는 아무 두 회사다."""
        pairs = np.array(self._choose_pairs(count, 0.3, 0.3))
        sizes = np.array([len(members) for members in self.theme_members])
        themes = self._random.choice(
            len(sizes), count, p=sizes / sizes.sum()
        )
        for i in np.flatnonzero(self._random.random(count) < 0.7):
            members = self.theme_members[themes[i]]
            pairs[:, i] = self._random.choice(members, 2, replace=False)
        return pairs

    def _choose_pairs(
        self, count: int, first_slope: float, second_slope: float
    ) -> tuple[np.ndarray, np.ndarray]:
        """같은 회사끼리 짝이 되면 뒤쪽을 옆 회사로 바꾼다."""
        first = self._pool.choose(count, first_slope)
        second = self._pool.choose(count, second_slope)
        is_same = first == second
        second[is_same] = (second[is_same] + 1) % len(self._pool)
        return first, second

    def _choose_moments(self, count: int, first_day: date) -> np.ndarray:
        """첫날부터 지금까지 고르게. 아침 8시부터 저녁 6시 사이다."""
        first = find_day_start(first_day)
        days = self._random.integers(0, (self._now - first) // DAY, count)
        times = self._random.integers(8 * HOUR, 18 * HOUR, count)
        return first + days * DAY + times

    def _choose_periods(self, count: int) -> np.ndarray:
        """계약 기간. 가운데가 1년이고 두 달부터 다섯 해까지다."""
        days = self._random.lognormal(np.log(365), 0.6, count)
        return np.clip(days, 60, 1_825).astype(np.int64) * DAY

    def _create_versions(
        self, first: np.ndarray, lengths: np.ndarray, mean_gap: int
    ) -> dict[str, np.ndarray]:
        """처음 안 뒤로 아무 때나 새 줄이 온다. 지금보다 뒤의 것은 없다."""
        relation = np.repeat(np.arange(len(lengths)), lengths)
        order = _count_within(lengths)
        gaps = self._random.exponential(mean_gap, len(relation))
        gaps = np.where(order == 0, 0, gaps.astype(np.int64) + HOUR)
        waited = np.cumsum(gaps)
        starts = np.cumsum(lengths) - lengths
        known_at = first[relation] + waited - waited[starts][relation]
        is_known = known_at <= self._now
        return {
            "relation": relation[is_known],
            "known_at": known_at[is_known],
            "is_last": (order == lengths[relation] - 1)[is_known],
        }

    def _create_months(
        self, first: np.ndarray, last: np.ndarray, months: int
    ) -> dict[str, np.ndarray]:
        """`first`달부터 `last`달 전까지. 그 뒤에 끝난 줄이 하나 붙는다."""
        moments = _list_month_starts(self._now, months)
        lengths = last - first + (last < months)
        lengths[last <= first] = 0
        relation = np.repeat(np.arange(len(lengths)), lengths)
        month = first[relation] + _count_within(lengths)
        return {
            "relation": relation,
            "known_at": moments[month],
            "is_active": month < last[relation],
        }


def merge_kinds(
    made: Mapping[str, Columns], kinds: Sequence[str]
) -> dict[str, np.ndarray]:
    """종류마다 따로 센 관계의 번호를 겹치지 않게 하고 하나로 잇는다."""
    parts, offset = [], 0
    for kind, columns in made.items():
        count = _count(columns)
        parts.append(
            {
                "to_company": np.full(count, -1),
                "to_theme": np.full(count, -1),
                "starts_at": columns["known_at"],
                "ends_at": np.full(count, FOREVER),
                **columns,
                "relation": columns["relation"] + offset,
                "kind": np.full(count, kinds.index(kind)),
            }
        )
        offset += int(columns["relation"].max()) + 1
    return {
        name: np.concatenate([part[name] for part in parts])
        for name in parts[0]
        if name != "is_last"
    }


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_FIRST_CONTRACT_DAY = date(2015, 1, 2)
_FIRST_NEWS_DAY = date(2026, 1, 1)
# 회사를 고를 때 큰 곳으로 얼마나 쏠리는지. 사는 회사는 1.0이다.
_SELLER_SLOPE = 0.3
_HOLDER_SLOPE = 0.6
_THEME_SLOPE = 0.3
_NEWS_SLOPE = 0.8
_CORRECTION_RATE = 0.25
_CORRECTION_GAP = 60 * DAY
_TERMINATION_RATE = 0.03
# 계약 금액을 파는 회사의 매출과 supply_strength_scale로 나눈 값
_AMOUNT_CENTER = np.log(0.4)
_MIN_AMOUNT = 0.17
_UNKNOWN_RATE = 0.05
_REPORT_COUNT = 11
_REPORT_GAP = 90 * DAY
_SOLD_RATE = 0.4
_THEME_SPREAD = 0.7
_MIN_MEMBERS = 4
_MAX_MEMBERS = 120
_MOVED_RATE = 0.1
_MONTH_NOISE = 0.06
_MENTION_COUNT = 4
_MENTION_GAP = 12 * DAY
# 짝 하나가 이어지는 평균 달수와, 줄 수를 맞추려고 더 만드는 달수
_MOVEMENT_MONTHS = 14
_SPARE_MONTHS = 12


def _count(columns: Columns) -> int:
    return len(columns["known_at"])


def _find_start(moments: np.ndarray) -> np.ndarray:
    """그날 한국 시각 0시."""
    zone = 9 * HOUR
    return (moments + zone) // DAY * DAY - zone


def _count_within(lengths: np.ndarray) -> np.ndarray:
    """묶음마다 0부터 다시 센 순서."""
    starts = np.cumsum(lengths) - lengths
    return np.arange(lengths.sum()) - np.repeat(starts, lengths)


def _list_month_starts(now: int, months: int) -> np.ndarray:
    """지금까지 `months`번의 월초. 장이 열리기 전에 셈한 것으로 친다."""
    last = np.datetime64(now + 9 * HOUR, "us").astype("datetime64[M]")
    starts = np.arange(last - months + 1, last + 1).astype("datetime64[us]")
    return starts.astype(np.int64) - HOUR
