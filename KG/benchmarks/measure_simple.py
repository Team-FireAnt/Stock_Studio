"""미리 만들어 두지 않는 단순한 방식과 지금 서버의 빠르기를 견준다 (검증 20).

`KG/`에서 `.venv/bin/python benchmarks/measure_simple.py`로 돌린다. DB와 바깥
서버는 쓰지 않는다. 같은 자료에 같은 것을 묻고, 답이 하나라도 다르면 시간을
찍지 않고 멈춘다. 답하는 코드는 모두 서버의 것이고 밑의 표만 다르다.
새 줄 넣기처럼 지금이 더 느린 것도 함께 찍는다.
"""

import gc
import gzip
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial

import numpy as np
from made_changes import ChangeMaker
from made_market import Market, create_market
from measure_all import create_random
from measure_answers import (
    HttpQuestion,
    create_graph_question,
    create_long_questions,
    create_lookup_lines,
    create_past_questions,
    create_relation_questions,
    create_supply_lines,
    open_askers,
)
from measure_changes import apply_rows, time_changes
from measure_loading import load_graph
from measure_scores import (
    create_searching_view,
    create_starts,
    create_traded_values,
)
from simple_tables import ScanGraph, ScanLines, SimpleGraph
from timing import (
    BUSY,
    describe_load,
    describe_machine,
    format_value,
    pad_text,
    time_call,
)

from knowledge_graph.api.line_protocol import answer_line
from knowledge_graph.graph.edges import COMPANY, EVENT, THEME_NODE, Node
from knowledge_graph.graph.follower import LoadedGraph
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.line_table import LineTable
from knowledge_graph.graph.near_tables import NearTables
from knowledge_graph.graph.path_search import create_rules
from knowledge_graph.scores.relatedness import (
    EventStart,
    RelatedCompany,
    calculate_related,
)
from knowledge_graph.storage.graph_rows import GraphRows

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def main() -> None:
    started_at = time.monotonic()
    print(f"{describe_machine()}. {describe_load()}", flush=True)
    market = create_market()
    graphs, loading = _load_graphs(market)
    maker = ChangeMaker(create_random(), graphs.loaded.graph, market.pool)
    # 서버처럼 읽은 줄을 버리고 잰다. 남아 있으면 파이썬이 자꾸 훑는다.
    del market
    gc.collect()
    comparer = _Comparer()
    answers = _compare_answers(comparer, graphs)
    memory = _count_bytes(graphs)
    relation_count = len(graphs.loaded.graph.relations)
    changes = _apply_changes(graphs, maker)
    first_count = comparer.count
    _compare_changed(comparer, graphs, relation_count)
    print(
        f"\n답 {comparer.count:,}개를 지금의 답과 견줬고 모두 같다. 그 가운데 "
        f"{comparer.count - first_count:,}개는 새 줄을 넣은 뒤에 견줬다."
    )
    print("", *_format_answers(answers), sep="\n")
    print("", *_format_versions(answers), sep="\n")
    print("", *_format_costs([*changes, loading, memory]), sep="\n")
    print(f"\n{time.monotonic() - started_at:.0f}초 걸렸다. {describe_load()}")


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 앞의 것에 하나씩 더한 것이다. 뒤로 갈수록 미리 만들어 둔 것이 많다.
_SIMPLE = "단순"
_PERIOD = "기간"
_INDEX = "색인"
_LINES = "선"
_NEAR = "가까운 표"
_VERSIONS = (_SIMPLE, _PERIOD, _INDEX, _LINES, _NEAR)
_TODAY = "지금"

# p99는 백 번은 물어야 뜻이 있다
_P99_COUNT = 100
_LOOKUP_COUNT = 200
_GRAPH_COUNT = 100
_RELATION_COUNT = 100
_SCORE_COUNT = 100
# 단순한 방식이 아주 느린 것은 적게 묻고 p99 대신 가장 느린 것을 적는다
_LONG_COUNT = 10
_MEMBERS_COUNT = 5
_CHANGE_ROUNDS = 100
_LOAD_ROUNDS = 3
_CHANGED_COUNT = 50
_NAME_WIDTH = 46
_COLUMN_WIDTH = 18
_MEGABYTE = 1_000_000
_SLOWEST_NOTE = (
    f"* {_P99_COUNT}번보다 적게 재서 p99 대신 가장 느린 것을 적었다."
)

type _Answers[Question] = Mapping[str, Callable[[Question], object]]


@dataclass(frozen=True)
class _Graphs:
    """자료가 같은 셋. 밑의 표만 다르다."""

    simple: Graph
    period: Graph
    loaded: LoadedGraph


@dataclass(frozen=True)
class _Row:
    """표의 한 줄. 방식마다 잰 값이고, 마지막 방식이 지금의 것이다."""

    name: str
    values: Mapping[str, Sequence[float]]

    @property
    def simple(self) -> Sequence[float]:
        return self.values[_SIMPLE]

    @property
    def today(self) -> Sequence[float]:
        return list(self.values.values())[-1]


@dataclass(frozen=True)
class _NewsView:
    """`calculate_related`가 `LiveView`에서 보는 칸만 있다."""

    at: int
    near: NearTables


class _Comparer:
    """같은 것을 모든 방식에 이어서 묻고, 답이 다르면 멈춘다.

    이어서 물어야 다른 일로 느려진 때가 한 방식에만 몰리지 않는다. 그 대신
    단순한 방식이 캐시를 비워서, 지금의 것은 혼자 잴 때보다 느릴 수 있다.
    """

    def __init__(self) -> None:
        self.count = 0

    def ask[Question](
        self,
        name: str,
        answers: _Answers[Question],
        questions: Sequence[Question],
    ) -> _Row:
        """`answers`의 마지막이 지금의 것이다."""
        versions = list(answers)
        values: dict[str, list[float]] = {version: [] for version in versions}
        for answer in answers.values():
            # 처음 한 번은 준비하느라 느리다
            answer(questions[0])
        for i, question in enumerate(questions):
            first = i % len(versions)
            found = {}
            for version in versions[first:] + versions[:first]:
                elapsed, found[version] = time_call(answers[version], question)
                values[version].append(elapsed)
            self._check_same(name, question, found, versions[-1])
        return _Row(name, values)

    def _check_same(
        self,
        name: str,
        question: object,
        found: Mapping[str, object],
        today: str,
    ) -> None:
        opened = {version: _open_body(found[version]) for version in found}
        expected = opened.pop(today)
        different = [
            version for version in opened if opened[version] != expected
        ]
        if different:
            raise SystemExit(
                f"[{name}] {question}: expected the same answer as today's "
                f"tables but got another from {', '.join(different)}"
            )
        self.count += len(opened)


def _open_body(answer: object) -> object:
    """압축한 것에는 압축한 시각이 적혀 있어서 풀어서 견준다."""
    if isinstance(answer, bytes) and answer.startswith(b"\x1f\x8b"):
        return gzip.decompress(answer)
    return answer


def _load_graphs(market: Market) -> tuple[_Graphs, _Row]:
    """올리는 시간도 잰다. 지금의 것은 선과 가까운 표까지 만든다."""
    simple_times, today_times = [], []
    for _ in range(_LOAD_ROUNDS):
        elapsed, simple = time_call(_load_rows, SimpleGraph, market.rows)
        simple_times.append(elapsed)
        elapsed, loaded = time_call(load_graph, market.rows, market.now)
        today_times.append(elapsed)
    period = _load_rows(ScanGraph, market.rows)
    row = _Row(
        "처음 켤 때 모두 올리기",
        {_SIMPLE: simple_times, _TODAY: today_times},
    )
    return _Graphs(simple, period, loaded), row


def _load_rows(kind: type[Graph], rows: GraphRows) -> Graph:
    graph = kind()
    graph.load(rows)
    return graph


def _compare_answers(comparer: _Comparer, graphs: _Graphs) -> list[_Row]:
    """`measure_all.py`와 같은 씨앗, 같은 순서로 골라서 같은 것을 묻는다."""
    graph, now = graphs.loaded.graph, graphs.loaded.view.at
    long_questions = create_long_questions(graph, now, create_random())
    relation_questions = create_relation_questions(graph, now, create_random())
    random = create_random()
    lines = create_lookup_lines(graph, now, random)
    starts = create_starts(graph, now, random)
    traded_values = create_traded_values(graph, random)
    past_questions = create_past_questions(graph, now, random)
    sources = {_SIMPLE: graphs.simple, _PERIOD: graphs.period, _INDEX: graph}
    lookups = _create_lookups(sources)
    scores = _create_score_answers(graphs, traded_values)
    rows = [
        comparer.ask(f"찾기: {name}", lookups, items[:_LOOKUP_COUNT])
        for name, items in lines.items()
    ]
    rows += [
        comparer.ask(f"점수: {name}", scores, items[:_SCORE_COUNT])
        for name, items in starts.items()
    ]
    requests = {
        **{
            f"과거 그래프: {name}": items[:_GRAPH_COUNT]
            for name, items in past_questions.items()
        },
        **{
            name: items[: _find_count(items[0])]
            for name, items in relation_questions.items()
        },
        **{
            name: items[:_LONG_COUNT] for name, items in long_questions.items()
        },
    }
    return [*rows, *_compare_requests(comparer, sources, requests)]


def _create_lookups(
    sources: Mapping[str, Graph],
) -> dict[str, Callable[[str], str]]:
    return {
        version: partial(answer_line, graph)
        for version, graph in sources.items()
    }


def _create_score_answers(
    graphs: _Graphs, traded_values: Mapping[int, float]
) -> dict[str, Callable[[EventStart], list[RelatedCompany]]]:
    """앞의 넷은 뉴스마다 가까운 종목을 새로 찾는다."""
    loaded = graphs.loaded
    graph, at = loaded.graph, loaded.view.at
    stored = create_searching_view(graph, at).lines
    return {
        _SIMPLE: _create_searcher(graphs.simple, at, traded_values),
        _PERIOD: _create_searcher(graphs.period, at, traded_values),
        _INDEX: _create_searcher(graph, at, traded_values),
        _LINES: _create_searcher(graph, at, traded_values, stored),
        _NEAR: _create_today_scorer(loaded, traded_values),
    }


def _create_searcher(
    graph: Graph,
    at: int,
    traded_values: Mapping[int, float],
    stored: LineTable | None = None,
) -> Callable[[EventStart], list[RelatedCompany]]:
    """`stored`가 없으면 선도 뉴스마다 새로 만든다.

    표가 찾은 것을 기억하므로, 같은 회사를 또 물어도 새로 찾게 매번 만든다.
    """

    def calculate(start: EventStart) -> list[RelatedCompany]:
        lines = ScanLines(graph, at) if stored is None else stored
        rules = create_rules(graph.parameters.find(at))
        view = _NewsView(at, NearTables(lines, rules))
        return calculate_related(
            graph,
            view,  # type: ignore[arg-type]
            start,
            traded_values,
        )

    return calculate


def _create_today_scorer(
    loaded: LoadedGraph, traded_values: Mapping[int, float]
) -> Callable[[EventStart], list[RelatedCompany]]:
    def calculate(start: EventStart) -> list[RelatedCompany]:
        return calculate_related(
            loaded.graph, loaded.view, start, traded_values
        )

    return calculate


def _find_count(question: HttpQuestion) -> int:
    """테마마다 속한 회사는 물음 하나에 표를 수백 번 훑는다."""
    is_members = question.path == "/themes/members"
    return _MEMBERS_COUNT if is_members else _RELATION_COUNT


def _compare_requests(
    comparer: _Comparer,
    sources: Mapping[str, Graph],
    requests: Mapping[str, Sequence[HttpQuestion]],
) -> list[_Row]:
    with open_askers(list(sources.values())) as askers:
        asks = dict(zip(sources, askers, strict=True))
        return [
            comparer.ask(name, asks, questions)
            for name, questions in requests.items()
        ]


def _count_bytes(graphs: _Graphs) -> _Row:
    """표가 붙들고 있는 배열의 크기. 지금의 것은 선과 가까운 표까지다."""
    loaded = graphs.loaded
    today = loaded.graph.byte_count + loaded.view.byte_count
    return _Row(
        "메모리 (MB, 백만 바이트)",
        {
            _SIMPLE: [graphs.simple.byte_count / _MEGABYTE],
            _TODAY: [today / _MEGABYTE],
        },
    )


def _apply_changes(graphs: _Graphs, maker: ChangeMaker) -> list[_Row]:
    """같은 줄을 단순한 것과 지금의 것에 넣는다.

    단순한 방식은 줄을 더하기만 한다. 선과 가까운 표가 없어서 화면에 보낼
    신호도 만들지 않는다.
    """
    loaded, random = graphs.loaded, create_random()

    def measure(rows: GraphRows, at: int) -> dict[str, float]:
        applies = {
            _SIMPLE: partial(graphs.simple.apply, rows),
            _TODAY: partial(apply_rows, loaded, rows, at),
        }
        # 늘 같은 쪽을 먼저 넣으면 그쪽만 식은 캐시로 시작한다
        order = random.permutation(list(applies)).tolist()
        return {version: time_call(applies[version])[0] for version in order}

    found = time_changes(
        measure, maker, loaded.view.at, None, _CHANGE_ROUNDS, BUSY
    )
    return [
        _Row(
            f"넣기: {kind}",
            {
                version: [item[version] for item in times]
                for version in (_SIMPLE, _TODAY)
            },
        )
        for kind, times in found.items()
    ]


def _compare_changed(
    comparer: _Comparer, graphs: _Graphs, first_row: int
) -> None:
    """새 줄을 넣은 뒤에도 답이 같은지. 관계는 `first_row`부터 새 줄이다."""
    graph, now = graphs.loaded.graph, graphs.loaded.view.at
    random = create_random()
    sources = {_SIMPLE: graphs.simple, _TODAY: graph}
    companies = _list_last(graph.relations["from_company"][first_row:])
    places = np.array(companies)
    lines = create_supply_lines(graph, places, np.full(len(places), now))
    comparer.ask("새 줄을 넣은 뒤의 찾기", _create_lookups(sources), lines)
    questions = [
        create_graph_question(graph, node, now)
        for node in _list_changed_nodes(graph, first_row)
    ]
    for items in create_past_questions(graph, now, random).values():
        questions += items[:_CHANGED_COUNT]
    requests = {"새 줄을 넣은 뒤의 그래프": questions}
    _compare_requests(comparer, sources, requests)
    values = create_traded_values(graph, random)
    scores = {
        _SIMPLE: _create_searcher(graphs.simple, now, values),
        _TODAY: _create_today_scorer(graphs.loaded, values),
    }
    starts = [EventStart((company,)) for company in companies]
    comparer.ask("새 줄을 넣은 뒤의 점수", scores, starts)


def _list_changed_nodes(graph: Graph, first_row: int) -> list[Node]:
    """방금 넣은 줄에 적힌 회사, 테마, 사건."""
    relations = graph.relations
    numbers = {
        COMPANY: relations["from_company"][first_row:],
        THEME_NODE: relations["to_theme"][first_row:],
        EVENT: graph.events["event"],
    }
    return [
        Node(kind, number)
        for kind, column in numbers.items()
        for number in _list_last(column)
    ]


def _list_last(numbers: np.ndarray) -> list[int]:
    """나중에 넣은 것부터 서로 다른 `_CHANGED_COUNT`개. 없음(-1)은 뺀다."""
    found = dict.fromkeys(numbers[numbers >= 0][::-1].tolist())
    return list(found)[:_CHANGED_COUNT]


def _format_answers(rows: Iterable[_Row]) -> list[str]:
    return [
        "물음 하나에 답하는 시간 (ms, 가운데 / p99). "
        "몇 배는 가운데 값끼리 견준 것이고, 1보다 작으면 지금이 느리다.",
        _format_line("물은 것", _SIMPLE, _TODAY, "몇 배 빠른가", "횟수"),
        *(
            _format_line(
                f"  {row.name}",
                _describe(row.simple),
                _describe(row.today),
                _describe_ratio(row.simple, row.today),
                f"{len(row.today):,}",
            )
            for row in rows
        ),
        _SLOWEST_NOTE,
    ]


def _format_line(name: str, *cells: str) -> str:
    padded = [pad_text(cell, _COLUMN_WIDTH, is_right=True) for cell in cells]
    return pad_text(name, _NAME_WIDTH) + "".join(padded)


def _describe(values: Sequence[float]) -> str:
    median = format_value(float(np.median(values)))
    if len(values) < _P99_COUNT:
        return f"{median} / {format_value(max(values))}*"
    return f"{median} / {format_value(float(np.quantile(values, 0.99)))}"


def _describe_ratio(above: Sequence[float], below: Sequence[float]) -> str:
    return f"{format_value(float(np.median(above) / np.median(below)))}배"


def _format_versions(rows: Iterable[_Row]) -> list[str]:
    """점수에서만 선과 가까운 표를 쓴다. 나머지는 색인까지가 지금의 것이다."""
    return [
        "하나씩 더할 때마다 (ms, 가운데). 빈칸은 그 물음에 쓰지 않는 것이다.",
        _format_line("물은 것", *_VERSIONS),
        *(
            _format_line(
                f"  {row.name}",
                *(
                    format_value(float(np.median(row.values[version])))
                    if version in row.values
                    else ""
                    for version in _VERSIONS
                ),
            )
            for row in rows
        ),
    ]


def _format_costs(rows: Iterable[_Row]) -> list[str]:
    return [
        "미리 만들어 두느라 드는 것 (ms, 가운데 / p99). "
        "몇 배가 1보다 크면 지금이 더 든다.",
        _format_line("하는 일", _SIMPLE, _TODAY, "몇 배 드나", "횟수"),
        *(_format_cost(row) for row in rows),
        _SLOWEST_NOTE,
    ]


def _format_cost(row: _Row) -> str:
    """메모리처럼 한 번만 잰 것은 값 하나만 적는다."""
    is_single = len(row.today) == 1
    cells = [
        format_value(values[0]) if is_single else _describe(values)
        for values in (row.simple, row.today)
    ]
    ratio = _describe_ratio(row.today, row.simple)
    return _format_line(f"  {row.name}", *cells, ratio, f"{len(row.today):,}")


if __name__ == "__main__":
    main()
