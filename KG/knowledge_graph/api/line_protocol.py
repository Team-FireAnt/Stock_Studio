"""Alchemy VM이 한 줄씩 묻는 TCP(Alchemy 명세 9.1) (검증 1, 4).

`SUPPLIERS 종목코드 Unix초`, `CUSTOMERS 종목코드 Unix초`를 받아 한 줄로
답한다. `["990010"]`은 있음, `[]`은 없음, `null`은 모름이다. 잘못 물으면
모름과 섞이지 않게 `ERROR`로 시작하는 줄을 준다.
"""

import asyncio
import json
from collections.abc import Callable

from knowledge_graph.api.service import GraphService
from knowledge_graph.api.shapes import create_codes
from knowledge_graph.errors import GraphError
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.relation_lookup import (
    find_customers,
    find_suppliers,
)
from knowledge_graph.moments import parse_moment

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


async def answer_lines(
    service: GraphService,
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    """연결 하나로 여러 번 물을 수 있다. 끊을 때까지 답한다."""
    try:
        while line := await reader.readline():
            answer = answer_line(service.graph, line.decode(errors="replace"))
            writer.write(f"{answer}\n".encode())
            await writer.drain()
    except (ConnectionError, ValueError):
        # 물어보던 쪽이 끊었거나 한 줄이 지나치게 길다
        return
    finally:
        writer.close()


def answer_line(graph: Graph, line: str) -> str:
    try:
        find_companies, code, at = _parse_line(line)
    except GraphError as error:
        return f"ERROR {error}"
    places = find_companies(graph, graph.companies.find_by_code(code), at)
    return json.dumps(create_codes(graph, places))


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_Finder = Callable[[Graph, int | None, int], list[int] | None]
_COMMANDS: dict[str, _Finder] = {
    "SUPPLIERS": find_suppliers,
    "CUSTOMERS": find_customers,
}


def _parse_line(line: str) -> tuple[_Finder, str, int]:
    words = line.split()
    has_command = len(words) == 3 and words[0] in _COMMANDS
    if not has_command or not words[2].lstrip("-").isdigit():
        raise GraphError(
            "expected 'SUPPLIERS code seconds' or 'CUSTOMERS code seconds' "
            f"but got {line.strip()!r}"
        )
    return _COMMANDS[words[0]], words[1], parse_moment(words[2])
