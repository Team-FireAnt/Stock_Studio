"""Alchemy VM이 묻는 TCP (검증 1, 4)."""

import asyncio
import json
from collections.abc import Iterator
from functools import partial

import pytest
from conftest import create_sample_prices
from fastapi.testclient import TestClient

from knowledge_graph.api.line_protocol import answer_line, answer_lines
from knowledge_graph.api.service import GraphService
from knowledge_graph.moments import count_seconds, parse_moment

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

PRESENT = count_seconds(parse_moment("2026-12-30T09:30:00+09:00"))
BEFORE_COVERAGE = count_seconds(parse_moment("2025-06-02T09:00:00+09:00"))
TERMINATED_AT = count_seconds(parse_moment("2026-10-15T16:08:00+09:00"))


@pytest.fixture
def service(sample_url: str) -> Iterator[GraphService]:
    made = GraphService(sample_url, create_sample_prices())
    yield made
    asyncio.run(made.close())


def test_v4_line_tells_unknown_from_none(service: GraphService) -> None:
    graph = service.graph
    assert answer_line(graph, f"SUPPLIERS 990300 {PRESENT}") == "[]"
    assert answer_line(graph, f"SUPPLIERS 999999 {PRESENT}") == "null"
    question = f"CUSTOMERS 990010 {BEFORE_COVERAGE}"
    assert answer_line(graph, question) == "null"


def test_v1_line_answers_for_its_moment(service: GraphService) -> None:
    """해지를 알기 전에는 아직 고객사다."""
    before, after = (
        json.loads(answer_line(service.graph, f"CUSTOMERS 990170 {at}"))
        for at in (TERMINATED_AT, TERMINATED_AT + 86_400)
    )
    assert set(before) - set(after) == {"990130"}


def test_line_agrees_with_relations(
    service: GraphService, sample_client: TestClient
) -> None:
    for code in ("990010", "990110", "990170"):
        values = {"code": code, "t": PRESENT}
        edges = sample_client.get("/relations", params=values).json()["edges"]
        for command, side in (("SUPPLIERS", "from"), ("CUSTOMERS", "to")):
            line = answer_line(service.graph, f"{command} {code} {PRESENT}")
            found = {edge[side] for edge in edges} - {code}
            assert json.loads(line) == sorted(found)


@pytest.mark.parametrize(
    "line",
    [
        "",
        "SUPPLIERS",
        "SUPPLIERS 990010",
        "SUPPLIERS 990010 yesterday",
        "SUPPLIERS 990010 99999999999999999999",
        "suppliers 990010 1700000000",
        "FRIENDS 990010 1700000000",
    ],
)
def test_wrong_line_is_an_error_not_unknown(
    service: GraphService, line: str
) -> None:
    """모름(`null`)과 섞이면 VM이 잘못 물은 줄을 모른다."""
    assert answer_line(service.graph, line).startswith("ERROR ")


def test_one_connection_can_ask_many_times(service: GraphService) -> None:
    lines = [
        f"SUPPLIERS 990010 {PRESENT}",
        "nonsense",
        f"CUSTOMERS 990300 {PRESENT}",
    ]
    answers = asyncio.run(_ask_over_tcp(service, lines))
    assert answers == [answer_line(service.graph, line) for line in lines]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


async def _ask_over_tcp(
    service: GraphService, lines: list[str]
) -> list[str]:
    """비어 있는 아무 포트나 잠깐 쓴다."""
    server = await asyncio.start_server(
        partial(answer_lines, service), "127.0.0.1", 0
    )
    port = server.sockets[0].getsockname()[1]
    async with server:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        answers = []
        for line in lines:
            writer.write(f"{line}\n".encode())
            answers.append((await reader.readline()).decode().rstrip("\n"))
        writer.close()
        await writer.wait_closed()
    return answers
