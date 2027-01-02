"""그날 소식이 있던 회사를 어떻게 세는지(명세 7.7) (검증 1, 4).

회사 0이 1, 2와 거래한다. 3~7은 아무 사이도 아니다. 둘째 날에 0, 2, 3이 크게
움직였다. 답은 모두 손으로 셌다.
"""

from collections.abc import Collection, Sequence
from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np
import pytest
from kit import (
    COMPANIES,
    CONTRACT_TITLE,
    OPENED_AT,
    BuildKit,
    create_contract_fields,
)
from made_graph import MadeLine, create_graph
from made_prices import create_days, create_random_rows
from made_study import (
    MadeEvent,
    create_made_closes,
    create_study_rows,
    parse_moves,
)
from scripted_reader import create_event

from knowledge_graph.clock import now
from knowledge_graph.graph.graph import Graph
from knowledge_graph.kinds import SUPPLY
from knowledge_graph.measuring.day_closes import create_day_closes
from knowledge_graph.measuring.kind_result import PeriodResult, measure_kinds
from knowledge_graph.measuring.materials import Materials, read_materials
from knowledge_graph.measuring.news_days import (
    NewsDays,
    create_news_days,
    create_old_news_days,
)
from knowledge_graph.measuring.periods import PRACTICE, Period
from knowledge_graph.measuring.relation_gap import GapSummary, Records
from knowledge_graph.measuring.same_event import create_same_events
from knowledge_graph.measuring.stock_days import StockDays
from knowledge_graph.moments import HOUR, find_day, find_day_start
from knowledge_graph.prices.daily_prices import FixedPrices
from knowledge_graph.storage.party_rows import (
    SourceParties,
    read_source_parties,
)
from knowledge_graph.storage.source_reader import Filing, read_filings
from knowledge_graph.trading_calendar import find_day_close

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

DAYS = (date(2026, 6, 1), date(2026, 6, 2), date(2026, 6, 3), date(2026, 6, 4))
NOON = find_day_start(DAYS[1]) + 12 * HOUR
LINES = (MadeLine(SUPPLY, 0, 1, 0.5), MadeLine(SUPPLY, 2, 0, 0.5))
BIG = ("00000000", "10110000", "00000000", "00000000")
# 모든 회사의 종가에 저녁 거래가 들어 있다
EVERYONE = tuple(f"99{company:04d}" for company in range(8))
# 회사 0이 낸 사건의 번호와, 1이 낸 사건의 번호
OWN, OTHER = 101, 102


def test_partner_without_news_is_counted() -> None:
    """상대 둘 가운데 하나, 나머지 다섯 가운데 하나가 크게 움직였다."""
    result = _measure([_file(0)])
    assert _get_rates(result.same_day) == (1, 50, 20)
    assert result.same_day_same_event.count == 0


def test_partner_of_the_same_contract_is_counted_apart() -> None:
    """1도 그 계약을 공시했다. 관계 점수에는 조용했던 2만 들어간다."""
    result = _measure(
        [_file(0), _file(1)],
        [_read_filing(0, OWN, [1]), _read_filing(1, OTHER, [0])],
    )
    assert _get_rates(result.same_day) == (1, 100, 20)
    assert _get_rates(result.same_day_same_event) == (1, 0, 20)
    assert _get_rates(result.next_day_same_event) == (1, 0, 0)
    assert _get_rates(result.old_same_day) == (1, 100, 20)


@pytest.mark.parametrize(
    ("own_partners", "other_partners", "is_contract"),
    [
        ([1], [2], True),
        ([2], [0], True),
        ([1], [], True),
        ([], [0], True),
        ([1], [0], False),
    ],
    ids=["다른 계약", "한쪽만 적음", "비공개", "내 쪽이 비공개", "실적"],
)
def test_partner_with_other_or_unknown_news_is_left_out(
    own_partners: list[int], other_partners: list[int], is_contract: bool
) -> None:
    result = _measure(
        [_file(0), _file(1, is_contract=is_contract)],
        [
            _read_filing(0, OWN, own_partners),
            _read_filing(1, OTHER, other_partners),
        ],
    )
    assert _get_rates(result.same_day) == (1, 100, 20)
    assert result.same_day_same_event.count == 0


@pytest.mark.parametrize("is_article", [False, True])
def test_other_news_besides_the_same_contract_leaves_partner_out(
    is_article: bool,
) -> None:
    """같은 날 실적이나 다른 기사도 있으면 무엇에 움직였는지 알 수 없다."""
    earnings = _file(1, is_contract=False, number="earnings")
    result = _measure(
        [_file(0), _file(1), *([] if is_article else [earnings])],
        [_read_filing(0, OWN, [1]), _read_filing(1, OTHER, [0])],
        [MadeEvent(NOON, subjects=(1,))] if is_article else [],
    )
    assert _get_rates(result.same_day) == (1, 100, 20)
    assert result.same_day_same_event.count == 0


@pytest.mark.parametrize("event", [OWN, OTHER])
def test_article_naming_both_fills_in_a_hidden_partner(event: int) -> None:
    result = _measure(
        [_file(0), _file(1)],
        [
            _read_filing(0, OWN, [1]),
            _read_filing(1, OTHER, []),
            _read_article(event, NOON, [0, 1]),
        ],
    )
    assert _get_rates(result.same_day_same_event) == (1, 0, 20)


@pytest.mark.parametrize(
    ("published_at", "parties", "expected"),
    [
        (NOON, [0, 1], (1, 0, 20)),
        (NOON, [0], (0, None, None)),
        (NOON - 24 * HOUR, [0, 1], (0, None, None)),
    ],
    ids=["함께 나옴", "한 곳만 나옴", "다른 날 기사"],
)
def test_partner_named_in_an_article_of_the_event(
    published_at: int, parties: list[int], expected: tuple
) -> None:
    """1은 공시를 내지 않았다. 계약이 아닌 사건도 기사로는 알 수 있다."""
    result = _measure(
        [_file(0, is_contract=False)],
        [_read_filing(0, OWN, []), _read_article(OWN, published_at, parties)],
    )
    assert _get_rates(result.same_day_same_event) == expected
    is_apart = expected[0] == 1
    assert _get_rates(result.same_day) == (1, 100 if is_apart else 50, 20)


def test_partner_in_its_own_article_is_left_out() -> None:
    result = _measure([_file(0)], events=[MadeEvent(NOON, subjects=(1,))])
    assert _get_rates(result.same_day) == (1, 100, 20)
    assert result.same_day_same_event.count == 0


@pytest.mark.parametrize("is_correction", [False, True])
def test_similar_company_with_own_news_is_left_out(
    is_correction: bool,
) -> None:
    """크게 움직인 3이 그날 공시를 냈다. 예전 기준은 3도 센다."""
    filed = _file(3, is_contract=False, is_correction=is_correction)
    result = _measure([_file(0), filed])
    assert _get_rates(result.same_day) == (1, 50, 0)
    assert _get_rates(result.old_same_day) == (1, 50, 20)


def test_correction_is_not_a_new_event() -> None:
    result = _measure([_file(0, is_correction=True)])
    assert result.same_day.count == 0
    assert result.old_same_day.count == 1


def test_evening_filing_belongs_to_that_day() -> None:
    """18시의 공시다. 예전 기준은 다음 날로 넘겨 아무도 세지 않는다."""
    result = _measure([_file(0, moment=NOON + 6 * HOUR)])
    assert _get_rates(result.same_day) == (1, 50, 20)
    assert result.old_same_day.count == 0


@pytest.mark.parametrize(
    ("day", "minutes", "place"),
    [
        (date(2025, 2, 28), 15 * 60 + 29, 0),
        (date(2025, 2, 28), 15 * 60 + 30, 1),
        (date(2025, 3, 4), 15 * 60 + 30, 1),
        (date(2025, 3, 4), 19 * 60 + 59, 1),
        (date(2025, 3, 4), 20 * 60, 2),
    ],
)
def test_day_ends_at_20_from_the_first_evening_market(
    day: date, minutes: int, place: int
) -> None:
    days = (date(2025, 2, 28), date(2025, 3, 4), date(2025, 3, 5))
    moment = find_day_start(day) + minutes * HOUR // 60
    news = _create_news(days, _file(0, moment=moment))
    assert np.argwhere(news.has_disclosed).tolist() == [[place, 0]]


@pytest.mark.parametrize(
    ("minutes", "place"), [(15 * 60 + 29, 0), (15 * 60 + 30, 1), (20 * 60, 1)]
)
def test_day_of_a_stock_without_evening_trading_ends_at_1530(
    minutes: int, place: int
) -> None:
    """회사 0은 명단에 없고 1은 있다. 1에게는 20시 전까지 그날의 소식이다."""
    moment = find_day_start(DAYS[0]) + minutes * HOUR // 60
    filings = [_file(company, moment=moment) for company in (0, 1)]
    news = _create_news(DAYS, *filings, evening_codes=_list_evening(1))
    listed_place = int(minutes >= 20 * 60)
    assert sorted(np.argwhere(news.has_disclosed).tolist()) == sorted(
        [[place, 0], [listed_place, 1]]
    )


def test_evening_news_is_measured_on_the_day_each_company_can_react() -> None:
    """0이 둘째 날 17시에 공시했다. 0, 1, 3, 4만 저녁에 거래할 수 있다.

    1은 둘째 날에 재고 같은 날에 잰 3, 4와 견준다. 2는 셋째 날에 재고 같은
    날에 잰 5, 6, 7과 견준다. 1과 2, 3이 움직였고, 2가 둘째 날에 움직인 것은
    공시보다 먼저라 세지 않는다.
    """
    evening = _list_evening(0, 1, 3, 4)
    filings = [_file(0, moment=NOON + 5 * HOUR)]
    for big, linked_rate in (
        (("00000000", "11010000", "00100000", "00000000"), 100),
        (("00000000", "11110000", "00000000", "00000000"), 50),
    ):
        result = _measure(filings, big=big, evening_codes=evening)
        assert _get_rates(result.same_day) == (1, linked_rate, 25)


def test_filer_without_evening_trading_reaches_others_first() -> None:
    """0은 저녁에 거래할 수 없어 셋째 날에 움직였고, 1은 둘째 날 저녁이다."""
    big = ("00000000", "01000000", "10000000", "00000000")
    result = _measure(
        [_file(0, moment=NOON + 5 * HOUR)],
        big=big,
        evening_codes=_list_evening(1, 3),
    )
    assert _get_rates(result.same_day) == (1, 50, 0)


def test_evening_article_ties_companies_with_different_days() -> None:
    """17시 기사에 함께 나온 1은 저녁에 거래할 수 없어 셋째 날에 잰다.

    둘 다 공시하고 움직였으니 사건은 둘이고, 서로가 같은 사건의 상대다.
    """
    evening = NOON + 5 * HOUR
    result = _measure(
        [_file(0, moment=evening), _file(1, moment=evening)],
        [
            _read_filing(0, OWN, [1]),
            _read_filing(1, OTHER, []),
            _read_article(OWN, evening, [0, 1]),
        ],
        big=("00000000", "10000000", "01000000", "00000000"),
        evening_codes=_list_evening(0, 2, 3),
    )
    assert _get_rates(result.same_day_same_event) == (2, 100, 0)
    assert _get_rates(result.same_day) == (1, 0, 0)


@pytest.mark.parametrize(
    ("day", "place"), [(date(2026, 9, 11), 1), (date(2026, 9, 14), 1)]
)
def test_every_stock_has_an_evening_after_krx_opened_one(
    day: date, place: int
) -> None:
    """금요일 17시의 공시는 월요일의 것이고, 월요일 17시의 것도 월요일이다."""
    days = (date(2026, 9, 11), date(2026, 9, 14), date(2026, 9, 15))
    filing = _file(0, moment=find_day_start(day) + 17 * HOUR)
    news = _create_news(days, filing, evening_codes=())
    assert np.argwhere(news.has_disclosed).tolist() == [[place, 0]]


@pytest.mark.parametrize(
    ("filed_on", "same_day", "next_day"),
    [
        (date(2025, 2, 27), 1, 1),
        (date(2025, 2, 28), 1, 0),
        (date(2025, 3, 4), 0, 0),
        (date(2025, 3, 31), 0, 0),
        (date(2025, 4, 1), 1, 1),
    ],
)
def test_days_when_evening_stocks_were_changing_are_left_out(
    filed_on: date, same_day: int, next_day: int
) -> None:
    """다음 날이 3월 4일이면 다음 날만 뺀다. 예전 기준은 그대로 센다."""
    weekdays = create_days(date(2025, 2, 26), date(2025, 4, 3))
    days = [day for day in weekdays if day != date(2025, 3, 3)]
    result = _measure(
        [_file(0, moment=find_day_start(filed_on) + 12 * HOUR)],
        days=days,
        big=["10000000"] * len(days),
        period=Period(PRACTICE, days[0], days[-1]),
    )
    assert result.same_day.count == same_day
    assert result.next_day.count == next_day
    assert (result.old_same_day.count, result.old_next_day.count) == (1, 1)


def test_event_is_left_out_when_a_company_reacts_after_the_period() -> None:
    """둘째 날까지인 구간이다. 셋째 날의 주가를 미리 보지 않는다."""
    filings = [_file(0, moment=NOON + 5 * HOUR)]
    period = Period(PRACTICE, DAYS[0], DAYS[1])
    everyone = _measure(filings, period=period)
    assert everyone.same_day.count == 1
    some = _measure(
        filings, period=period, evening_codes=_list_evening(0, 1)
    )
    assert some.same_day.count == 0


def test_filing_without_a_time_is_news_for_two_days() -> None:
    """하루가 끝난 뒤에 나왔을 수도 있다. 목록에 없는 회사의 것은 버린다."""
    day = find_day_start(DAYS[1])
    unsure = _file(0, moment=day, is_time_known=False)
    unknown = Filing("unknown", "999999", day, True, False, False)
    news = _create_news(DAYS, unsure, unknown)
    assert np.argwhere(news.has_disclosed).tolist() == [[1, 0]]
    assert np.argwhere(news.has_news).tolist() == [[1, 0], [2, 0]]


def test_v1_same_event_is_found_from_what_was_received(kit: BuildKit) -> None:
    """두 회사가 서로를 적은 계약을 냈고, 셋째는 다른 회사와의 계약을 냈다."""
    for code, buyer in (
        ("990010", "가상전자"),
        ("990020", "가상소재"),
        ("990030", "가상화학"),
    ):
        _receive_contract(kit, code, buyer)
    kit.run()
    assert _find_same(kit, "가상소재") == ["가상전자"]
    assert _find_same(kit, "가상기계") == []


def test_article_of_the_event_is_read_with_its_parties(kit: BuildKit) -> None:
    """가상전자는 공시를 내지 않았고, 같은 계약의 기사에 함께 나왔다."""
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
    kit.run()
    assert _find_same(kit, "가상소재") == []
    text = "가상소재가 가상전자와 20억 원 규모의 공급 계약을 맺었다."
    event = create_event(
        text,
        companies=["가상소재", "가상전자"],
        amount=2_000_000_000,
        currency="KRW",
    )
    kit.reader.set_events("가상소재, 공급 계약", [event])
    kit.reader.set_same("20억 원", "2,000,000,000")
    kit.receive_article("가상소재, 공급 계약", text)
    kit.run()
    assert _find_same(kit, "가상소재") == ["가상전자"]


def test_evening_contracts_are_counted_from_the_database(
    kit: BuildKit, tmp_path: Path
) -> None:
    """6월 1일에 이어진 두 회사가 2일 18시에 서로와의 계약을 함께 공시했다.

    둘 다 그날 크게 움직였으니 사건은 둘이고, 상대는 모두 같은 사건이다.
    예전 기준은 3일의 소식으로 넘겨 하나도 세지 않는다.
    """
    _receive_contract(kit, "990010", "가상전자")
    kit.run()
    kit.clock.set(NOON + 6 * HOUR)
    _receive_contract(kit, "990010", "가상전자")
    _receive_contract(kit, "990020", "가상소재")
    kit.run()
    at = find_day_start(DAYS[3])
    prices = _create_jump(("990010", "990020"), DAYS[1])
    materials = read_materials(kit.connection, prices, at, tmp_path / "none")
    # 여섯 곳뿐이라 묶음을 나누면 견줄 회사가 없다
    result = _measure_together(materials, Period(PRACTICE, DAYS[0], DAYS[2]))
    assert result.same_day.count == 0
    assert result.same_day_same_event.count == 2
    assert result.same_day_same_event.linked_rate == 100
    assert result.old_same_day.count == 0


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _file(
    company: int,
    *,
    moment: int = NOON,
    number: str | None = None,
    is_time_known: bool = True,
    is_contract: bool = True,
    is_correction: bool = False,
) -> Filing:
    return Filing(
        id=number or _name_filing(company),
        company_code=f"99{company:04d}",
        published_at=moment,
        is_time_known=is_time_known,
        is_contract=is_contract,
        is_correction=is_correction,
    )


def _name_filing(company: int) -> str:
    return f"filing-{company}"


def _read_filing(
    company: int, event: int, partners: Sequence[int]
) -> SourceParties:
    """회사 자리에 1을 더한 것이 번호다."""
    return SourceParties(
        event=event,
        disclosure=_name_filing(company),
        published_at=NOON,
        subjects=(company + 1,),
        partners=tuple(partner + 1 for partner in partners),
    )


def _read_article(
    event: int, published_at: int, parties: Sequence[int]
) -> SourceParties:
    subjects = tuple(party + 1 for party in parties)
    return SourceParties(event, None, published_at, subjects, ())


def _measure(
    filings: Sequence[Filing],
    sources: Sequence[SourceParties] = (),
    events: Sequence[MadeEvent] = (),
    *,
    days: Sequence[date] = DAYS,
    big: Sequence[str] = BIG,
    evening_codes: Collection[str] = EVERYONE,
    period: Period = Period(PRACTICE, DAYS[0], DAYS[-1]),
) -> PeriodResult:
    graph = Graph()
    graph.load(create_study_rows(LINES, events, company_count=8))
    at = find_day_close(days[-1])
    moves = parse_moves(big)
    stock_days = StockDays(tuple(days), moves, np.zeros(moves.shape, np.int32))
    closes = create_day_closes(graph, days, evening_codes)
    news = create_news_days(graph, closes, filings, at)
    old_news = create_old_news_days(graph, days, filings, at)
    same = create_same_events(graph, closes, filings, sources, at)
    return measure_kinds(
        Records(graph, stock_days, news, same),
        Records(graph, stock_days, old_news, is_old_rule=True),
        period,
        [SUPPLY],
        1.96,
    )[SUPPLY]


def _get_rates(
    summary: GapSummary,
) -> tuple[int, float | None, float | None]:
    return summary.count, summary.linked_rate, summary.other_rate


def _list_evening(*companies: int) -> list[str]:
    """그 회사들의 종가에만 저녁 거래가 들어 있다."""
    return [f"99{company:04d}" for company in companies]


def _create_news(
    days: Sequence[date],
    *filings: Filing,
    evening_codes: Collection[str] = EVERYONE,
) -> NewsDays:
    graph = create_graph(())
    closes = create_day_closes(graph, days, evening_codes)
    return create_news_days(graph, closes, filings, find_day_close(days[-1]))


def _find_same(kit: BuildKit, name: str) -> list[str]:
    """그날 그 회사와 같은 사건의 소식만 있던 회사."""
    at, graph = now(), kit.graph
    count = len(graph.companies)
    day = find_day(OPENED_AT)
    closes = create_made_closes([day], np.ones((1, count), bool))
    filings = read_filings(kit.connection, 0)
    sources = read_source_parties(kit.connection, at)
    same = create_same_events(graph, closes, filings, sources, at)
    company = kit.find_place(name)
    others = np.array(
        [place for place in range(count) if place != company]
    )
    first_days = np.zeros(count, np.int64)
    found = same.find_partners(company, first_days, 0, others)
    return [graph.companies[place].name for place in found.tolist()]


def _receive_contract(kit: BuildKit, code: str, buyer: str) -> None:
    fields = create_contract_fields(buyer=buyer)
    kit.receive_disclosure(CONTRACT_TITLE, fields, code=code)


def _create_jump(codes: Sequence[str], jumped_on: date) -> FixedPrices:
    """`codes`만 그날부터 세 배다. 나머지는 모두 조금씩만 움직인다."""
    listed = [company.code for company in COMPANIES]
    days = create_days(date(2025, 1, 2), DAYS[2])
    rows = [
        replace(
            row,
            close=row.close * (3 if row.day >= jumped_on else 1),
            prev_close=row.prev_close
            and row.prev_close * (3 if row.day > jumped_on else 1),
        )
        if row.code in codes
        else row
        for row in create_random_rows(listed, days)
    ]
    return FixedPrices(rows, dict.fromkeys(listed, 1_000), frozenset(listed))


def _measure_together(materials: Materials, period: Period) -> PeriodResult:
    """모든 회사를 한 묶음으로 본다."""
    days = materials.records.stock_days
    days = replace(days, bundles=np.zeros_like(days.bundles))
    return measure_kinds(
        replace(materials.records, stock_days=days),
        replace(materials.old_records, stock_days=days),
        period,
        [SUPPLY],
        1.96,
    )[SUPPLY]
