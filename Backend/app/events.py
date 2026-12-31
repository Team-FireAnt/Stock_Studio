"""프로그램끼리 "무엇이 바뀌었다"를 알리는 길. PostgreSQL의 NOTIFY를 쓴다.

바뀐 내용이 아니라 번호만 보낸다. 트랜잭션이 끝난 뒤에만 나가므로, 받은 쪽이 다시 읽으면 늘 저장된 값이다.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import psycopg

from app.db import Connection, Database

log = logging.getLogger(__name__)

READY = {"type": "ready"}  # 처음 붙었다. 이 뒤의 소식은 놓치지 않으니 지금 상태를 읽으면 된다
RESYNC = {"type": "resync"}  # 연결이 끊겼다 이어졌다. 그사이의 소식을 잃었을 수 있다


async def publish(conn: Connection, kind: str, **payload: Any) -> None:
    await conn.execute(
        "SELECT pg_notify('app_events_' || current_schema(), %s)",
        (json.dumps({"type": kind, **payload}, ensure_ascii=False),),
    )


async def listen(db: Database) -> AsyncIterator[dict[str, Any]]:
    """소식을 하나씩 준다. 붙으면 READY를, 끊겼다 다시 이으면 RESYNC를 먼저 준다."""
    wait = 0.5
    first = True
    while True:
        try:
            async with await db.listen_connection() as conn:
                await conn.execute(f'LISTEN "app_events_{db.schema}"')
                yield READY if first else RESYNC
                first = False
                wait = 0.5
                async for notice in conn.notifies():
                    yield json.loads(notice.payload)
        except psycopg.OperationalError as error:
            log.warning("event connection lost: %s", type(error).__name__)
        first = False
        await asyncio.sleep(wait)
        wait = min(wait * 2, 10)
