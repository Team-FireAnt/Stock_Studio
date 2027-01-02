"""관계 점수(명세 7.7). 답을 손으로 셀 수 있는 작은 자료다 (검증 1, 4)."""

from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import replace
from datetime import date

import numpy as np
import pytest
from made_graph import MadeLine, create_graph
from made_study import create_made_closes, create_made_news

from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.nodes import Company
from knowledge_graph.kinds import (
    CO_MOVEMENT,
    KIND_CHECKING,
    KIND_FAILED,
    KIND_PASSED,
    OWNERSHIP,
    SAME_CUSTOMER,
    SUPPLY,
    THEME,
)
from knowledge_graph.measuring.kind_result import (
    judge_relation,
    measure_kinds,
)
from knowledge_graph.measuring.news_days import NewsDays
from knowledge_graph.measuring.partners import find_partners
from knowledge_graph.measuring.periods import PRACTICE, Period
from knowledge_graph.measuring.relation_gap import (
    EventGap,
    GapSummary,
    Records,
    collect_event_gaps,
    find_triggers,
    summarize_gaps,
)
from knowledge_graph.measuring.stock_days import (
    StockDays,
    calculate_market_caps,
    create_stock_days,
)
from knowledge_graph.moments import HOUR, find_day_start
from knowledge_graph.parameters import Parameters
from knowledge_graph.prices.daily_prices import DailyRow, create_daily_prices
from knowledge_graph.prices.market_moves import MarketMoves
from knowledge_graph.trading_calendar import find_day_close

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

DAYS = (date(2026, 6, 1), date(2026, 6, 2), date(2026, 6, 3), date(2026, 6, 4))
PERIOD = Period(PRACTICE, DAYS[0], DAYS[-1])
# 회사 0이 1과 2에 이어져 있고, 3과 테마가 같다. 4~7은 아무 사이도 아니다.
LINES = (
    MadeLine(SUPPLY, 0, 1, 0.5),
    MadeLine(SUPPLY, 2, 0, 0.5),
    MadeLine(THEME, 0, 0, 1.0),
    MadeLine(THEME, 3, 0, 1.0),
)
BIG = ("00000000", "11011000", "00100011", "00000000")
RANDOM_KINDS = (SUPPLY, OWNERSHIP, THEME, CO_MOVEMENT)


def test_gap_is_linked_rate_minus_similar_rate() -> None:
    """공급 상대 둘 가운데 하나, 나머지 넷 가운데 하나가 크게 움직였다."""
    records = _create_records(LINES, BIG)
    gaps = _collect(records)
    assert gaps[SUPPLY] == [EventGap(1, 50.0, 25.0)]
    assert gaps[THEME] == [EventGap(1, 100.0, 25.0)]
    assert set(gaps) == {SUPPLY, THEME}


def test_next_day_is_counted_apart() -> None:
    """다음 날은 2가 움직였고, 나머지 넷 가운데 둘이 움직였다."""
    gaps = _collect(_create_records(LINES, BIG), day_offset=1)
    assert gaps[SUPPLY] == [EventGap(2, 50.0, 50.0)]
    assert gaps[THEME] == [EventGap(2, 0.0, 50.0)]


@pytest.mark.parametrize(
    ("known_at", "expected"),
    [
        (find_day_close(DAYS[0]) - 1, (200 / 3, 0)),
        (find_day_close(DAYS[0]), (50, 0)),
        (find_day_close(DAYS[1]) + 1, (50, 25)),
    ],
)
def test_v1_gap_uses_relations_known_before_that_day(
    known_at: int, expected: tuple[float, float]
) -> None:
    """앞 장이 끝난 뒤에 안 관계는 그날의 소식이라 어느 쪽에도 넣지 않는다."""
    line = MadeLine(SUPPLY, 0, 4, 0.5, known_at=known_at)
    (gap,) = _collect(_create_records((*LINES, line), BIG))[SUPPLY]
    assert (gap.linked_rate, gap.other_rate) == pytest.approx(expected)


def test_partner_with_own_news_is_left_out() -> None:
    records = _create_records(LINES, BIG, news=[(1, 2)])
    assert _collect(records)[SUPPLY] == [EventGap(1, 100.0, 25.0)]
    later = _create_records(LINES, BIG, news=[(1, 2), (2, 1)])
    assert SUPPLY not in _collect(later, day_offset=1)


def test_company_with_unknown_move_or_bundle_is_left_out() -> None:
    """모르는 것을 0으로 세지 않는다. 1은 움직임을, 4는 묶음을 모른다."""
    big = ("00000000", "1?011000", "00000000", "00000000")
    records = _create_records(LINES, big, bundles=[0, 0, 0, 0, -1, 0, 0, 0])
    assert _collect(records)[SUPPLY] == [EventGap(1, 0.0, 0.0)]


def test_partner_is_compared_inside_its_own_bundle() -> None:
    """1은 4, 5와 같은 묶음이고 2는 6, 7과 같은 묶음이다."""
    records = _create_records(LINES, BIG, bundles=[0, 1, 2, 0, 1, 1, 2, 2])
    gaps = _collect(records)
    assert gaps[SUPPLY] == [EventGap(1, 50.0, 25.0)]
    assert THEME not in gaps


def test_events_are_counted_not_pairs() -> None:
    """상대가 둘이어도, 하루에 공시를 두 번 내도 사건은 하나다."""
    records = _create_records(LINES, BIG)
    result = measure_kinds(records, records, PERIOD, [SUPPLY], 1.96)[SUPPLY]
    assert (result.same_day.count, result.same_day.gap) == (1, 25.0)
    assert (result.next_day.count, result.next_day.gap) == (1, 0.0)
    assert result.same_day.low is None


def test_pairs_with_only_one_relation_are_counted_apart() -> None:
    line = MadeLine(CO_MOVEMENT, 0, 1, 0.9)
    records = _create_records((*LINES, line), BIG)
    kinds = [SUPPLY, CO_MOVEMENT]
    result = measure_kinds(records, records, PERIOD, kinds, 1.96)
    assert result[SUPPLY].same_day.linked_rate == 50
    assert result[SUPPLY].same_day_only.linked_rate == 0
    assert result[CO_MOVEMENT].same_day.linked_rate == 100
    assert result[CO_MOVEMENT].same_day_only.count == 0


def test_partners_are_found_in_both_directions() -> None:
    lines = (
        MadeLine(SUPPLY, 0, 1, 0.5),
        MadeLine(SUPPLY, 2, 1, 0.5),
        MadeLine(SUPPLY, 1, 3, 0.5),
        MadeLine(OWNERSHIP, 4, 0, 0.3),
        MadeLine(OWNERSHIP, 0, 5, 0.3),
    )
    found = find_partners(create_graph(lines), 0, 10)
    listed = {kind: found[kind].tolist() for kind in found}
    assert listed == {
        SUPPLY: [1],
        OWNERSHIP: [4, 5],
        THEME: [],
        SAME_CUSTOMER: [2],
    }


def test_next_day_never_reads_the_next_period() -> None:
    """구간의 마지막 날에 난 일은 다음 날을 세지 않는다."""
    records = _create_records(LINES, BIG)
    period = Period(PRACTICE, DAYS[0], DAYS[1])
    assert len(find_triggers(records, period)) == 1
    assert find_triggers(records, period, day_offset=1) == []


def test_summary_counts_same_day_events_together() -> None:
    """이틀에 두 건씩이고 하루 안에서는 값이 같다. 사실상 두 번 센 것이다."""
    gaps = [_create_gap(day, gap) for day, gap in _SAME_DAY_GAPS]
    summary = summarize_gaps(gaps, width=2)
    assert (summary.count, summary.gap) == (4, 20)
    assert (summary.low, summary.high) == pytest.approx((0, 40))
    alone = [_create_gap(day, gap) for day, gap in enumerate((10, 30))]
    summary = summarize_gaps(alone, width=2)
    assert (summary.low, summary.high) == pytest.approx((0, 40))


@pytest.mark.parametrize(
    ("practice", "mock", "status"),
    [
        ((400, 5, 1, 9), (400, 3, 0.1, 6), KIND_PASSED),
        ((400, 5, 1, 9), (299, 5, 1, 9), KIND_CHECKING),
        ((400, 5, 1, 9), (400, 2.9, 1, 5), KIND_CHECKING),
        ((400, 5, 1, 9), (400, 5, 0, 10), KIND_CHECKING),
        ((400, 5, 1, 9), (400, 1, -0.9, 2.9), KIND_FAILED),
        ((299, 1, -0.9, 2.9), (299, 1, -0.9, 2.9), KIND_CHECKING),
        ((0, None, None, None), (400, 5, 1, 9), KIND_CHECKING),
    ],
)
def test_relation_must_pass_in_both_periods(
    practice: tuple, mock: tuple, status: str
) -> None:
    """300번, 3점, 낮게 잡은 값이 0보다 큼."""
    summaries = [
        GapSummary(count, gap=gap, low=low, high=high)
        for count, gap, low, high in (practice, mock)
    ]
    assert judge_relation(summaries, Parameters()) == status


def test_v4_big_move_needs_enough_known_days() -> None:
    """앞선 네 날과 견준다. 거래가 없던 날은 건너뛰고 0으로 치지 않는다."""
    nan = np.nan
    excess = np.array(
        [
            [1.0, 1.0, nan],
            [-1.0, nan, 1.0],
            [2.0, -1.0, -1.0],
            [-2.0, 2.0, 2.0],
            [2.1, -2.0, -2.0],
            [2.0, -2.1, nan],
        ]
    )
    made = _create_made_days(excess, day_count=4)
    expected = [
        [nan, nan, nan],
        [nan, nan, nan],
        [nan, nan, nan],
        [nan, nan, nan],
        [1.0, nan, nan],
        [0.0, 1.0, nan],
    ]
    np.testing.assert_array_equal(made.big_moves, expected)


def test_v1_bundle_is_made_from_the_day_before() -> None:
    """그날 값이 오른 것으로 그날의 묶음을 바꾸지 않는다."""
    excess = np.tile([[1.0], [-1.0]], (3, 4)) * np.array([1, 1, 5, 5])
    caps = np.tile([1.0, 9.0, 1.0, 9.0], (6, 1))
    before = _create_made_days(excess, day_count=2, caps=caps, groups=2)
    assert before.bundles[-1].tolist() == [0, 2, 1, 3]
    caps[-1] = [9.0, 1.0, 9.0, 1.0]
    after = _create_made_days(excess, day_count=2, caps=caps, groups=2)
    assert after.bundles[-1].tolist() == [0, 2, 1, 3]


def test_company_without_share_count_has_no_bundle() -> None:
    day = date(2026, 6, 1)
    codes = ("990000", "990001")
    rows = [DailyRow(code, day, 10, None, 1, 1) for code in codes]
    companies = create_graph((), company_count=3).companies.nodes
    caps = calculate_market_caps(
        create_daily_prices(rows), {"990000": 7}, companies
    )
    np.testing.assert_array_equal(caps, [[70, np.nan, np.nan]])


@pytest.mark.parametrize("day_offset", [0, 1])
@pytest.mark.parametrize("is_old_rule", [False, True])
def test_gap_matches_a_slow_count_from_the_spec(
    day_offset: int, is_old_rule: bool
) -> None:
    """명세를 그대로 옮긴 느린 셈과, 아무렇게나 만든 자료에서 견준다."""
    records = replace(
        _create_random_records(np.random.default_rng(7)),
        is_old_rule=is_old_rule,
    )
    gaps = _list_values(_collect(records, day_offset))
    expected = _list_values(_count_slowly(records, day_offset))
    assert list(gaps) == list(expected)
    np.testing.assert_allclose(list(gaps.values()), list(expected.values()))
    counts = Counter(kind for kind, _, _ in gaps)
    assert min(counts[kind] for kind in (*RANDOM_KINDS, SAME_CUSTOMER)) > 30


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_SAME_DAY_GAPS = ((0, 10), (0, 10), (1, 30), (1, 30))


def _create_records(
    lines: Sequence[MadeLine],
    big: Sequence[str],
    news: Iterable[tuple[int, int]] = (),
    bundles: Sequence[int] = (0,) * 8,
) -> Records:
    """`big`은 날마다 한 줄이다. 1이면 크게 움직인 것, ?면 모름이다.

    공시는 두 번째 날에 회사 0만 냈다.
    """
    shape = (len(big), 8)
    has_disclosed, has_news = np.zeros((2, *shape), bool)
    has_disclosed[1, 0] = has_news[1, 0] = True
    for day, company in news:
        has_news[day, company] = True
    moves = [[_BIG_CODES[letter] for letter in row] for row in big]
    return Records(
        graph=create_graph(lines),
        stock_days=StockDays(
            DAYS, np.array(moves), np.tile(np.array(bundles), (shape[0], 1))
        ),
        news_days=create_made_news(DAYS, has_disclosed, has_news),
    )


_BIG_CODES = {"0": 0.0, "1": 1.0, "?": np.nan}


def _collect(
    records: Records, day_offset: int = 0
) -> dict[str, list[EventGap]]:
    def find_groups(company: int, at: int) -> dict[str, np.ndarray]:
        return find_partners(records.graph, company, at)

    days = records.stock_days.days
    period = Period(PRACTICE, days[0], days[-1])
    return collect_event_gaps(records, period, find_groups, day_offset)


def _create_gap(day: int, gap: float) -> EventGap:
    return EventGap(day, 10 + gap, 10)


def _create_made_days(
    excess: np.ndarray,
    day_count: int,
    caps: np.ndarray | None = None,
    groups: int = 1,
) -> StockDays:
    """위아래로 하루씩을 큰 움직임으로 친다."""
    companies = [
        Company(i, f"가상{i}", None, f"99{i:04d}", "KOSPI", "KR")
        for i in range(excess.shape[1])
    ]
    first = date(2026, 6, 1).toordinal()
    days = tuple(date.fromordinal(first + i) for i in range(len(excess)))
    parameters = Parameters(
        big_move_days=day_count, big_move_tail=0.2, match_groups=groups
    )
    known = np.ones(excess.shape) if caps is None else caps
    moves = MarketMoves(days, excess, excess, known)
    return create_stock_days(moves, known, companies, parameters)


def _create_random_records(random: np.random.Generator) -> Records:
    """관계는 여러 때에 알려지고 끝난다."""
    company_count, day_count = 60, 100
    first = date(2026, 1, 5).toordinal()
    days = tuple(date.fromordinal(first + i) for i in range(day_count))
    lines = [
        _create_random_line(random, company_count, days) for _ in range(150)
    ]
    shape = (day_count, company_count)
    big = (random.random(shape) < 0.3).astype(float)
    big[random.random(shape) < 0.1] = np.nan
    has_disclosed = random.random(shape) < 0.2
    # 앞날이 없는 첫날은 실제로도 크게 움직였는지 알 수 없다
    big[0] = np.nan
    return Records(
        graph=create_graph(lines, company_count, theme_count=4),
        stock_days=StockDays(days, big, random.integers(-1, 3, shape)),
        news_days=_create_random_news(
            random,
            days,
            has_disclosed,
            has_disclosed | (random.random(shape) < 0.2),
        ),
    )


def _create_random_news(
    random: np.random.Generator,
    days: Sequence[date],
    has_disclosed: np.ndarray,
    has_news: np.ndarray,
) -> NewsDays:
    """날마다 절반쯤만 저녁에 거래할 수 있고, 공시의 절반은 17시에 나왔다.

    저녁에 거래할 수 없던 날 17시의 공시는 다음 날의 것이다.
    """
    made = create_made_news(days, has_disclosed, has_news)
    has_evening = random.random(has_disclosed.shape) < 0.5
    first_filed = dict(made.first_filed)
    for day, company in first_filed:
        filed_on = day if has_evening[day, company] else day - 1
        is_possible = filed_on == day or (
            day > 1 and not has_evening[filed_on, company]
        )
        if is_possible and random.random() < 0.5:
            evening = find_day_start(days[filed_on]) + 17 * HOUR
            first_filed[day, company] = evening
    return replace(
        made,
        closes=create_made_closes(days, has_evening),
        first_filed=first_filed,
    )


def _create_random_line(
    random: np.random.Generator, company_count: int, days: Sequence[date]
) -> MadeLine:
    """사는 회사는 몇 곳뿐이라 같은 고객사를 가진 회사가 여럿 나온다."""
    kind = str(random.choice(RANDOM_KINDS))
    end = int(random.integers(4))
    start = int(random.integers(4, company_count))
    hours = random.integers(0, 24 * len(days), 2)
    known_at = find_day_start(days[0]) + int(hours.min()) * HOUR // 2
    ends_at = known_at + int(hours.max()) * HOUR
    return MadeLine(kind, start, end, 0.5, None, known_at, ends_at + 1)


def _list_values(
    gaps: Mapping[str, Sequence[EventGap]],
) -> dict[tuple[str, int, int], tuple[float, float]]:
    """(종류, 날, 그날의 몇 번째 사건)마다 두 비율."""
    return {
        (kind, gap.day, i): (gap.linked_rate, gap.other_rate)
        for kind in sorted(gaps)
        for i, gap in enumerate(gaps[kind])
    }


def _count_slowly(
    records: Records, day_offset: int
) -> dict[str, list[EventGap]]:
    big, filed = records.stock_days.big_moves, records.news_days.has_disclosed
    events = [
        (place, company)
        for place in range(1, len(big))
        for company in range(big.shape[1])
        if filed[place, company] and big[place, company] == 1
    ]
    found: dict[str, list[EventGap]] = {}
    for place, company in events:
        for kind, gap in _count_event(records, place, company, day_offset):
            found.setdefault(kind, []).append(gap)
    return found


def _count_event(
    records: Records, place: int, company: int, day_offset: int
) -> Iterator[tuple[str, EventGap]]:
    news_days, count = records.news_days, len(records.graph.companies)
    filed_at = news_days.first_filed[place, company]
    starts = [_find_day(news_days, filed_at, item) for item in range(count)]
    days = [start + day_offset for start in starts]
    if max(days) >= len(news_days.has_news):
        return
    opened_at = _find_end(news_days, min(starts) - 1, company) - 1
    ended_at = find_day_close(records.stock_days.days[max(days)])
    before = _list_links(records.graph, company, opened_at)
    after = _list_links(records.graph, company, ended_at)
    linked = {item for _, item in (*before, *after)} | {company}
    noisy = {
        item
        for item in range(count)
        if news_days.has_news[starts[item] : days[item] + 1, item].any()
    }
    left_out = linked if records.is_old_rule else linked | noisy
    for kind in sorted({kind for kind, _ in before}):
        partners = {item for name, item in before if name == kind}
        rates = [
            _count_pair(records.stock_days, days, partner, left_out)
            for partner in partners
            if partner not in noisy
        ]
        known = [rate for rate in rates if rate is not None]
        if known:
            linked_rate, other_rate = 100 * np.mean(known, axis=0)
            yield (
                kind,
                EventGap(
                    place + day_offset, float(linked_rate), float(other_rate)
                ),
            )


def _find_day(news_days: NewsDays, moment: int, company: int) -> int:
    """그 시각 뒤에 그 회사의 하루가 처음 끝나는 날. 없으면 날의 수다."""
    count = len(news_days.has_news)
    return next(
        (
            day
            for day in range(count)
            if moment < _find_end(news_days, day, company)
        ),
        count,
    )


def _find_end(news_days: NewsDays, day: int, company: int) -> int:
    closes = news_days.closes
    if closes.has_evening[day, company]:
        return int(closes.latest[day])
    return int(closes.regular[day])


def _count_pair(
    stock_days: StockDays,
    days: Sequence[int],
    partner: int,
    left_out: set[int],
) -> tuple[float, float] | None:
    """그 상대가 움직였는지와, 같은 날에 잰 같은 묶음의 비율."""
    day = days[partner]
    big, bundles = stock_days.big_moves[day], stock_days.bundles[day]
    if np.isnan(big[partner]) or bundles[partner] < 0:
        return None
    others = [
        big[item]
        for item in range(len(big))
        if item not in left_out
        and days[item] == day
        and bundles[item] == bundles[partner]
    ]
    known = [value for value in others if not np.isnan(value)]
    return (big[partner], sum(known) / len(known)) if known else None


def _list_links(graph: Graph, company: int, at: int) -> set[tuple[str, int]]:
    """줄을 하나하나 읽어 찾은 (종류, 상대)."""
    relations, names = graph.relations, graph.relation_kinds.names
    live = [
        (
            names[relations["kind"][row]],
            int(relations["from_company"][row]),
            int(relations["to_company"][row]),
            int(relations["to_theme"][row]),
        )
        for row in range(len(relations))
        if relations["valid_from"][row] <= at < relations["valid_until"][row]
    ]
    pairs = {(kind, start, end) for kind, start, end, _ in live if end >= 0}
    links = {(kind, end) for kind, start, end in pairs if start == company}
    links |= {(kind, start) for kind, start, end in pairs if end == company}
    themes = {theme for _, start, _, theme in live if start == company}
    links |= {
        (THEME, start)
        for _, start, _, theme in live
        if theme >= 0 and theme in themes
    }
    customers = {
        end for kind, start, end in pairs if (kind, start) == (SUPPLY, company)
    }
    links |= {
        (SAME_CUSTOMER, start)
        for kind, start, end in pairs
        if kind == SUPPLY and end in customers
    }
    return {(kind, item) for kind, item in links if item != company}
