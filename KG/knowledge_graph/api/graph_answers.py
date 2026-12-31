"""관계 명세 10절의 주소. 새 화면과 디버거가 쓴다 (검증 1, 2, 4, 16)."""

import asyncio
from collections.abc import Callable
from contextlib import suppress

from fastapi import Request, WebSocket, WebSocketDisconnect

from knowledge_graph.api import shapes
from knowledge_graph.api.graph_reader import GraphQuestion, read_graph_answer
from knowledge_graph.api.impact_reader import read_impacts
from knowledge_graph.api.questions import (
    read_kind,
    read_limit,
    read_moment_or_now,
    read_node,
    read_period,
)
from knowledge_graph.api.service import GraphService
from knowledge_graph.api.signals import Listener
from knowledge_graph.errors import QuestionError
from knowledge_graph.graph.edges import EVENT
from knowledge_graph.graph.surrounding_changes import find_change_log

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def create_graph_answers(service: GraphService) -> dict[str, Callable]:
    """주소마다 답하는 함수."""

    async def answer_graph(request: Request) -> shapes.Shape:
        values, graph = request.query_params, service.graph
        at = read_moment_or_now(values, "at")
        center = read_node(graph, values)
        if center is None:
            return shapes.create_unknown_graph(values["id"], at)
        question = GraphQuestion(
            center, at, read_kind(values), read_limit(values)
        )
        answer = await read_graph_answer(
            graph, service.texts, service.prices, question
        )
        return shapes.create_graph(graph, answer)

    async def answer_changes(request: Request) -> shapes.Shape:
        values, graph = request.query_params, service.graph
        first, last = read_period(values)
        center = read_node(graph, values)
        if center is None:
            return shapes.create_unknown_changes()
        log = find_change_log(graph, center, first, last)
        names = await service.texts.read_names(log.find_text_rows())
        return shapes.create_graph_changes(graph, log, names)

    async def answer_impact(request: Request) -> shapes.Shape:
        values, graph = request.query_params, service.graph
        at = read_moment_or_now(values, "at")
        node = read_node(graph, values)
        if node is None or node.type != EVENT:
            raise QuestionError("id", f"expected event:<number>, not {node}")
        answer = await read_impacts(graph, service.prices, node.number, at)
        return shapes.create_impacts(graph, answer)

    return {
        "/graph": answer_graph,
        "/graph/changes": answer_changes,
        "/graph/impact": answer_impact,
    }


async def answer_live(service: GraphService, socket: WebSocket) -> None:
    """무엇이 바뀌었는지만 알린다. 화면은 보고 있던 것이면 다시 묻는다."""
    await socket.accept()
    with service.signals.listen() as listener:
        sending = asyncio.create_task(_send_signals(service, socket, listener))
        try:
            await _wait_closed(socket)
        finally:
            sending.cancel()


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


async def _send_signals(
    service: GraphService, socket: WebSocket, listener: Listener
) -> None:
    with suppress(WebSocketDisconnect):
        while True:
            signal = await listener.wait()
            shape = shapes.create_signal(service.graph, signal)
            await socket.send_json(shape)


async def _wait_closed(socket: WebSocket) -> None:
    """화면이 보내는 말은 없다. 와도 읽고 버린다."""
    with suppress(WebSocketDisconnect):
        while True:
            await socket.receive_text()
