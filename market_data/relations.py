"""한 회사와 공급 관계로 이어진 회사들을 HTTP로 준다.

관계를 찾고 JSON을 만드는 일은 그래프 서버(knowledge_graph)가 한다. 여기서는 물어보고 받은 글자를 그대로 전한다.
주고받는 말의 모양은 market-data.md의 "공급 관계"에 있다.
"""

import asyncio
import logging
import os
from datetime import datetime

from fastapi import APIRouter, HTTPException, Response

from history import SEOUL, Moment
from messages import Code

logger = logging.getLogger("uvicorn.error")

TIMEOUT_SECONDS = 2
router = APIRouter()


def _create_question(*words: str) -> bytes:
    """그래프 서버는 Redis와 같은 모양으로 말한다. 길이는 바이트 수다."""
    items = [f"${len(word.encode())}\r\n{word}\r\n" for word in words]
    return f"*{len(words)}\r\n{''.join(items)}".encode()


async def ask_graph_server(*words: str) -> bytes:
    """답을 못 받으면 OSError, EOFError, ValueError 가운데 하나를 낸다."""
    host, _, port = os.environ.get("GRAPH_SERVER", "").rpartition(":")
    if not host:
        raise ValueError("환경 변수 GRAPH_SERVER에 그래프 서버의 이름:포트를 넣으세요")
    async with asyncio.timeout(TIMEOUT_SECONDS):
        reader, writer = await asyncio.open_connection(host, int(port))
        try:
            writer.write(_create_question(*words))
            await writer.drain()
            head = (await reader.readline()).decode().strip()
            if not head.startswith("$"):
                raise ValueError(f"그래프 서버의 답이 이상합니다: {head!r}")
            return await reader.readexactly(int(head[1:]))
        finally:
            writer.close()


@router.get("/relations")
async def get_relations(code: Code, at: Moment | None = None) -> Response:
    """at에 이미 알려져 있고 계약이 끝나지 않은 관계. at을 빼면 지금이다."""
    seconds = int((at or datetime.now(SEOUL)).timestamp())
    try:
        answer = await ask_graph_server("RELATIONS", code, str(seconds))
    except (OSError, EOFError, ValueError) as error:
        logger.warning("관계를 읽지 못했습니다: %s %s %r", code, seconds, error)
        raise HTTPException(502, "관계를 읽지 못했습니다. 그래프 서버가 켜져 있는지 보세요.") from error
    return Response(answer, media_type="application/json")
