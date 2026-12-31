"""새 화면과 디버거에 주는 것 (검증 1, 2, 4, 16)."""

from collections.abc import Mapping
from itertools import product
from typing import Any

from busy_day import run_busy_day
from conftest import open_client
from fastapi.testclient import TestClient
from kit import OPENED_AT, BuildKit

from knowledge_graph.moments import (
    DAY,
    convert_seconds,
    count_seconds,
    format_moment,
    parse_moment,
)
from knowledge_graph.prices.daily_prices import FixedPrices

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

SAMPLE_START = parse_moment("2026-01-02T09:00:00+09:00")
SAMPLE_END = parse_moment("2026-12-29T18:00:00+09:00")


def test_v16_changes_lead_to_graph_of_that_moment(
    sample_client: TestClient,
) -> None:
    """회사와 테마 전부. 첫 모습에 바뀐 것을 끝까지 적용한다."""
    centers = [f"company:99{number:04d}" for number in range(10, 401, 10)]
    centers += [f"theme:T{number:02d}" for number in range(1, 11)]
    middle = (SAMPLE_START + SAMPLE_END) // 2
    for center in centers:
        _check_same_end(sample_client, center, SAMPLE_START, middle)
        _check_same_end(sample_client, center, middle, SAMPLE_END)


def test_v16_changes_lead_to_graph_on_busy_day(kit: BuildKit) -> None:
    """정정, 해지, 합치기, 떼기를 모두 지나도 같다. 사건과 이슈까지 본다."""
    moments = [_round_up(moment) for moment in run_busy_day(kit)]
    events = kit.fetch_rows("SELECT DISTINCT event_id FROM 지식.events")
    issues = kit.fetch_rows("SELECT DISTINCT issue_id FROM 지식.issues")
    centers = [
        *(f"company:9900{number}0" for number in range(1, 7)),
        "theme:T1",
        *(f"event:{event}" for (event,) in events),
        *(f"issue:{issue}" for (issue,) in issues),
    ]
    with open_client(kit.url, FixedPrices(())) as client:
        for center, last in product(centers, moments):
            _check_same_end(client, center, OPENED_AT, last)


def test_v16_changes_can_stop_at_any_moment(kit: BuildKit) -> None:
    """막대를 멈춘 때까지만 적용해도 그때 물은 모습과 같다."""
    moments = [_round_up(moment) for moment in run_busy_day(kit)]
    center = "company:990010"
    with open_client(kit.url, FixedPrices(())) as client:
        log = _ask_changes(client, center, OPENED_AT, moments[-1])
        for moment in moments:
            answer = _ask(client, center, moment, limit=_CHANGE_LIMIT)
            assert _apply(log, center, moment) == _take_picture(answer)


def test_v1_screen_hides_what_was_not_known(sample_client: TestClient) -> None:
    """해지된 계약도 해지를 알기 전의 시각으로 물으면 그대로 보인다."""
    terminated_at = parse_moment("2026-10-15T16:08:00+09:00")
    pictures = [
        _take_picture(_ask(sample_client, "company:990170", at))
        for at in (terminated_at - 1_000_000, terminated_at + DAY)
    ]
    pair = "company:990170", "company:990130", "supply"
    assert pair in pictures[0]["edges"]
    assert pair not in pictures[1]["edges"]


def test_v4_screen_tells_unknown_from_none(sample_client: TestClient) -> None:
    unknown = _ask(sample_client, "company:999999", SAMPLE_END)
    assert [unknown[name] for name in ("nodes", "edges", "counts")] == [
        None
    ] * 3
    early = _ask(sample_client, "company:990010", SAMPLE_START - 300 * DAY)
    assert early["counts"]["supply"] is None
    late = _ask(sample_client, "company:990010", SAMPLE_END)
    assert late["counts"]["ownership"] is None
    assert isinstance(late["counts"]["supply"], int)


def test_v4_screen_counts_more_than_it_shows(
    sample_client: TestClient,
) -> None:
    """종류마다 몇 개만 주고, 전체 개수는 따로 알려 준다."""
    answer = _ask(sample_client, "company:990170", SAMPLE_END)
    shown = [edge for edge in answer["edges"] if edge["kind"] == "supply"]
    assert len(shown) <= 5
    more = _ask_more(sample_client, "company:990170", "supply")
    assert len(more["edges"]) == answer["counts"]["supply"]
    assert {edge["kind"] for edge in more["edges"]} == {"supply"}


def test_v2_old_story_keeps_its_company_and_issue(
    sample_client: TestClient,
) -> None:
    """옛 사건을 가운데 두어도 그림이 비지 않는다. 빼는 것은 둘레의 옛 사건뿐이다."""
    [issue] = _ask_more(sample_client, "company:990010", "issue")["nodes"]
    events = _ask_more(sample_client, issue["id"], "part_of")["nodes"]
    assert len(events) == 2
    first = _ask(sample_client, issue["id"], SAMPLE_END)
    assert [edge["kind"] for edge in first["edges"]] == ["issue"]
    assert first["counts"]["part_of"] == 2
    for event in events:
        edges = _ask(sample_client, event["id"], SAMPLE_END)["edges"]
        assert {"subject", "part_of"} <= {edge["kind"] for edge in edges}


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

type _Picture = dict[str, dict[Any, Any]]
# 바뀐 목록에는 종류마다 near_table_size개까지 들어 있다
_CHANGE_LIMIT = 50


def _round_up(moment: int) -> int:
    """바깥에는 초까지만 준다. 그 초가 되면 안 것이다."""
    return convert_seconds(count_seconds(moment))


def _check_same_end(
    client: TestClient, center: str, first: int, last: int
) -> None:
    """합친 사건이면 `/graph`의 가운데가 남은 사건으로 바뀐다."""
    log = _ask_changes(client, center, first, last)
    answer = _ask(client, center, last, limit=_CHANGE_LIMIT)
    picture = _apply(log, answer["center"]["id"], last)
    assert picture == _take_picture(answer), (center, first, last)


def _ask_more(client: TestClient, center: str, kind: str) -> dict:
    return _ask(client, center, SAMPLE_END, kind=kind, limit=100)


def _ask(
    client: TestClient, center: str, at: int, **values: int | str
) -> dict:
    values = {"id": center, "at": format_moment(at), **values}
    response = client.get("/graph", params=values)
    assert response.status_code == 200, response.text
    return response.json()


def _ask_changes(
    client: TestClient, center: str, first: int, last: int
) -> dict:
    values = {
        "id": center,
        "from": format_moment(first),
        "to": format_moment(last),
    }
    response = client.get("/graph/changes", params=values)
    assert response.status_code == 200, response.text
    return response.json()


def _apply(log: Mapping[str, Any], center: str, at: int) -> _Picture:
    """받는 쪽이 하는 일. `at`까지의 것만 차례로 적용한다."""
    nodes = {node["id"]: node["name"] for node in log["start"]["nodes"]}
    edges = {_find_key(edge): edge for edge in log["start"]["edges"]}
    for change in log["changes"]:
        if parse_moment(change["at"]) > at:
            break
        if "node" in change:
            node = change["node"]
            _apply_one(nodes, change["do"], node["id"], node["name"])
        else:
            edge = change["edge"]
            _apply_one(edges, change["do"], _find_key(edge), edge)
    nodes.pop(center, None)
    return {
        "nodes": nodes,
        "edges": {key: edge["strength"] for key, edge in edges.items()},
    }


def _apply_one(items: dict, action: str, key: Any, value: Any) -> None:
    """없던 것을 고치거나 지우라고 하면 실패한다."""
    assert (key in items) is (action != "add"), (action, key)
    if action == "remove":
        del items[key]
    else:
        items[key] = value


def _take_picture(answer: Mapping[str, Any]) -> _Picture:
    """`/graph`의 답에서 견줄 것만 뽑는다."""
    return {
        "nodes": {node["id"]: node["name"] for node in answer["nodes"] or ()},
        "edges": {
            _find_key(edge): edge["strength"] for edge in answer["edges"] or ()
        },
    }


def _find_key(edge: Mapping[str, Any]) -> tuple[str, str, str]:
    return edge["from"], edge["to"], edge["kind"]
