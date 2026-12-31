"""계속 도는 builder: 수집기가 준 것과 주가를 넣는다 (검증 1, 4, 9, 25).

수집기, AI, 주가는 모두 지어낸 대역이다.
"""

import time
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from datetime import date
from threading import Event

import pytest
from kit import (
    COMPANIES,
    CONTRACT_TITLE,
    OPENED_AT,
    SOURCE,
    BuildKit,
    MovableClock,
    create_contract_fields,
)
from made_prices import create_days, create_random_rows
from scripted_reader import ScriptedReader, create_event
from test_collectors import MadeCollector

from knowledge_graph import builder as program
from knowledge_graph.builder import run_builder
from knowledge_graph.building.rebuild import BuildPlan, rebuild_graph
from knowledge_graph.clock import now
from knowledge_graph.graph.coverage import NEWS, PRICE
from knowledge_graph.moments import DAY, HOUR, SECOND, convert_moment
from knowledge_graph.prices.daily_prices import (
    DailyPrices,
    DailyRow,
    FixedPrices,
    create_daily_prices,
)
from knowledge_graph.reading.question_desk import QuestionDesk
from knowledge_graph.reading.stored_answers import StoredAnswerReader
from knowledge_graph.source_rows import Article, Disclosure
from knowledge_graph.sources.collectors import Collected, Collector

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def test_v9_builder_reads_what_its_collectors_bring(
    kit: BuildKit, monkeypatch: pytest.MonkeyPatch
) -> None:
    """공시는 바로, 기사는 답이 온 뒤에 들어간다. 못 받은 때가 있어도 돈다."""
    reader = ScriptedReader()
    monkeypatch.setattr(program, "create_reader", lambda *_: reader)
    event = create_event(_TITLE, companies=["가상기계"], kind="투자·증설")
    reader.set_events(_TITLE, [event])
    collected = Collected(
        articles=[_create_article()], disclosures=[_create_disclosure()]
    )
    collector = MadeCollector([None, collected, None])
    with _run(kit, FixedPrices(), [collector]):
        _wait_until(lambda: len(kit.fetch_rows(_SUBJECTS)) == 2)
    assert kit.fetch_rows(_SUBJECTS) == [("가상기계",), ("가상소재",)]
    assert kit.fetch_value("SELECT count(*) FROM 지식.relations") == 1


def test_v25_stopped_builder_leaves_the_time_unknown(
    kit: BuildKit, monkeypatch: pytest.MonkeyPatch
) -> None:
    """켜져 있던 동안만 안다. 꺼진 뒤는 없음이 아니라 모름이다."""
    monkeypatch.setattr(program, "create_reader", lambda *_: ScriptedReader())
    with _run(kit, FixedPrices(), [MadeCollector([])]):
        _wait_until(lambda: _is_news_open(kit))
        running_at = now()
        kit.clock.skip(1)
        time.sleep(0.05)
    kit.clock.skip(5)
    kit.restart()
    coverage = kit.graph.coverage
    assert coverage.is_known(NEWS, running_at)
    assert not coverage.is_known(NEWS, now())


def test_v4_prices_are_used_as_soon_as_they_arrive(
    empty_url: str, clock: MovableClock
) -> None:
    """전날의 하루 봉이 없으면 모름이고, 들어오면 조금 뒤에 계산한다."""
    prices = _FillingPrices([row for row in _ROWS if row.day < _LAST_DAY])
    kit = BuildKit(empty_url, clock, prices)
    try:
        kit.run()
        assert not kit.graph.coverage.is_known(PRICE, now())
        prices.rows = _ROWS
        kit.run()
        assert not kit.graph.coverage.is_known(PRICE, now())
        clock.skip(kit.graph.parameters.find(now()).price_refresh_seconds)
        asked_at = convert_moment(now())
        kit.run()
        assert kit.graph.coverage.is_known(PRICE, now())
        [(_, _, known_at, *_)] = kit.fetch_rows(_CO_MOVEMENTS)
        assert known_at > asked_at
    finally:
        kit.close()


def test_v1_month_is_calculated_once_and_rebuilt_the_same(
    empty_url: str, clock: MovableClock
) -> None:
    """달의 첫날에 한 번 계산한다. 다시 지어도 안 시각과 점수가 같다."""
    kit = BuildKit(empty_url, clock, FixedPrices(_ROWS))
    try:
        kit.run()
        live = kit.fetch_rows(_CO_MOVEMENTS)
        assert [row[:2] for row in live] == [("990010", "990030")]
        clock.set(OPENED_AT + DAY + 12 * HOUR)
        kit.restart()
        kit.run()
        assert kit.fetch_rows(_CO_MOVEMENTS) == live
        kit.workspace.close()
        desk = QuestionDesk(kit.connection, StoredAnswerReader(("없음",)), 3)
        daily = create_daily_prices(_ROWS)
        plan = BuildPlan(COMPANIES, (), daily, now())
        rebuild_graph(kit.connection, plan, desk)
        assert kit.fetch_rows(_CO_MOVEMENTS) == live
    finally:
        kit.close()


def test_old_mentions_leave_the_count_in_the_evening(kit: BuildKit) -> None:
    """새 기사가 없어도, 오래된 것은 저녁에 한 번 다시 세어 뺀다."""
    title = "가상기계와 가상화학이 함께 나온 소식"
    event = create_event(title, companies=["가상기계", "가상화학"])
    kit.reader.set_events(title, [event])
    kit.receive_article(title)
    kit.run()
    assert [row[-1] for row in kit.fetch_rows(_MENTIONS)] == ["active"]
    days = kit.graph.parameters.find(now()).co_mention_days
    morning = OPENED_AT + (days + 1) * DAY
    kit.clock.set(morning)
    kit.run()
    assert len(kit.fetch_rows(_MENTIONS)) == 1
    hour = kit.graph.parameters.find(now()).daily_work_hour
    kit.clock.set(morning + (hour - 9) * HOUR + SECOND)
    kit.run()
    assert len(kit.fetch_rows(_MENTIONS)) == 2


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_WAIT_SECONDS = 10
_TITLE = "가상기계, 새 공장 짓는다"
_SUBJECTS = (
    "SELECT DISTINCT c.name FROM 지식.event_links l "
    "JOIN 지식.companies c ON c.id = l.company_id "
    "WHERE l.role = 'subject' ORDER BY 1"
)
_LINES = (
    "SELECT a.code, b.code, r.known_at, r.strength, r.strength_back, r.status "
    "FROM 지식.relations r JOIN 지식.relation_kinds k ON k.id = r.kind_id "
    "JOIN 지식.companies a ON a.id = r.from_company_id "
    "JOIN 지식.companies b ON b.id = r.to_company_id "
    "WHERE k.name = '{}' ORDER BY r.known_at, a.code, b.code"
)
_CO_MOVEMENTS = _LINES.format("co_movement")
_MENTIONS = _LINES.format("co_mention")
_LAST_DAY = date(2026, 5, 29)
# 990030은 990010과 똑같이 움직인다. 6월에만 계산할 만큼 날이 있다.
_ROWS = [
    replace(row, code=code)
    for row in create_random_rows(
        ["990010", "990020", "990040", "990050", "990060"],
        create_days(date(2025, 12, 1), _LAST_DAY),
    )
    for code in ([row.code, "990030"] if row.code == "990010" else [row.code])
]


class _FillingPrices:
    """나중에 채워지는 주가."""

    def __init__(self, rows: Sequence[DailyRow]) -> None:
        self.rows = rows

    def read_daily(self, first: date, last: date) -> DailyPrices:
        return FixedPrices(self.rows).read_daily(first, last)


@contextmanager
def _run(
    kit: BuildKit, prices: FixedPrices, collectors: Sequence[Collector]
) -> Iterator[None]:
    """시험이 끝나면 멈추라고 하고, 하던 것을 마칠 때까지 기다린다."""
    kit.workspace.close()
    is_stopping = Event()
    with ThreadPoolExecutor(1) as pool:
        running = pool.submit(
            run_builder, kit.url, prices, collectors, is_stopping
        )
        try:
            yield
        finally:
            is_stopping.set()
            running.result(_WAIT_SECONDS)


def _wait_until(is_done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + _WAIT_SECONDS
    while not is_done():
        assert time.monotonic() < deadline, "the builder did not finish"
        time.sleep(0.02)


def _is_news_open(kit: BuildKit) -> bool:
    """수집기가 한 번 받은 뒤에 연 기간이 있는가."""
    query = (
        "SELECT count(*) FROM 지식.coverage "
        "WHERE data = '뉴스' AND ends_at IS NULL AND known_at >= %s"
    )
    return kit.fetch_value(query, convert_moment(OPENED_AT)) > 0


def _create_article() -> Article:
    return Article(
        source=SOURCE,
        source_id="made-up-1",
        published_at=OPENED_AT,
        received_at=OPENED_AT,
        title=_TITLE,
        summary=None,
        press=None,
        link=None,
        codes=(),
        is_live=True,
        body=None,
    )


def _create_disclosure() -> Disclosure:
    return Disclosure(
        id="made-up-1",
        source=SOURCE,
        company_code=COMPANIES[0].code,
        title=CONTRACT_TITLE,
        published_at=OPENED_AT,
        received_at=OPENED_AT,
        fields=tuple(create_contract_fields().items()),
        link="https://example.com/disclosures/1",
        is_live=True,
    )
