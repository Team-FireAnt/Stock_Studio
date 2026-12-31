"""메모리에 두지 않는 글자를 물을 때 DB에서 가져온다.

DB와 끊겼으면 빈 답을 준다. 그래프는 계속 답하고 글자 칸만 비운다.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool, PoolTimeout

from knowledge_graph.disclosures.supply_contract import find_contract_words
from knowledge_graph.moments import convert_datetime, find_day
from knowledge_graph.storage.source_reader import create_disclosure

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RelationText:
    """관계 한 줄의 글자. `words`는 공시의 말이다."""

    label: str | None
    link: str | None
    since: date
    words: tuple[str, ...]


@dataclass(frozen=True)
class LinkText:
    """기사나 공시 하나. 공시면 `press`가 None이다."""

    is_article: bool
    title: str
    press: str | None
    link: str | None
    published_at: int


class TextReader:
    def __init__(self, url: str) -> None:
        self._pool = AsyncConnectionPool(
            url,
            min_size=1,
            max_size=4,
            timeout=_WAIT_SECONDS,
            open=False,
            kwargs={"autocommit": True, "connect_timeout": 2},
        )

    async def open(self) -> None:
        await self._pool.open()

    async def close(self) -> None:
        await self._pool.close()

    async def read_relations(
        self, numbers: Sequence[int]
    ) -> dict[int, RelationText]:
        """줄의 번호(seq)마다. 줄은 바뀌지 않아서 늘 같은 답이다."""
        rows = await self._read(
            "SELECT r.seq, r.label, r.link AS relation_link, r.starts_at, d.* "
            "FROM 지식.relations r "
            "LEFT JOIN 원본.disclosures d ON d.id = r.disclosure_id "
            "WHERE r.seq = ANY(%(numbers)s)",
            numbers,
        )
        return {row["seq"]: _create_relation_text(row) for row in rows}

    async def read_names(self, numbers: Sequence[int]) -> dict[int, str]:
        """사건과 이슈의 줄(seq)마다 그때의 이름."""
        rows = await self._read(
            "SELECT seq, summary AS name FROM 지식.events "
            "WHERE seq = ANY(%(numbers)s) UNION ALL "
            "SELECT seq, name FROM 지식.issues WHERE seq = ANY(%(numbers)s)",
            numbers,
        )
        return {row["seq"]: row["name"] for row in rows}

    async def read_links(self, numbers: Sequence[int]) -> dict[int, LinkText]:
        """사건과 회사를 이은 줄(seq)마다 근거가 된 기사나 공시."""
        return await self._read_link_texts("event_links", numbers)

    async def read_sources(
        self, numbers: Sequence[int]
    ) -> dict[int, LinkText]:
        """사건에 붙은 줄(seq)마다의 기사나 공시."""
        return await self._read_link_texts("event_sources", numbers)

    async def _read_link_texts(
        self, table: str, numbers: Sequence[int]
    ) -> dict[int, LinkText]:
        rows = await self._read(
            "SELECT t.seq, t.article_id IS NOT NULL AS is_article, a.press,"
            " coalesce(a.title, d.title) AS title,"
            " coalesce(a.link, d.link) AS link,"
            " coalesce(a.published_at, d.published_at) AS published_at "
            f"FROM 지식.{table} t "
            "LEFT JOIN 원본.articles a ON a.id = t.article_id "
            "LEFT JOIN 원본.disclosures d ON d.id = t.disclosure_id "
            "WHERE t.seq = ANY(%(numbers)s)",
            numbers,
        )
        return {row["seq"]: _create_link_text(row) for row in rows}

    async def _read(
        self, query: str, numbers: Sequence[int]
    ) -> list[dict[str, Any]]:
        if not numbers:
            return []
        try:
            async with self._pool.connection() as connection:
                cursor = connection.cursor(row_factory=dict_row)
                await cursor.execute(query, {"numbers": list(numbers)})
                return await cursor.fetchall()
        except (psycopg.OperationalError, PoolTimeout) as error:
            _LOGGER.warning("texts: PostgreSQL did not answer: %s", error)
            return []


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_LOGGER = logging.getLogger(__name__)
_WAIT_SECONDS = 1.0


def _create_relation_text(row: dict[str, Any]) -> RelationText:
    """공시가 아니라 계산한 관계면 공시의 말이 없다."""
    since = find_day(convert_datetime(row["starts_at"]))
    words = (
        ()
        if row["id"] is None
        else find_contract_words(create_disclosure(row))
    )
    return RelationText(row["label"], row["relation_link"], since, words)


def _create_link_text(row: dict[str, Any]) -> LinkText:
    return LinkText(
        is_article=row["is_article"],
        title=row["title"],
        press=row["press"],
        link=row["link"],
        published_at=convert_datetime(row["published_at"]),
    )
