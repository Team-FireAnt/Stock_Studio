"""docs/interfaces.md 6장의 주소 (검증 1, 2, 4)."""

import json
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

import pytest
from conftest import open_client
from fastapi.testclient import TestClient

from knowledge_graph.errors import PriceError
from knowledge_graph.moments import DAY, count_seconds, parse_moment
from knowledge_graph.prices.daily_prices import DailyPrices
from knowledge_graph.settings import SAMPLE_FILE

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 시험 자료와 그 "지금", 그리고 공시를 받기 시작하기 한참 전
SAMPLE = json.loads(SAMPLE_FILE.read_text(encoding="utf-8"))
PRESENT = parse_moment("2026-12-30T09:30:00+09:00")
BEFORE_COVERAGE = parse_moment("2025-06-02T09:00:00+09:00")
CENTER = "990010"


class BrokenPrices:
    """ClickHouse가 답하지 않을 때."""

    def read_daily(self, first: date, last: date) -> DailyPrices:
        raise PriceError(f"prices: could not read {first} to {last}")


def test_v4_health_tells_last_change(sample_client: TestClient) -> None:
    answer = sample_client.get("/health").json()
    assert answer["ok"] is True
    assert answer["last_change"] > 1_000


def test_relations_have_shape_of_screen(sample_client: TestClient) -> None:
    answer = _ask_relations(sample_client, CENTER, PRESENT)
    assert list(answer) == [
        "center",
        "nodes",
        "edges",
        "contracts",
        "keywords",
        "co_movement",
    ]
    assert answer["center"] == CENTER
    assert answer["nodes"][0]["code"] == CENTER
    codes = {node["code"] for node in answer["nodes"]}
    for edge in answer["edges"]:
        assert {edge["from"], edge["to"]} <= codes
        assert CENTER in (edge["from"], edge["to"])
        assert edge["kind"] == "supplies"


def test_relations_have_one_edge_for_each_direction(
    sample_client: TestClient,
) -> None:
    """계약이 여럿이어도 선은 하나고, 계약은 모두 따로 준다."""
    answer = _ask_relations(sample_client, CENTER, PRESENT)
    pairs = [(edge["from"], edge["to"]) for edge in answer["edges"]]
    contract_pairs = [
        (item["from"], item["to"]) for item in answer["contracts"]
    ]
    assert len(pairs) == len(set(pairs))
    assert set(pairs) == set(contract_pairs)
    assert len(contract_pairs) > len(pairs)


def test_relations_put_newest_contract_first(
    sample_client: TestClient,
) -> None:
    answer = _ask_relations(sample_client, CENTER, PRESENT)
    days = [contract["since"] for contract in answer["contracts"]]
    assert days == sorted(days, reverse=True)
    counts = [len(item["contracts"]) for item in answer["keywords"]]
    assert counts == sorted(counts, reverse=True)
    for item in answer["keywords"]:
        assert all(found in answer["contracts"] for found in item["contracts"])


def test_relations_match_live_contracts_of_sample(
    sample_client: TestClient,
) -> None:
    """시험 자료에 적힌 계약과 하나씩 맞춰 본다."""
    for company in SAMPLE["companies"]:
        code = company["code"]
        answer = _ask_relations(sample_client, code, PRESENT)
        found = sorted(
            (item["from"], item["to"], item["content"], item["since"])
            for item in answer["contracts"]
        )
        assert found == _list_live_contracts(code)


def test_v2_corrected_contract_links_to_last_correction(
    sample_client: TestClient,
) -> None:
    corrected_at = parse_moment("2026-09-02T15:20:00+09:00")
    before, after = (
        _find_contract(sample_client, "990170", "990110", at)
        for at in (corrected_at, corrected_at + DAY)
    )
    assert before["link"] != after["link"]
    assert before["since"] == after["since"] == "2026-07-17"


def test_v2_terminated_contract_is_seen_only_before(
    sample_client: TestClient,
) -> None:
    terminated_at = parse_moment("2026-10-15T16:08:00+09:00")
    before = _ask_relations(sample_client, "990170", terminated_at)
    after = _ask_relations(sample_client, "990170", terminated_at + DAY)
    pair = "990170", "990130"
    assert pair in [(item["from"], item["to"]) for item in before["edges"]]
    assert pair not in [(item["from"], item["to"]) for item in after["edges"]]


def test_v4_relations_tell_unknown_from_none(
    sample_client: TestClient,
) -> None:
    names = "edges", "contracts", "keywords"
    for code, at in (("999999", PRESENT), (CENTER, BEFORE_COVERAGE)):
        answer = _ask_relations(sample_client, code, at)
        assert [answer[name] for name in names] == [None] * 3
        assert answer["co_movement"] is None
    # 990300은 시험 자료에 계약이 하나도 없다
    answer = _ask_relations(sample_client, "990300", PRESENT)
    assert [answer[name] for name in names] == [[]] * 3


def test_co_movement_counts_days_center_rose(
    sample_client: TestClient,
) -> None:
    answer = _ask_relations(sample_client, CENTER, PRESENT)
    movement = answer["co_movement"]
    assert movement["started_on"] == "2026-12-01"
    assert movement["window_days"] == 120
    pairs = {(item["from"], item["to"]) for item in movement["pairs"]}
    assert pairs == {(edge["from"], edge["to"]) for edge in answer["edges"]}
    # 가운데 회사가 오른 날은 어느 상대에게나 같은 날이다
    risen = {
        tuple(sorted(item["hit_days"] + item["miss_days"]))
        for item in movement["pairs"]
    }
    assert len(risen) == 1
    assert max(*risen) < movement["started_on"]
    assert all(-1 <= item["score"] <= 1 for item in movement["pairs"])


def test_v4_relations_without_prices_lose_only_co_movement(
    sample_url: str,
) -> None:
    with open_client(sample_url, BrokenPrices()) as client:
        answer = _ask_relations(client, CENTER, PRESENT)
    assert answer["co_movement"] is None
    assert answer["edges"]


def test_history_starts_with_state_at_from(sample_client: TestClient) -> None:
    first, last = parse_moment("2026-03-02T00:00:00+09:00"), PRESENT
    history = _ask_history(sample_client, CENTER, first, last)
    moments = [row["known_at"] for row in history]
    assert moments == sorted(set(moments))
    assert moments[0] <= count_seconds(first) < moments[1]
    assert moments[-1] <= count_seconds(last)


@pytest.mark.parametrize("code", [CENTER, "990110", "990170", "990300"])
def test_v1_history_agrees_with_every_moment(
    sample_client: TestClient, code: str
) -> None:
    first = parse_moment("2026-01-02T00:00:00+09:00")
    history = _ask_history(sample_client, code, first, PRESENT)
    for row in history[1:]:
        at = parse_moment(str(row["known_at"]))
        edges = _ask_relations(sample_client, code, at)["edges"]
        assert row["suppliers"] == _list_codes(edges, "from", "to", code)
        assert row["customers"] == _list_codes(edges, "to", "from", code)


def test_v4_history_before_coverage_is_null(
    sample_client: TestClient,
) -> None:
    [first, *_] = _ask_history(
        sample_client, CENTER, BEFORE_COVERAGE, PRESENT
    )
    assert first["suppliers"] is None and first["customers"] is None
    [only] = _ask_history(sample_client, "999999", BEFORE_COVERAGE, PRESENT)
    assert only["suppliers"] is None and only["customers"] is None


def test_theme_members_match_sample(sample_client: TestClient) -> None:
    answer = sample_client.get("/themes/members", params={"t": _now()}).json()
    found = {theme["id"]: theme["codes"] for theme in answer["themes"]}
    assert found == {
        theme["id"]: sorted(theme["codes"]) for theme in SAMPLE["themes"]
    }


def test_v4_themes_before_first_list_are_null(
    sample_client: TestClient,
) -> None:
    values = {"t": count_seconds(BEFORE_COVERAGE)}
    for path in ("/themes/members", f"/companies/{CENTER}/themes"):
        answer = sample_client.get(path, params=values).json()
        assert answer == {"themes": None}
    unknown = sample_client.get("/companies/999999/themes").json()
    assert unknown == {"themes": None}


def test_company_themes_agree_with_members(sample_client: TestClient) -> None:
    values = {"t": _now()}
    members = sample_client.get("/themes/members", params=values).json()
    path = f"/companies/{CENTER}/themes"
    answer = sample_client.get(path, params=values).json()
    assert [theme["id"] for theme in answer["themes"]] == [
        theme["id"] for theme in members["themes"] if CENTER in theme["codes"]
    ]


@pytest.mark.parametrize(
    "path",
    [
        "/relations",
        "/relations?code=990010&t=yesterday",
        "/relations/history?code=990010",
        "/relations/history?code=990010&from=1800000000&to=1700000000",
        "/themes/members?t=99999999999999999999",
        "/graph",
        "/graph?id=planet:3",
        "/graph?id=company:990010&limit=0",
        "/graph?id=company:990010&kind=supplies",
        "/graph/changes?id=company:990010&from=1700000000",
        "/graph/impact?id=company:990010",
    ],
)
def test_wrong_question_is_told_in_korean(
    sample_client: TestClient, path: str
) -> None:
    response = sample_client.get(path)
    error = response.json()["error"]
    assert response.status_code == 400
    assert error["code"] == "bad_request"
    assert error["message"].startswith("다음 값을 다시 확인해 주세요")


def test_unknown_address_is_not_found(sample_client: TestClient) -> None:
    response = sample_client.get("/nowhere")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_large_answer_is_compressed(sample_client: TestClient) -> None:
    values = {"code": CENTER, "t": _now()}
    large = sample_client.get("/relations", params=values)
    small = sample_client.get("/health")
    assert large.headers["content-encoding"] == "gzip"
    assert "content-encoding" not in small.headers


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _now() -> int:
    return count_seconds(PRESENT)


def _ask_relations(client: TestClient, code: str, at: int) -> dict:
    values = {"code": code, "t": count_seconds(at)}
    response = client.get("/relations", params=values)
    assert response.status_code == 200, response.text
    return response.json()


def _ask_history(
    client: TestClient, code: str, first: int, last: int
) -> list[dict]:
    values = {
        "code": code,
        "from": count_seconds(first),
        "to": count_seconds(last),
    }
    answer = client.get("/relations/history", params=values).json()
    assert answer["code"] == code
    return answer["relations"]


def _find_contract(
    client: TestClient, seller: str, buyer: str, at: int
) -> Mapping[str, Any]:
    contracts = _ask_relations(client, seller, at)["contracts"]
    [found] = [item for item in contracts if item["to"] == buyer]
    return found


def _list_codes(
    edges: Sequence[Mapping[str, str]], side: str, other: str, code: str
) -> list[str]:
    return sorted({edge[side] for edge in edges if edge[other] == code})


def _list_live_contracts(code: str) -> list[tuple[str, str, str, str]]:
    """시험 자료의 계약에서 아직 끝나지 않은 것."""
    return sorted(
        (
            item["seller"],
            item["buyer"],
            item["product"],
            item["disclosed_at"][:10],
        )
        for item in SAMPLE["contracts"]
        if item["buyer"] is not None
        and code in (item["seller"], item["buyer"])
        and item["terminated_at"] is None
        and (item["corrected"] or item)["ends_on"] >= "2026-12-30"
    )
