"""답에 적는 번호와, 번호를 들고 온 물음 (검증 10)."""

import asyncio
from collections.abc import Callable

import httpx
import pytest
from fastapi.testclient import TestClient
from kit import COMPANIES, CONTRACT_TITLE, BuildKit, create_contract_fields
from late_database import LateDatabase

from knowledge_graph.api.http_app import create_app
from knowledge_graph.api.questions import GRAPH_NUMBER
from knowledge_graph.api.service import GraphService
from knowledge_graph.clock import now
from knowledge_graph.errors import GraphBehindError
from knowledge_graph.graph.follower import GraphFollower
from knowledge_graph.prices.daily_prices import FixedPrices

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

CODE = COMPANIES[0].code
PERIOD = "from=2026-12-01T00:00:00%2B09:00&to=2026-12-30T00:00:00%2B09:00"


@pytest.mark.parametrize(
    "path",
    [
        f"/graph?id=company:{CODE}",
        f"/graph/changes?id=company:{CODE}&{PERIOD}",
        f"/relations?code={CODE}",
        f"/relations/history?code={CODE}&{PERIOD}",
        "/themes/members",
        f"/companies/{CODE}/themes",
    ],
)
def test_v10_every_answer_tells_its_number(
    sample_client: TestClient, path: str
) -> None:
    """번호를 들고 물어도 JSON은 같다."""
    last_change = sample_client.get("/health").json()["last_change"]
    answer = sample_client.get(path)
    assert answer.status_code == 200
    assert answer.headers[GRAPH_NUMBER] == str(last_change)
    again = sample_client.get(
        path, headers={GRAPH_NUMBER: answer.headers[GRAPH_NUMBER]}
    )
    assert again.json() == answer.json()


@pytest.mark.parametrize("number", ["", "-1", "1.5", "abc", "9" * 20])
def test_v10_unreadable_number_is_refused(
    sample_client: TestClient, number: str
) -> None:
    """모른 척 옛 답을 주면 잘못 보낸 것을 아무도 모른다."""
    answer = sample_client.get(
        "/themes/members", headers={GRAPH_NUMBER: number}
    )
    assert answer.status_code == 400
    assert answer.json()["error"]["code"] == "bad_request"
    assert GRAPH_NUMBER in answer.json()["error"]["message"]


def test_v10_number_not_in_database_is_503(
    sample_client: TestClient,
) -> None:
    """아직 없는 번호인지 늦는 것인지 알 수 없어 똑같이 답한다."""
    headers = {GRAPH_NUMBER: "9" * 19}
    answer = sample_client.get("/themes/members", headers=headers)
    assert answer.status_code == 503
    assert set(answer.json()) == {"error"}
    assert answer.json()["error"]["code"] == "graph_behind"
    assert sample_client.get("/health", headers=headers).status_code == 200


def test_v10_number_covers_what_came_while_answering(
    kit: BuildKit, monkeypatch: pytest.MonkeyPatch
) -> None:
    """답을 만드는 사이에 넣은 것이 답에 섞여도 번호가 그보다 작지 않다."""
    service = GraphService(kit.url, FixedPrices(()))
    follower = GraphFollower(kit.url)
    read_relations = service.texts.read_relations

    async def read_after_change(seqs: list[int]) -> dict:
        _add_contract(kit)
        service.loaded.apply(follower.read_rows(service.loaded), now())
        return await read_relations(seqs)

    monkeypatch.setattr(service.texts, "read_relations", read_after_change)
    before = service.graph.last_change

    async def ask(client: httpx.AsyncClient) -> httpx.Response:
        return await client.get(f"/relations?code={CODE}")

    answer = asyncio.run(_ask_service(service, ask))
    follower.close()
    assert service.graph.last_change > before
    assert answer.headers[GRAPH_NUMBER] == str(service.graph.last_change)


def test_v10_reconnected_service_has_every_number(kit: BuildKit) -> None:
    """끊긴 사이에 바뀐 것을 기다리던 물음이, 빠진 것 없는 답을 받는다."""
    database = LateDatabase(kit.url)
    service = GraphService(database.url, FixedPrices(()))

    async def follow() -> None:
        following = asyncio.create_task(service.follow())
        database.cut()
        for buyer in COMPANIES[1:]:
            _add_contract(kit, buyer.name)
        number = kit.graph.last_change
        with pytest.raises(GraphBehindError):
            await service.wait_number(number)
        database.restore()
        await service.wait_number(number)
        assert service.graph.last_change == number
        service.stop()
        await following
        assert await service.compare() == []
        await service.close()

    asyncio.run(follow())
    database.close()


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _add_contract(kit: BuildKit, buyer: str = COMPANIES[1].name) -> None:
    fields = create_contract_fields(buyer=buyer)
    kit.receive_disclosure(CONTRACT_TITLE, fields)
    kit.run()


async def _ask_service(service: GraphService, ask: Callable) -> httpx.Response:
    transport = httpx.ASGITransport(create_app(service))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://graph"
    ) as client:
        await service.open()
        try:
            return await ask(client)
        finally:
            await service.close()
