"""바깥에 주는 JSON이 관계 명세의 예시와 칸 하나까지 같은지 (검증 4, 16).

명세의 문서를 그대로 읽어 견준다. 명세의 예시가 바뀌면 이 시험이 먼저 안다.
"""

import json
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import pytest
from busy_day import run_busy_day
from conftest import SAMPLE_NOW, open_client
from fastapi.testclient import TestClient
from kit import OPENED_AT, BuildKit

from knowledge_graph.moments import (
    convert_seconds,
    count_seconds,
    format_moment,
)
from knowledge_graph.prices.daily_prices import FixedPrices
from knowledge_graph.reading.answer_shapes import ArticleShape, EventShape

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

SPEC = Path(__file__).parents[2] / "knowledge-graph-spec.md"
# 명세에 예시가 없이 말로만 적힌 설명의 칸. docs/interfaces.md 6장에 적었다.
DETAIL_KEYS = {
    "company": ["code", "recent_event_count"],
    "issue": ["started_on", "last_news_at", "articles_by_day"],
    "theme": ["average_change", "risen_percent", "source"],
}


def test_event_graph_has_keys_of_spec(kit: BuildKit) -> None:
    """예시의 가운데가 사건이다. 설명의 칸까지 모두 견준다."""
    spec = _read_example("10.2")
    answers = _ask_every_event(kit)
    for answer in answers:
        _check_graph_keys(answer, spec)
        detail, expected = answer["center"]["detail"], spec["center"]["detail"]
        assert list(detail) == list(expected)
        _check_all_keys(detail["sources"], expected["sources"][0])
    edges = [edge for answer in answers for edge in answer["edges"]]
    assert {"next", "subject", "related"} <= {edge["kind"] for edge in edges}


@pytest.mark.parametrize(
    "center", ["company:990110", "company:990170", "issue", "theme:T02"]
)
def test_other_graphs_have_keys_of_spec(
    sample_client: TestClient, center: str
) -> None:
    if center == "issue":
        center = _find_any_issue(sample_client)
    answer = _ask(sample_client, center, SAMPLE_NOW)
    _check_graph_keys(answer, _read_example("10.2"))
    kind = answer["center"]["type"]
    assert list(answer["center"]["detail"]) == DETAIL_KEYS[kind]
    assert answer["edges"]


def test_unknown_graph_has_keys_of_spec(sample_client: TestClient) -> None:
    answer = _ask(sample_client, "company:999999", SAMPLE_NOW)
    spec = _read_example("10.2")
    assert list(answer) == list(spec)
    assert list(answer["center"]) == list(spec["center"])


def test_edges_use_words_of_spec(kit: BuildKit) -> None:
    """`source`는 글이 아니라 화면이 가려 볼 수 있는 정해진 말이다."""
    spec = {edge["kind"]: edge for edge in _read_example("10.2")["edges"]}
    edges = [
        edge for answer in _ask_every_event(kit) for edge in answer["edges"]
    ]
    for edge in edges:
        example = spec.get(edge["kind"])
        if example is not None:
            assert edge["directed"] is example["directed"]
            assert edge["label"] == example["label"]
        is_calculated = edge["kind"] == "related"
        words = {"계산"} if is_calculated else {"뉴스", "공시"}
        assert edge["source"] in words, edge


def test_changes_have_keys_of_spec(kit: BuildKit) -> None:
    last = _round_up(max(run_busy_day(kit)))
    spec = _read_example("10.3")
    edge_change, node_change = spec["changes"]
    values = {
        "from": format_moment(OPENED_AT),
        "to": format_moment(last),
    }
    centers = [f"company:9900{number}0" for number in range(1, 7)]
    with open_client(kit.url, FixedPrices(())) as client:
        logs = [
            client.get("/graph/changes", params={"id": center, **values}).json()
            for center in centers
        ]
    changes = [change for log in logs for change in log["changes"]]
    assert {change["do"] for change in changes} == {"add", "update", "remove"}
    for log in logs:
        assert list(log) == list(spec)
        assert list(log["start"]) == list(spec["start"])
        _check_all_keys(log["start"]["edges"], spec["start"]["edges"][0])
        _check_version_keys(log["start"]["nodes"], node_change["node"])
    for change in changes:
        example = edge_change if "edge" in change else node_change
        assert list(change) == list(example)
    _check_all_keys(
        (change["edge"] for change in changes if "edge" in change),
        edge_change["edge"],
    )
    _check_version_keys(
        [change["node"] for change in changes if "node" in change],
        node_change["node"],
    )


def test_answer_of_ai_has_keys_of_spec() -> None:
    spec = _read_example("5.2")
    assert list(ArticleShape.model_fields) == list(spec)
    assert list(EventShape.model_fields) == list(spec["events"][0])
    assert ArticleShape.model_validate_json(json.dumps(spec))


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _read_example(section: str) -> dict[str, Any]:
    """명세의 그 절에 처음 나오는 JSON."""
    text = SPEC.read_text(encoding="utf-8")
    pattern = rf"^### {re.escape(section)} .*?^```json\n(.*?)^```"
    found = re.search(pattern, text, re.MULTILINE | re.DOTALL)
    assert found is not None, f"no example in section {section}"
    return json.loads(found.group(1))


def _round_up(moment: int) -> int:
    """바깥에는 초까지만 준다. 그 초가 되면 안 것이다."""
    return convert_seconds(count_seconds(moment))


def _ask_every_event(kit: BuildKit) -> list[dict[str, Any]]:
    """바쁜 하루가 끝난 뒤에 남아 있는 사건. 떼어 낸 사건은 뺀다."""
    last = _round_up(max(run_busy_day(kit)))
    events = kit.fetch_rows("SELECT DISTINCT event_id FROM 지식.events")
    with open_client(kit.url, FixedPrices(())) as client:
        answers = [_ask(client, f"event:{event}", last) for (event,) in events]
    known = [answer for answer in answers if answer["edges"] is not None]
    assert known
    return known


def _ask(client: TestClient, center: str, at: int) -> dict[str, Any]:
    values = {"id": center, "at": format_moment(at)}
    response = client.get("/graph", params=values)
    assert response.status_code == 200, response.text
    return response.json()


def _find_any_issue(client: TestClient) -> str:
    """회사를 가운데 두면 그 회사의 이슈가 둘레에 있다."""
    values = {"id": "company:990140", "kind": "issue", "limit": 1}
    answer = client.get("/graph", params=values).json()
    return answer["edges"][0]["to"]


def _check_graph_keys(
    answer: Mapping[str, Any], spec: Mapping[str, Any]
) -> None:
    assert list(answer) == list(spec)
    assert list(answer["center"]) == list(spec["center"])
    _check_all_keys(answer["nodes"], spec["nodes"][0])
    _check_all_keys(answer["edges"], spec["edges"][0])
    for count in answer["counts"].values():
        assert count is None or isinstance(count, int)


def _check_all_keys(
    items: Iterable[Mapping[str, Any]], example: Mapping[str, Any]
) -> None:
    for item in items:
        assert list(item) == list(example)


def _check_version_keys(
    nodes: Iterable[Mapping[str, Any]], example: Mapping[str, Any]
) -> None:
    """예시의 점은 사건이다. 단계는 사건에만 있다."""
    for node in nodes:
        is_event = node["type"] == "event"
        expected = [key for key in example if key != "stage" or is_event]
        assert list(node) == expected
