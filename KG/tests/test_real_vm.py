"""진짜 Alchemy VM이 우리 TCP에 물어 전략을 돌린다 (검증 1, 4)."""

import asyncio
import subprocess
from collections.abc import Iterator
from functools import partial
from pathlib import Path

import pytest
from conftest import create_sample_prices

from knowledge_graph.api.line_protocol import answer_lines
from knowledge_graph.api.service import GraphService
from knowledge_graph.moments import count_seconds, parse_moment

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

VM = Path(__file__).parents[2] / "Alchemy/target/release/alchemy-vm"
STRATEGY = """leader = "990170"
guard { stop_loss = 3% }
on candle(1m) {
    signal customer = contains_stock(leader.customers, stock)
    signal stranger = not contains_stock(leader.customers, stock)
}
"""
UNKNOWN = count_seconds(parse_moment("2025-06-02T09:00:00+09:00"))
BEFORE_END = count_seconds(parse_moment("2026-10-15T16:08:00+09:00"))
PRESENT = count_seconds(parse_moment("2026-12-30T09:30:00+09:00"))


@pytest.fixture
def service(sample_url: str) -> Iterator[GraphService]:
    made = GraphService(sample_url, create_sample_prices())
    yield made
    asyncio.run(made.close())


@pytest.mark.skipif(not VM.exists(), reason="Alchemy를 만들지 않았다")
def test_strategy_asks_for_the_moment_of_each_bar(
    service: GraphService, tmp_path: Path
) -> None:
    """모르는 때에는 참도 거짓도 아니고, 해지를 안 뒤에는 고객사가 아니다."""
    found = asyncio.run(_run_strategy(service, tmp_path, "990130"))
    assert found == [(BEFORE_END, "customer"), (PRESENT, "stranger")]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


async def _run_strategy(
    service: GraphService, folder: Path, code: str
) -> list[tuple[int, str]]:
    """조건이 맞은 (봉이 끝난 때, 이름). 봉은 셋뿐이다."""
    strategy, bars = folder / "strategy.alc", folder / "bars.tsv"
    strategy.write_text(STRATEGY, encoding="utf-8")
    moments = (UNKNOWN, BEFORE_END, PRESENT)
    lines = [f"{at}\t{code}\t100\t100" for at in moments]
    header = "bar_close_time\tstock.ticker\topen\tclose"
    bars.write_text("\n".join([header, *lines, ""]), encoding="utf-8")
    server = await asyncio.start_server(
        partial(answer_lines, service), "127.0.0.1", 0
    )
    async with server:
        port = server.sockets[0].getsockname()[1]
        command = [VM, strategy, bars, "--graph", f"127.0.0.1:{port}"]
        done = await asyncio.to_thread(
            subprocess.run, command, capture_output=True, text=True, timeout=20
        )
    assert done.returncode == 0, done.stderr
    rows = [line.split("\t") for line in done.stdout.splitlines()]
    return [(int(row[1]), row[3]) for row in rows if row[2] == "signal"]
