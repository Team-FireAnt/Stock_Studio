"""서버 두 대에 번갈아 물을 때 본 것보다 옛 답이 나오는지 센다 (검증 10).

몇 번 나왔는지까지 보려면 이렇게 돌린다.
`.venv/bin/python -m pytest tests/test_two_servers.py -n 0 -s`
"""

import os
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass

import httpx
import pytest
from kit import COMPANIES, CONTRACT_TITLE, BuildKit, create_contract_fields
from late_database import LateDatabase
from programs import (
    WAIT_SECONDS,
    fetch_json,
    find_free_port,
    run_program,
    wait_for,
)

from knowledge_graph.api.questions import GRAPH_NUMBER
from knowledge_graph.parameters import Parameters

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Lateness:
    """뒤처진 서버가 새 줄을 `seconds`초 늦게 받는다."""

    name: str
    seconds: float
    is_cut: bool = False


@dataclass(frozen=True)
class Refreshes:
    """새로 고친 것을 센 것. `slowest`는 가장 느린 답의 초다."""

    count: int
    old_count: int
    slowest: float


LATENESSES = (
    Lateness("늦추지 않음", 0),
    Lateness("0.3초 늦음", 0.3),
    Lateness("1초 늦음", 1),
    Lateness("1초 끊겼다 붙음", 1, is_cut=True),
)


@dataclass(frozen=True)
class TwoServers:
    """같은 DB를 보는 서버 두 대. `late`만 늦출 수 있다."""

    quick: httpx.Client
    late: httpx.Client
    database: LateDatabase


class Screen:
    """화면 하나. `sends_number`면 받은 번호를 다음 물음에 적는다."""

    def __init__(self, sends_number: bool) -> None:
        self._sends_number = sends_number
        self.headers: dict[str, str] = {}

    def ask(self, server: httpx.Client, code: str) -> httpx.Response:
        """화면에 그릴 공급 선을 묻는다."""
        # 적어 주지 않으면 회사마다 몇 개만 골라 줘서, 늦지 않아도 빠지는 것이
        # 있다
        question = {"id": f"company:{code}", "kind": "supply", "limit": 100}
        response = server.get("/graph", params=question, headers=self.headers)
        if self._sends_number and response.is_success:
            self.headers = {GRAPH_NUMBER: response.headers[GRAPH_NUMBER]}
        return response


@pytest.fixture
def servers(kit: BuildKit) -> Iterator[TwoServers]:
    database = LateDatabase(kit.url)
    with (
        _run_server(kit.url) as quick,
        _run_server(database.url) as late,
    ):
        yield TwoServers(quick, late, database)
        database.release()
        database.restore()
    database.close()


def test_v10_refreshing_without_number_shows_older_graph(
    kit: BuildKit, servers: TwoServers
) -> None:
    """번호를 보내지 않으면, 뒤처진 서버가 본 적 있는 관계를 빼고 답한다."""
    counted = count_all(kit, servers, Screen(sends_number=False))
    print_counts("번호를 보내지 않을 때", counted)
    assert all(
        counted[lateness].old_count
        for lateness in LATENESSES
        if lateness.seconds
    )


def test_v10_refreshing_with_number_never_shows_older_graph(
    kit: BuildKit, servers: TwoServers
) -> None:
    """받은 번호를 보내면, 뒤처진 서버는 따라온 뒤에 답한다."""
    counted = count_all(kit, servers, Screen(sends_number=True))
    print_counts("번호를 보낼 때", counted)
    assert [found.old_count for found in counted.values()] == [0, 0, 0, 0]


def test_v10_server_too_far_behind_answers_503(
    kit: BuildKit, servers: TwoServers
) -> None:
    """옛 답을 주지 않는다. 기다리는 동안 다른 물음은 막히지 않는다."""
    pair = COMPANIES[0].code, COMPANIES[1].code
    screen, other = Screen(sends_number=True), Screen(sends_number=False)
    servers.database.hold()
    _add_contract(kit, pair)
    _wait_contract(servers.quick, pair, screen)
    with ThreadPoolExecutor() as pool:
        started_at = time.monotonic()
        waiting = pool.submit(screen.ask, servers.late, pair[0])
        while not waiting.done():
            assert other.ask(servers.late, pair[0]).elapsed.seconds < 1
            time.sleep(_REFRESH_SECONDS)
        seconds = time.monotonic() - started_at
    limit = Parameters().catch_up_seconds
    assert limit <= seconds < limit + 1
    assert waiting.result().status_code == 503
    assert waiting.result().json()["error"]["code"] == "graph_behind"
    assert GRAPH_NUMBER not in waiting.result().headers
    servers.database.release()
    assert pair in _read_contracts(screen.ask(servers.late, pair[0]))


def count_all(
    kit: BuildKit, servers: TwoServers, screen: Screen
) -> dict[Lateness, Refreshes]:
    return {
        lateness: count_old_answers(
            kit, servers, company.code, lateness, screen
        )
        for lateness, company in zip(LATENESSES, COMPANIES, strict=False)
    }


def count_old_answers(
    kit: BuildKit,
    servers: TwoServers,
    code: str,
    lateness: Lateness,
    screen: Screen,
) -> Refreshes:
    """새 계약을 하나씩 더하며, 본 뒤에 새로 고칠 때마다 두 서버에 번갈아
    묻는다."""
    answers = []
    for buyer in COMPANIES:
        if buyer.code != code:
            answers += _refresh_after_contract(
                kit, servers, (code, buyer.code), lateness, screen
            )
    return Refreshes(
        count=len(answers),
        old_count=sum(is_old for is_old, _ in answers),
        slowest=max(seconds for _, seconds in answers),
    )


def print_counts(title: str, counted: dict[Lateness, Refreshes]) -> None:
    print(f"\n{title}")
    for lateness, found in counted.items():
        print(
            f"- {lateness.name}: 새로 고침 {found.count}번 가운데 옛 답 "
            f"{found.old_count}번, 가장 느린 답 {found.slowest:.2f}초"
        )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_REFRESH_COUNT = 10
_REFRESH_SECONDS = 0.05
# 시험의 시계는 넣을 때마다 1초씩 앞서간다. 서버의 시계가 뒤에 있으면 새로 넣은
# 것이 아직 오지 않은 때의 것이 된다
_AHEAD_SECONDS = 3_600
_NAMES = {company.code: company.name for company in COMPANIES}


@contextmanager
def _run_server(url: str) -> Iterator[httpx.Client]:
    http = find_free_port()
    offset = float(os.environ["CLOCK_OFFSET_SECONDS"]) + _AHEAD_SECONDS
    changes = {
        "CLOCK_OFFSET_SECONDS": str(offset),
        "GRAPH_SERVER_URL": f"http://127.0.0.1:{http}",
        "GRAPH_VM_ADDRESS": f"127.0.0.1:{find_free_port()}",
    }
    with run_program("graph_server", url, changes) as program:
        wait_for(lambda: fetch_json(f"{http}/health"), program)
        with httpx.Client(
            base_url=f"http://127.0.0.1:{http}", timeout=30, trust_env=False
        ) as client:
            yield client


def _refresh_after_contract(
    kit: BuildKit,
    servers: TwoServers,
    pair: tuple[str, str],
    lateness: Lateness,
    screen: Screen,
) -> list[tuple[bool, float]]:
    """새로 고칠 때마다, 본 것이 빠진 옛 답인지와 걸린 초."""
    seller = pair[0]
    with _make_late(servers.database, lateness):
        _add_contract(kit, pair)
        seen = _wait_contract(servers.quick, pair, screen)
        answers = []
        for i in range(_REFRESH_COUNT):
            server = servers.quick if i % 2 else servers.late
            started_at = time.monotonic()
            found = _read_contracts(screen.ask(server, seller))
            answers.append((not seen <= found, time.monotonic() - started_at))
            seen |= found
            time.sleep(_REFRESH_SECONDS)
    _wait_contract(servers.late, pair, Screen(sends_number=False))
    return answers


def _add_contract(kit: BuildKit, pair: tuple[str, str]) -> None:
    fields = create_contract_fields(buyer=_NAMES[pair[1]])
    kit.receive_disclosure(CONTRACT_TITLE, fields, code=pair[0])
    kit.run()


@contextmanager
def _make_late(database: LateDatabase, lateness: Lateness) -> Iterator[None]:
    """정한 초가 지나면 저절로 따라오게 한다."""
    start, end = database.hold, database.release
    if lateness.is_cut:
        start, end = database.cut, database.restore
    if lateness.seconds:
        start()
    timer = threading.Timer(lateness.seconds, end)
    timer.start()
    try:
        yield
    finally:
        timer.join()


def _wait_contract(
    server: httpx.Client, pair: tuple[str, str], screen: Screen
) -> set[tuple[str, str]]:
    """새 계약이 보일 때까지 묻고, 그때 본 계약을 모두 준다."""
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        found = _read_contracts(screen.ask(server, pair[0]))
        if pair in found:
            return found
        time.sleep(0.002)
    raise AssertionError(f"graph server: expected a contract {pair}")


def _read_contracts(response: httpx.Response) -> set[tuple[str, str]]:
    """파는 회사와 사는 회사의 코드."""
    response.raise_for_status()
    return {
        (edge["from"].split(":")[1], edge["to"].split(":")[1])
        for edge in response.json()["edges"]
        if edge["kind"] == "supply"
    }
