"""서버가 물음 하나에 답하는 시간 (검증 20).

Alchemy VM이 TCP로 묻는 한 줄과, 디버거와 시세 서버가 HTTP로 묻는 것이다.
HTTP는 서버의 앱을 통째로 불러서, 주소를 읽고 답을 글자(JSON)로 바꿔 압축하는
데까지 잰다. 소켓을 오가는 시간과, 이름이나 제목을 DB에서 읽기를 기다리는
시간만 빠진다.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from functools import partial
from typing import Any
from urllib.parse import urlencode

import numpy as np
from fastapi import FastAPI
from timing import BUSY, LOOKUP, OTHER, PAST_GRAPH, Pace, Timing

from knowledge_graph.api.http_app import create_app
from knowledge_graph.api.line_protocol import answer_line
from knowledge_graph.api.node_ids import format_node_id
from knowledge_graph.api.texts import LinkText, RelationText
from knowledge_graph.graph.edges import (
    COMPANY,
    EVENT,
    ISSUE,
    THEME_NODE,
    Node,
)
from knowledge_graph.graph.graph import Graph
from knowledge_graph.moments import DAY, count_seconds

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def find_busiest_company(graph: Graph, at: int) -> int:
    """지금 살아 있는 관계의 줄이 가장 많은 회사."""
    relations = graph.relations
    rows = relations.keep_valid(np.arange(len(relations)), at)
    ends = [relations[name][rows] for name in ("from_company", "to_company")]
    companies = np.concatenate(ends)
    return int(np.bincount(companies[companies >= 0]).argmax())


def measure_lookups(
    graph: Graph, now: int, random: np.random.Generator, pace: Pace
) -> list[Timing]:
    """전략이 묻는 납품사와 고객사. 시각은 지금과 지난 3년의 아무 날이다."""
    companies = random.integers(0, len(graph.companies), _LOOKUP_COUNT)
    busiest = np.full(_LOOKUP_COUNT, find_busiest_company(graph, now))
    today = np.full(_LOOKUP_COUNT, now)
    past = now - random.integers(1, 3 * 365, _LOOKUP_COUNT) * DAY
    return [
        Timing(
            LOOKUP,
            name,
            pace.time_each(
                partial(answer_line, graph),
                _create_lines(graph, centers, moments),
            ),
        )
        for name, centers, moments in (
            ("지금, 아무 회사", companies, today),
            ("지금, 선이 가장 많은 회사", busiest, today),
            ("과거, 아무 회사", companies, past),
            ("과거, 선이 가장 많은 회사", busiest, past),
        )
    ]


def measure_past_graphs(
    graph: Graph, now: int, random: np.random.Generator, pace: Pace
) -> list[Timing]:
    """디버거가 여는 `/graph`. 시각은 지난 2년의 아무 날이다."""
    companies = random.integers(0, len(graph.companies), _GRAPH_COUNT)
    busiest = Node(COMPANY, find_busiest_company(graph, now))
    choices = {
        "아무 회사": [Node(COMPANY, place) for place in companies.tolist()],
        "선이 가장 많은 회사": [busiest] * _GRAPH_COUNT,
        "아무 테마, 사건, 이슈": _choose_others(graph, random),
    }
    timings = []
    for name, centers in choices.items():
        days = random.integers(1, 2 * 365, len(centers)).tolist()
        questions = [
            {
                "id": format_node_id(graph, center),
                "at": count_seconds(now - day * DAY),
            }
            for center, day in zip(centers, days, strict=True)
        ]
        values = _time_questions(graph, "/graph", questions, pace)
        timings.append(Timing(PAST_GRAPH, name, values))
    return timings


def measure_long_answers(
    graph: Graph, now: int, random: np.random.Generator
) -> list[Timing]:
    """기간을 묻는 것. 답하는 동안 서버는 다른 답을 하지 못한다."""
    companies = random.integers(0, len(graph.companies), _LONG_COUNT)
    busiest = find_busiest_company(graph, now)
    days = graph.parameters.find(now).debugger_days_before
    timings = []
    for path, title, period, create in (
        ("/graph/changes", f"디버거의 {days}일 치", days, _create_node),
        ("/relations/history", "납품사와 고객사의 1년 치", 365, _create_code),
    ):
        ends = {
            "from": count_seconds(now - period * DAY),
            "to": count_seconds(now),
        }
        for owner, places in (
            ("아무 회사", companies.tolist()),
            ("선이 가장 많은 회사", [busiest] * 3),
        ):
            questions = [{**create(graph, place), **ends} for place in places]
            values = _time_questions(graph, path, questions, BUSY)
            timings.append(Timing(OTHER, f"{title}, {owner}", values))
    return timings


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_LOOKUP_COUNT = 2_000
_GRAPH_COUNT = 300
_LONG_COUNT = 200
type _Question = dict[str, str | int]


def _create_lines(
    graph: Graph, companies: np.ndarray, moments: np.ndarray
) -> list[str]:
    """납품사와 고객사를 번갈아 묻는다."""
    commands = ("SUPPLIERS", "CUSTOMERS")
    return [
        f"{commands[i % 2]} {graph.companies[place].code} {count_seconds(at)}"
        for i, (place, at) in enumerate(
            zip(companies.tolist(), moments.tolist(), strict=True)
        )
    ]


def _choose_others(graph: Graph, random: np.random.Generator) -> list[Node]:
    """세 가지를 섞는다. 앞의 몇 개만 재도 고루 들어간다."""
    choices = {
        THEME_NODE: np.arange(len(graph.themes)),
        EVENT: np.unique(graph.events["event"]),
        ISSUE: np.unique(graph.issues["issue"]),
    }
    nodes = [
        Node(kind, number)
        for kind, numbers in choices.items()
        for number in random.choice(numbers, _GRAPH_COUNT // 3).tolist()
    ]
    return [nodes[i] for i in random.permutation(len(nodes)).tolist()]


def _create_node(graph: Graph, company: int) -> _Question:
    return {"id": format_node_id(graph, Node(COMPANY, company))}


def _create_code(graph: Graph, company: int) -> _Question:
    return {"code": str(graph.companies[company].code)}


class _MadeTexts:
    """DB 대신 늘 같은 글자를 바로 준다."""

    async def read_names(self, numbers: Sequence[int]) -> dict[int, str]:
        return dict.fromkeys(numbers, "가상회사의 새 소식")

    async def read_relations(
        self, numbers: Sequence[int]
    ) -> dict[int, RelationText]:
        since = date(2026, 1, 2)
        text = RelationText("가상부품", None, since, ("가상부품",))
        return dict.fromkeys(numbers, text)

    async def read_links(self, numbers: Sequence[int]) -> dict[int, LinkText]:
        text = LinkText(True, "가상 기사", "가상일보", None, 0)
        return dict.fromkeys(numbers, text)

    read_sources = read_links


class _NoPrices:
    """ClickHouse가 답하지 않을 때와 같다."""

    async def read_moves(self, *arguments: object) -> None:
        return None


@dataclass(frozen=True)
class _MemoryService:
    """`GraphService`에서 DB를 뺀 것. 답할 때 쓰는 칸만 있다."""

    graph: Graph
    texts: _MadeTexts = field(default_factory=_MadeTexts)
    prices: _NoPrices = field(default_factory=_NoPrices)
    is_connected: bool = True


def _time_questions(
    graph: Graph, path: str, questions: Sequence[_Question], pace: Pace
) -> list[float]:
    app = create_app(_MemoryService(graph))  # type: ignore[arg-type]
    with asyncio.Runner() as runner:

        def ask(question: _Question) -> bytes:
            return runner.run(_ask(app, path, urlencode(question)))

        # 처음 한 번은 FastAPI가 준비하느라 느리다. 서버도 켤 때 한 번뿐이다.
        ask(questions[0])
        return pace.time_each(ask, questions)


async def _ask(app: FastAPI, path: str, query: str) -> bytes:
    """소켓 없이 앱에 바로 묻는다. 브라우저처럼 압축된 답을 받는다."""
    messages: list[dict[str, Any]] = []
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "path": path,
        "query_string": query.encode(),
        "headers": [(b"accept-encoding", b"gzip")],
    }

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: Any) -> None:
        messages.append(message)

    await app(scope, receive, send)
    if messages[0]["status"] != 200:
        raise RuntimeError(f"{path}?{query}: {messages[0]['status']}")
    return b"".join(message.get("body", b"") for message in messages)
