"""저장한 전략. 코드는 쓰는 중에도 저장되므로 틀린 코드도 그대로 받는다(FE-STRAT-04)."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

from app import config, db
from app.clients.alchemy import AlchemyClient
from app.errors import Refused, bad_input, not_found
from shared import clock, settings

log = logging.getLogger(__name__)

_COPY_SUFFIX = " 사본"


async def list_all(conn: db.Connection, user_id: int) -> list[db.Row]:
    return await db.many(conn, "SELECT * FROM strategies WHERE user_id = %s ORDER BY place, id", (user_id,))


async def get(conn: db.Connection, user_id: int, strategy_id: int) -> db.Row:
    row = await db.one(conn, "SELECT * FROM strategies WHERE id = %s AND user_id = %s", (strategy_id, user_id))
    if row is None:
        raise not_found("전략을 찾지 못했어요. 다른 곳에서 지웠을 수 있어요.")
    return row


async def create(conn: db.Connection, user_id: int, name: str, source: str) -> db.Row:
    """새 전략은 목록의 맨 앞에 놓는다."""
    name, source = _clean_name(name), check_source(source)
    await _check_room(conn, user_id)
    now = int(clock.now())
    row = await db.one(
        conn,
        "INSERT INTO strategies (user_id, name, source, place, created, updated)"
        " SELECT %s, %s, %s, COALESCE(min(place), 0) - 1, %s, %s FROM strategies WHERE user_id = %s RETURNING *",
        (user_id, name, source, now, now, user_id),
    )
    assert row is not None
    return row


async def update(conn: db.Connection, user_id: int, strategy_id: int, name: str | None, source: str | None, base_updated: int) -> db.Row:
    """`base_updated`는 고치기 시작할 때 본 `updated`다. 그사이 바뀌었으면 덮어쓰지 않는다."""
    row = await db.one(
        conn,
        # updated를 반드시 키워야, 같은 1초 안에 두 곳에서 저장해도 다른 것으로 가린다.
        "UPDATE strategies SET name = COALESCE(%s, name), source = COALESCE(%s, source), updated = GREATEST(%s, updated + 1)"
        " WHERE id = %s AND user_id = %s AND updated = %s RETURNING *",
        (
            None if name is None else _clean_name(name),
            None if source is None else check_source(source),
            int(clock.now()), strategy_id, user_id, base_updated,
        ),
    )
    if row is None:
        current = await get(conn, user_id, strategy_id)
        raise Conflict(current)
    return row


class Conflict(Refused):
    """다른 곳에서 먼저 고쳤다. `row`가 지금 저장된 것이다."""

    def __init__(self, row: db.Row) -> None:
        super().__init__(409, "conflict", "다른 곳에서 이 전략을 먼저 고쳤으니 어느 것을 남길지 골라 주세요.")
        self.row = row


async def delete(conn: db.Connection, user_id: int, strategy_id: int) -> None:
    await get(conn, user_id, strategy_id)
    # 켜는 쪽도 이 줄을 먼저 잠근다. 지우는 사이에 켜지지 않는다.
    await conn.execute("SELECT 1 FROM strategies WHERE id = %s FOR UPDATE", (strategy_id,))
    if await db.one(conn, "SELECT 1 FROM live_runs WHERE user_id = %s AND strategy_id = %s AND state = 'on'", (user_id, strategy_id)):
        raise Refused(409, "in_use", "켜 둔 전략은 지울 수 없으니 먼저 꺼 주세요.")
    await conn.execute("DELETE FROM strategies WHERE id = %s", (strategy_id,))


async def copy(conn: db.Connection, user_id: int, strategy_id: int) -> db.Row:
    row = await get(conn, user_id, strategy_id)
    name = row["name"][: config.STRATEGY_NAME_MAX - len(_COPY_SUFFIX)] + _COPY_SUFFIX
    return await create(conn, user_id, name, row["source"])


async def reorder(conn: db.Connection, user_id: int, ids: list[int]) -> None:
    """빠진 전략이 있으면 그 뒤에 원래 순서대로 둔다. 다른 탭에서 막 만든 것일 수 있다."""
    known = [row["id"] for row in await list_all(conn, user_id)]
    asked = list(dict.fromkeys(number for number in ids if number in set(known)))
    order = asked + [number for number in known if number not in set(asked)]
    await conn.execute(
        "UPDATE strategies SET place = given.place FROM unnest(%s::bigint[]) WITH ORDINALITY AS given (id, place)"
        " WHERE strategies.id = given.id AND user_id = %s",
        (order, user_id),
    )


async def _check_room(conn: db.Connection, user_id: int) -> None:
    count = await db.value(conn, "SELECT count(*) FROM strategies WHERE user_id = %s", (user_id,))
    if count >= config.STRATEGY_LIMIT:
        raise Refused(409, "full", f"전략은 {config.STRATEGY_LIMIT}개까지 둘 수 있으니 쓰지 않는 것을 지운 뒤 다시 해 주세요.")


def _clean_name(name: str) -> str:
    name = " ".join(name.split())
    if not 1 <= len(name) <= config.STRATEGY_NAME_MAX:
        raise bad_input(f"전략의 이름은 1자부터 {config.STRATEGY_NAME_MAX}자까지 적어 주세요.")
    return name


def check_source(source: str) -> str:
    if len(source) > config.SOURCE_MAX:
        raise bad_input(f"전략의 코드는 {config.SOURCE_MAX:,}자까지 저장할 수 있어요.")
    if "\0" in source:
        raise bad_input("코드에 넣을 수 없는 글자가 들어 있어요.")
    return source


# --- 예제 ---


@dataclass(frozen=True)
class Example:
    id: str
    name: str
    description: str
    kind: str
    source: str


async def examples(alchemy: AlchemyClient, folder: Path = settings.ROOT / "Alchemy" / "examples") -> list[Example]:
    """언어 팀이 써 둔 전략(FE-STRAT-02). 검사를 통과하지 못하는 것은 보여 주지 않는다."""
    found = []
    for file in sorted(folder.glob("*.alc*")):
        source = file.read_text(encoding="utf-8")
        checked = await alchemy.check(source)
        if not checked["ok"]:
            log.warning("example %s does not pass the check", file.name)
            continue
        name, description = _describe(file.stem, source)
        found.append(Example(file.stem, name, description, checked["kind"], source))
    return found


def _describe(stem: str, source: str) -> tuple[str, str]:
    """맨 앞의 주석에서 이름(첫 줄)과 설명(나머지 줄)을 읽는다."""
    lines = []
    for line in source.splitlines():
        match = re.match(r"\s*(//|#)\s?(.*)", line)
        if match is None:
            break
        lines.append(match[2].strip())
    text = [line for line in lines if line]
    return (text[0], " ".join(text[1:])) if text else (stem, "")
