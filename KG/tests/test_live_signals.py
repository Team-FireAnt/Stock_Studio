"""`/graph/live`와 서버가 DB를 따라가는 것 (검증 1, 10)."""

import asyncio
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from kit import (
    CONTRACT_TITLE,
    COVERED_FROM,
    SOURCE,
    BuildKit,
    create_contract_fields,
)

from knowledge_graph.api.http_app import create_app
from knowledge_graph.api.service import GraphService
from knowledge_graph.api.signals import Signal, SignalBoard
from knowledge_graph.building.coverage_builder import (
    CoverageStart,
    close_coverage,
)
from knowledge_graph.clock import now
from knowledge_graph.graph.coverage import NEWS
from knowledge_graph.graph.edges import COMPANY, Node
from knowledge_graph.prices.daily_prices import FixedPrices


@dataclass(frozen=True)
class LiveServer:
    """DB를 따라가고 있는 서버."""

    service: GraphService
    client: TestClient


@pytest.fixture
def server(kit: BuildKit) -> Iterator[LiveServer]:
    service = GraphService(kit.url, FixedPrices(()))
    with TestClient(create_app(service)) as client:
        client.portal.call(service.open)
        following = client.portal.start_task_soon(service.follow)
        yield LiveServer(service, client)
        service.stop()
        following.result(timeout=10)
        client.portal.call(service.close)


def test_live_tells_what_changed_and_asking_shows_it(
    kit: BuildKit, server: LiveServer
) -> None:
    client = server.client
    with client.websocket_connect("/graph/live") as socket:
        before = client.get("/graph", params={"id": "company:990010"}).json()
        kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
        kit.run()
        signal = socket.receive_json()
        after = client.get("/graph", params={"id": "company:990010"}).json()
    assert {"company:990010", "company:990020"} <= set(signal["changed"])
    assert signal["no"] == server.service.graph.last_change
    assert before["counts"]["supply"] == 0
    assert after["counts"]["supply"] == 1


def test_live_tells_to_ask_all_again_when_news_is_cut(
    kit: BuildKit, server: LiveServer
) -> None:
    """ "없음"이 "모름"으로 바뀌는 것은 어느 화면에나 걸린다."""
    at = now()
    with server.client.websocket_connect("/graph/live") as socket:
        start = CoverageStart(NEWS, SOURCE, COVERED_FROM)
        with kit.workspace.open_batch(at) as batch:
            close_coverage(kit.workspace, batch, start, at, at)
        assert socket.receive_json()["changed"] is None


def test_slow_listener_gets_one_merged_signal() -> None:
    first, second = Node(COMPANY, 1), Node(COMPANY, 2)
    board = SignalBoard()
    with board.listen() as listener:
        board.send(Signal(frozenset({first}), 10))
        board.send(Signal(frozenset({second}), 11))
        merged = asyncio.run(listener.wait())
        board.send(Signal(None, 12))
        board.send(Signal(frozenset({first}), 13))
        whole = asyncio.run(listener.wait())
    assert merged == Signal(frozenset({first, second}), 11)
    assert whole == Signal(None, 13)
