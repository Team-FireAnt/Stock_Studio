"""메모리의 그래프가 DB를 빠짐없이 따라간다 (검증 10)."""

import asyncio
import time
from collections.abc import Iterator
from itertools import count

import pytest
from busy_day import run_busy_day
from kit import CONTRACT_TITLE, BuildKit, create_contract_fields
from known_answers import collect_answers

from knowledge_graph.api.service import GraphService
from knowledge_graph.api.signals import Signal
from knowledge_graph.building.rebuild import BuildPlan, rebuild_graph
from knowledge_graph.clock import now
from knowledge_graph.errors import GraphError, ResetNeededError
from knowledge_graph.graph.follower import GraphFollower, LoadedGraph
from knowledge_graph.moments import (
    HOUR,
    SECOND,
    find_day,
    find_day_start,
)
from knowledge_graph.parameters import Parameters
from knowledge_graph.prices.daily_prices import (
    FixedPrices,
    create_daily_prices,
)
from knowledge_graph.reading.question_desk import QuestionDesk
from knowledge_graph.storage.graph_rows import GraphRows

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@pytest.fixture
def follower(kit: BuildKit) -> Iterator[GraphFollower]:
    made = GraphFollower(kit.url)
    yield made
    made.close()


def test_v10_reconnected_graph_has_every_number_once(kit: BuildKit) -> None:
    """몇 번 바뀌는 동안 끊겼다가 붙어도 빠지거나 겹친 번호가 없다."""
    connected = GraphFollower(kit.url)
    loaded = connected.load(now())
    first = loaded.graph.last_change
    received: list[int] = []
    for step in _count_steps(kit):
        if step == 4:
            connected.close()
        if 4 <= step < 8:
            continue
        if step == 8:
            connected = GraphFollower(kit.url)
        rows = connected.read_rows(loaded)
        received.extend(_list_numbers(rows))
        loaded.apply(rows, now())
    connected.close()
    saved = kit.fetch_rows(
        "SELECT seq FROM 지식.changes WHERE seq > %s ORDER BY seq", first
    )
    assert received == [seq for (seq,) in saved]
    _check_same_as_database(kit, loaded)


def test_v10_compare_finds_nothing_after_busy_day(
    kit: BuildKit, follower: GraphFollower
) -> None:
    """하루 한 번 하는 맞춰 보기가, 같을 때 아무것도 찾지 않는다."""
    loaded = follower.load(now())
    for _ in run_busy_day(kit):
        loaded.apply(follower.read_rows(loaded), now())
    at = now()
    compared = follower.read_compare_rows(loaded, at)
    loaded.apply(compared.new_rows, at)
    assert loaded.find_differences(compared.fresh) == []


def test_v10_compare_finds_lost_rows(
    kit: BuildKit, follower: GraphFollower
) -> None:
    """메모리에서 줄 하나가 달라지면 어느 표인지까지 찾아낸다."""
    list(run_busy_day(kit))
    loaded = follower.load(now())
    at = now()
    fresh = follower.read_compare_rows(loaded, at).fresh
    loaded.apply(follower.read_rows(loaded), at)
    assert loaded.find_differences(fresh) == []
    relations = loaded.graph.relations
    relations["strength_back"][0] = 0.123
    assert "relations" in loaded.find_differences(fresh)


def test_server_does_not_make_near_tables(
    kit: BuildKit, follower: GraphFollower
) -> None:
    """서버의 답은 가까운 종목 표를 쓰지 않아, 바뀌어도 만들지 않는다."""
    loaded = follower.load(now())
    changed: set[int] = set()
    for _ in run_busy_day(kit):
        applied = loaded.apply(follower.read_rows(loaded), now())
        changed |= applied.companies
    assert changed
    assert len(loaded.view.near.waiting) == len(loaded.graph.companies)


def test_v10_service_swaps_in_database_when_different(
    kit: BuildKit,
) -> None:
    list(run_busy_day(kit))
    service = GraphService(kit.url, FixedPrices(()))
    assert asyncio.run(service.compare()) == []
    broken = service.loaded
    broken.graph.relations["strength_back"][0] = 0.123
    assert asyncio.run(service.compare()) != []
    assert service.loaded is not broken
    assert asyncio.run(service.compare()) == []
    asyncio.run(service.close())


def test_v10_service_swaps_in_database_when_same(kit: BuildKit) -> None:
    """같아도 새것으로 바꾸고, 답이 그대로라 화면에는 알리지 않는다."""
    service = GraphService(kit.url, FixedPrices(()))
    follower = GraphFollower(kit.url)
    for _ in run_busy_day(kit):
        service.loaded.apply(follower.read_rows(service.loaded), now())
    follower.close()
    before, at = service.loaded, now()
    # 신호는 합쳐지므로, 앞서 온 것이 있으면 이것과 달라진다
    nothing = Signal(frozenset(), 0)
    with service.signals.listen() as listener:
        assert asyncio.run(service.compare()) == []
        service.signals.send(nothing)
        assert asyncio.run(listener.wait()) == nothing
    assert service.loaded is not before
    answers = collect_answers(service.graph, at)
    assert answers == collect_answers(before.graph, at)
    asyncio.run(service.close())


def test_v10_service_swaps_at_nine_in_the_evening(kit: BuildKit) -> None:
    """20시에는 그대로이고 21시가 되면 바꾼다."""
    evening = find_day_start(find_day(now())) + 20 * HOUR
    kit.clock.set(evening - 60 * SECOND)
    service = GraphService(kit.url, FixedPrices(()))
    before = service.loaded

    async def follow() -> None:
        following = asyncio.create_task(service.follow())
        kit.clock.set(evening + 60 * SECOND)
        await asyncio.sleep(2)
        assert service.loaded is before
        kit.clock.set(evening + HOUR)
        async with asyncio.timeout(10):
            while service.loaded is before:
                await asyncio.sleep(0.1)
        service.stop()
        await following
        await service.close()

    asyncio.run(follow())


def test_v10_new_row_wakes_follower(
    kit: BuildKit, follower: GraphFollower
) -> None:
    """정해 둔 때를 기다리지 않고 신호를 듣고 바로 읽는다."""
    loaded = follower.load(now())
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
    kit.run()
    started_at = time.monotonic()
    rows = follower.wait_rows(loaded, timeout=30)
    assert time.monotonic() - started_at < 5
    assert rows.last_change == kit.graph.last_change


def test_v10_rebuilt_graph_is_not_continued(
    kit: BuildKit, follower: GraphFollower
) -> None:
    """번호가 새로 붙었으면 이어 받지 않고 처음부터 올린다."""
    loaded = follower.load(now())
    prices = create_daily_prices(())
    desk = QuestionDesk(
        kit.connection, kit.reader, Parameters().reader_give_up_count
    )
    plan = BuildPlan((), (), prices, now())
    rebuild_graph(kit.connection, plan, desk)
    with pytest.raises(ResetNeededError, match="rebuilt"):
        follower.read_rows(loaded)


def test_v10_empty_database_is_refused(empty_url: str) -> None:
    """빈 채로 켜져서 "없음"이라고 답하지 않는다."""
    follower = GraphFollower(empty_url)
    with pytest.raises(GraphError, match="load_sample"):
        follower.load(now())
    follower.close()


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _count_steps(kit: BuildKit) -> Iterator[int]:
    """한 가지 일이 끝날 때마다 몇 번째인지 준다."""
    steps = count()
    return (next(steps) for _ in run_busy_day(kit))


def _list_numbers(rows: GraphRows) -> list[int]:
    """회사와 테마는 한 줄뿐이라 `number`가 곧 바뀐 것의 번호다."""
    numbers = set()
    for table in rows.tables.values():
        name = "seq" if "seq" in table.names else "number"
        numbers.update(row[table.names.index(name)] for row in table.rows)
    return sorted(numbers)


def _check_same_as_database(kit: BuildKit, loaded: LoadedGraph) -> None:
    """새로 올린 것과 견준다. 답도 모두 같아야 한다."""
    follower, at = GraphFollower(kit.url), now()
    loaded.apply(follower.read_rows(loaded), at)
    fresh = follower.load(at)
    follower.close()
    assert loaded.find_differences(fresh) == []
    answers = collect_answers(loaded.graph, at)
    assert answers == collect_answers(fresh.graph, at)
