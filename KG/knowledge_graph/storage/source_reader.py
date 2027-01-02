"""`원본`을 읽는다. 쓰지 않는다."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from knowledge_graph.disclosures.titles import DisclosureTitle, parse_title
from knowledge_graph.moments import convert_datetime, convert_moment
from knowledge_graph.source_rows import (
    Article,
    Disclosure,
    FiledDisclosure,
    Holder,
    ThemeMember,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Filing:
    """공시 하나를 낸 회사와 시각. 몇 시인지 모르면 그날 0시다."""

    id: str
    company_code: str
    published_at: int
    is_time_known: bool
    is_contract: bool
    is_correction: bool


def read_filings(connection: Connection, first: int) -> list[Filing]:
    """`first`부터 나온, 사건으로 만드는 종류의 공시만.

    임원 지분 보고처럼 늘 나오는 것까지 세면 거의 모든 회사에 소식이 있는
    것이 된다.
    """
    titles = _find_used_titles(connection)
    rows = connection.execute(
        "SELECT id, company_code, "
        "(extract(epoch FROM published_at) * 1000000)::bigint, "
        "time_known, title "
        "FROM 원본.disclosures WHERE published_at >= %s AND title = ANY(%s) "
        "ORDER BY published_at, id",
        [convert_moment(first), list(titles)],
    ).fetchall()
    return [
        Filing(
            id=number,
            company_code=code,
            published_at=moment,
            is_time_known=is_time_known,
            is_contract=titles[title].is_supply_contract,
            is_correction=titles[title].is_correction,
        )
        for number, code, moment, is_time_known, title in rows
    ]


def read_used_times(connection: Connection) -> list[FiledDisclosure]:
    """사건으로 만드는 종류의 공시만. 접수번호의 차례다."""
    rows = connection.execute(
        "SELECT id, (extract(epoch FROM published_at) * 1000000)::bigint, "
        "time_known, live FROM 원본.disclosures "
        "WHERE title = ANY(%s) ORDER BY id",
        [list(_find_used_titles(connection))],
    ).fetchall()
    return [FiledDisclosure(*row) for row in rows]


def read_disclosures(
    connection: Connection, ids: Sequence[str] | None = None
) -> list[Disclosure]:
    """나온 순서대로. `ids`를 빼면 전부다.

    날짜만 아는 공시는 그날의 순서를 모른다. 새 것, 정정, 해지의 차례로
    두어야 정정과 해지가 앞의 공시를 찾는다.
    """
    rows = _read_rows(
        connection,
        "SELECT * FROM 원본.disclosures "
        "WHERE %(ids)s::text[] IS NULL OR id = ANY(%(ids)s) "
        "ORDER BY published_at, strpos(title, '해지') > 0, "
        "starts_with(title, '['), received_at, id",
        ids,
    )
    return [create_disclosure(row) for row in rows]


def read_used_disclosures(connection: Connection) -> list[Disclosure]:
    """그래프를 짓는 데 쓰는 것만. 사건으로 만드는 종류와 지분 보고서다.

    `원본`에는 쓰지 않는 종류가 훨씬 많아서 모두 읽으면 오래 걸린다.
    """
    rows = connection.execute(
        "SELECT d.id FROM 원본.disclosures d WHERE d.title = ANY(%s) "
        "OR EXISTS ("
        "  SELECT FROM 원본.holders h WHERE h.disclosure_id = d.id"
        ")",
        [list(_find_used_titles(connection))],
    ).fetchall()
    return read_disclosures(connection, [row[0] for row in rows])


def read_articles(
    connection: Connection, ids: Sequence[int] | None = None
) -> list[Article]:
    """나온 순서대로. 본문이 없으면 `body`가 None이다."""
    rows = _read_rows(
        connection,
        "SELECT a.*, b.body FROM 원본.articles a "
        "LEFT JOIN 원본.article_bodies b ON b.article_id = a.id "
        "WHERE %(ids)s::bigint[] IS NULL OR a.id = ANY(%(ids)s) "
        "ORDER BY a.published_at, a.received_at, a.id",
        ids,
    )
    return [_create_article(row) for row in rows]


def read_holders(
    connection: Connection, ids: Sequence[str] | None = None
) -> list[Holder]:
    rows = _read_rows(
        connection,
        "SELECT * FROM 원본.holders "
        "WHERE %(ids)s::text[] IS NULL OR disclosure_id = ANY(%(ids)s) "
        "ORDER BY disclosure_id, line_no",
        ids,
    )
    return [_create_holder(row) for row in rows]


def read_owner_names(
    connection: Connection, codes: Sequence[str]
) -> set[str]:
    """최대주주 현황에 적힌 이름. 오너 일가인지 확인할 때 쓴다."""
    rows = connection.execute(
        "SELECT DISTINCT holder_name FROM 원본.holders "
        "WHERE report = '최대주주' AND reporter_code = ANY(%s)",
        [list(codes)],
    ).fetchall()
    return {row[0] for row in rows}


def read_theme_members(
    connection: Connection, source: str | None = None, day: date | None = None
) -> list[ThemeMember]:
    """받은 날 순서대로. 받은 곳과 날을 빼면 전부다."""
    cursor = connection.cursor(row_factory=dict_row)
    rows = cursor.execute(
        "SELECT * FROM 원본.theme_members "
        "WHERE (%(source)s::text IS NULL OR source = %(source)s) "
        "AND (%(day)s::date IS NULL OR day = %(day)s) "
        "ORDER BY day, source, theme_code, stock",
        {"source": source, "day": day},
    ).fetchall()
    return [_create_theme_member(row) for row in rows]


def find_other_source(connection: Connection, source: str) -> str | None:
    """`원본`에 다른 곳에서 받은 것이 섞여 있으면 그 이름."""
    row = connection.execute(
        "SELECT source FROM 원본.disclosures WHERE source <> %(source)s "
        "UNION ALL "
        "SELECT source FROM 원본.articles WHERE source <> %(source)s "
        "UNION ALL "
        "SELECT source FROM 원본.theme_members WHERE source <> %(source)s "
        "LIMIT 1",
        {"source": source},
    ).fetchone()
    return None if row is None else row[0]


def has_sample(connection: Connection) -> bool:
    """지어낸 시험 자료가 하나라도 들어 있는가."""
    row = connection.execute(
        "SELECT EXISTS (SELECT FROM 원본.disclosures WHERE source = 'sample') "
        "OR EXISTS (SELECT FROM 원본.articles WHERE source = 'sample') "
        "OR EXISTS (SELECT FROM 원본.theme_members WHERE source = 'sample')"
    ).fetchone()
    return row is not None and row[0]


def has_only_sample(connection: Connection) -> bool:
    """지어낸 시험 자료만 들어 있는가. 비어 있으면 거짓이다."""
    return (
        has_sample(connection)
        and find_other_source(connection, "sample") is None
    )


def create_disclosure(row: Mapping[str, Any]) -> Disclosure:
    """`원본.disclosures`의 칸이 모두 있는 줄이어야 한다."""
    fields = row["fields"]
    pairs = None if fields is None else tuple(map(tuple, fields))
    return Disclosure(
        id=row["id"],
        source=row["source"],
        company_code=row["company_code"],
        title=row["title"],
        published_at=convert_datetime(row["published_at"]),
        received_at=convert_datetime(row["received_at"]),
        fields=pairs,
        link=row["link"],
        is_live=row["live"],
        is_time_known=row["time_known"],
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_used_titles(connection: Connection) -> dict[str, DisclosureTitle]:
    """종류를 정하는 규칙은 제목을 읽는 코드에만 둔다."""
    rows = connection.execute(
        "SELECT DISTINCT title FROM 원본.disclosures"
    ).fetchall()
    parsed = {title: parse_title(title) for (title,) in rows}
    return {title: read for title, read in parsed.items() if read is not None}


def _read_rows(
    connection: Connection, query: str, ids: Sequence[Any] | None
) -> list[dict[str, Any]]:
    cursor = connection.cursor(row_factory=dict_row)
    wanted = None if ids is None else list(ids)
    return cursor.execute(query, {"ids": wanted}).fetchall()


def _create_article(row: Mapping[str, Any]) -> Article:
    return Article(
        source=row["source"],
        source_id=row["source_id"],
        published_at=convert_datetime(row["published_at"]),
        received_at=convert_datetime(row["received_at"]),
        title=row["title"],
        summary=row["summary"],
        press=row["press"],
        link=row["link"],
        codes=tuple(row["codes"]),
        is_live=row["live"],
        language=row["language"],
        country=row["country"],
        body=row["body"],
        id=row["id"],
    )


def _create_holder(row: Mapping[str, Any]) -> Holder:
    percent = row["percent"]
    return Holder(
        disclosure_id=row["disclosure_id"],
        line_no=row["line_no"],
        report=row["report"],
        reporter_code=row["reporter_code"],
        holder_name=row["holder_name"],
        target_name=row["target_name"],
        relation=row["relation"],
        percent=None if percent is None else float(percent),
        as_of=row["as_of"],
    )


def _create_theme_member(row: Mapping[str, Any]) -> ThemeMember:
    return ThemeMember(
        day=row["day"],
        theme_code=row["theme_code"],
        theme_name=row["theme_name"],
        stock=row["stock"],
        source=row["source"],
        received_at=convert_datetime(row["received_at"]),
    )
