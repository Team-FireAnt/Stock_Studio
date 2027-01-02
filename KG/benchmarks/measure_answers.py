"""서버가 물음 하나에 답하는 시간 (검증 20).

Alchemy VM이 TCP로 묻는 한 줄과, 디버거와 시세 서버가 HTTP로 묻는 것이다.
HTTP는 서버의 앱을 통째로 불러서, 주소를 읽고 답을 글자(JSON)로 바꿔 압축하는
데까지 잰다. 소켓을 오가는 시간과, 이름이나 제목을 DB에서 읽기를 기다리는
시간만 빠진다.
"""

import asyncio
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date
from functools import partial
from typing import Any
from urllib.parse import urlencode

import numpy as np
from fastapi import FastAPI
from timing import BUSY, LOOKUP, OTHER, PAST_GRAPH, Pace, Target, Timing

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


@dataclass(frozen=True)
class HttpQuestion:
    path: str
    values: Mapping[str, str | int] = field(default_factory=dict)

    def __str__(self) -> str:
        return f"{self.path}?{urlencode(self.values)}"


type HttpAsker = Callable[[HttpQuestion], bytes]


def find_busiest_company(graph: Graph, at: int) -> int:
    """지금 살아 있는 관계의 줄이 가장 많은 회사."""
    relations = graph.relations
    rows = relations.keep_valid(np.arange(len(relations)), at)
    ends = [relations[name][rows] for name in ("from_company", "to_company")]
    companies = np.concatenate(ends)
    return int(np.bincount(companies[companies >= 0]).argmax())


@contextmanager
def open_askers(graphs: Sequence[Graph]) -> Iterator[list[HttpAsker]]:
    """그래프마다 서버의 앱을 하나씩 띄운다. 답은 압축된 채로 온다."""
    apps = [
        create_app(_MemoryService(graph))  # type: ignore[arg-type]
        for graph in graphs
    ]
    with asyncio.Runner() as runner:

        def ask(app: FastAPI, question: HttpQuestion) -> bytes:
            return runner.run(_ask(app, question))

        yield [partial(ask, app) for app in apps]


def create_lookup_lines(
    graph: Graph, now: int, random: np.random.Generator
) -> dict[str, list[str]]:
    """전략이 묻는 납품사와 고객사. 시각은 지금과 지난 3년의 아무 날이다."""
    companies = random.integers(0, len(graph.companies), _LOOKUP_COUNT)
    busiest = np.full(_LOOKUP_COUNT, find_busiest_company(graph, now))
    today = np.full(_LOOKUP_COUNT, now)
    past = now - random.integers(1, 3 * 365, _LOOKUP_COUNT) * DAY
    return {
        name: create_supply_lines(graph, centers, moments)
        for name, centers, moments in (
            ("지금, 아무 회사", companies, today),
            ("지금, 선이 가장 많은 회사", busiest, today),
            ("과거, 아무 회사", companies, past),
            ("과거, 선이 가장 많은 회사", busiest, past),
        )
    }


def create_supply_lines(
    graph: Graph, companies: np.ndarray, moments: np.ndarray
) -> list[str]:
    """TCP로 묻는 한 줄. 납품사와 고객사를 번갈아 묻는다."""
    commands = ("SUPPLIERS", "CUSTOMERS")
    return [
        f"{commands[i % 2]} {graph.companies[place].code} {count_seconds(at)}"
        for i, (place, at) in enumerate(
            zip(companies.tolist(), moments.tolist(), strict=True)
        )
    ]


def create_past_questions(
    graph: Graph, now: int, random: np.random.Generator
) -> dict[str, list[HttpQuestion]]:
    """디버거가 여는 `/graph`. 시각은 지난 2년의 아무 날이다."""
    companies = random.integers(0, len(graph.companies), _GRAPH_COUNT)
    busiest = Node(COMPANY, find_busiest_company(graph, now))
    choices = {
        "아무 회사": [Node(COMPANY, place) for place in companies.tolist()],
        "선이 가장 많은 회사": [busiest] * _GRAPH_COUNT,
        "아무 테마, 사건, 이슈": _choose_others(graph, random),
    }
    questions = {}
    for name, centers in choices.items():
        days = random.integers(1, 2 * 365, len(centers)).tolist()
        questions[name] = [
            create_graph_question(graph, center, now - day * DAY)
            for center, day in zip(centers, days, strict=True)
        ]
    return questions


def create_graph_question(
    graph: Graph, center: Node, at: int
) -> HttpQuestion:
    values = {"id": format_node_id(graph, center), "at": count_seconds(at)}
    return HttpQuestion("/graph", values)


def create_long_questions(
    graph: Graph, now: int, random: np.random.Generator
) -> dict[str, list[HttpQuestion]]:
    """기간을 묻는 것. 답하는 동안 서버는 다른 답을 하지 못한다."""
    companies = random.integers(0, len(graph.companies), _LONG_COUNT)
    busiest = find_busiest_company(graph, now)
    days = graph.parameters.find(now).debugger_days_before
    questions = {}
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
            questions[f"{title}, {owner}"] = [
                HttpQuestion(path, {**create(graph, place), **ends})
                for place in places
            ]
    return questions


def create_relation_questions(
    graph: Graph, now: int, random: np.random.Generator
) -> dict[str, list[HttpQuestion]]:
    """지금 화면이 묻는 것. 시각은 지난 2년의 아무 날이다."""
    places = random.integers(0, len(graph.companies), _RELATION_COUNT)
    days = random.integers(1, 2 * 365, _RELATION_COUNT)
    codes = [str(graph.companies[place].code) for place in places.tolist()]
    moments = [count_seconds(at) for at in (now - days * DAY).tolist()]
    return {
        "계약의 상대, 아무 회사": [
            HttpQuestion("/relations", {"code": code, "t": at})
            for code, at in zip(codes, moments, strict=True)
        ],
        "회사가 속한 테마, 아무 회사": [
            HttpQuestion(f"/companies/{code}/themes", {"t": at})
            for code, at in zip(codes, moments, strict=True)
        ],
        "테마마다 속한 회사 전부": [
            HttpQuestion("/themes/members", {"t": at}) for at in moments
        ],
    }


def measure_lookups(
    graph: Graph, now: int, random: np.random.Generator, pace: Pace
) -> list[Timing]:
    answer = partial(answer_line, graph)
    return [
        Timing(LOOKUP, name, pace.time_each(answer, lines))
        for name, lines in create_lookup_lines(graph, now, random).items()
    ]


def measure_past_graphs(
    graph: Graph, now: int, random: np.random.Generator, pace: Pace
) -> list[Timing]:
    questions = create_past_questions(graph, now, random)
    return _time_questions(graph, PAST_GRAPH, questions, pace)


def measure_long_answers(
    graph: Graph, now: int, random: np.random.Generator
) -> list[Timing]:
    questions = create_long_questions(graph, now, random)
    return _time_questions(graph, OTHER, questions, BUSY)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_LOOKUP_COUNT = 2_000
_GRAPH_COUNT = 300
_LONG_COUNT = 200
_RELATION_COUNT = 300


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


def _create_node(graph: Graph, company: int) -> dict[str, str]:
    return {"id": format_node_id(graph, Node(COMPANY, company))}


def _create_code(graph: Graph, company: int) -> dict[str, str]:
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

    read_window = read_moves


@dataclass(frozen=True)
class _MemoryService:
    """`GraphService`에서 DB를 뺀 것. 답할 때 쓰는 칸만 있다."""

    graph: Graph
    texts: _MadeTexts = field(default_factory=_MadeTexts)
    prices: _NoPrices = field(default_factory=_NoPrices)
    is_connected: bool = True


def _time_questions(
    graph: Graph,
    target: Target,
    questions: Mapping[str, Sequence[HttpQuestion]],
    pace: Pace,
) -> list[Timing]:
    timings = []
    with open_askers([graph]) as (ask,):
        for name, items in questions.items():
            # 처음 한 번은 FastAPI가 준비하느라 느리다. 서버도 켤 때 한 번뿐이다.
            ask(items[0])
            timings.append(Timing(target, name, pace.time_each(ask, items)))
    return timings


async def _ask(app: FastAPI, question: HttpQuestion) -> bytes:
    """소켓 없이 앱에 바로 묻는다. 브라우저처럼 압축된 답을 받는다."""
    messages: list[dict[str, Any]] = []
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "path": question.path,
        "query_string": urlencode(question.values).encode(),
        "headers": [(b"accept-encoding", b"gzip")],
    }

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: Any) -> None:
        messages.append(message)

    await app(scope, receive, send)
    if messages[0]["status"] != 200:
        raise RuntimeError(f"{question}: {messages[0]['status']}")
    return b"".join(message.get("body", b"") for message in messages)
