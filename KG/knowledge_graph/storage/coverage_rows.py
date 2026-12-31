"""자료가 있던 기간을 다시 지을 때 옮겨 둔다.

뉴스가 끊겼던 때는 `원본`에 남지 않는다. 비우기 전에 읽어 두지 않으면
"모름"이었던 때가 "소식 없음"이 되어 버린다 (검증 9, 25).
"""

from dataclasses import dataclass

from psycopg import Connection

from knowledge_graph.moments import convert_datetime


@dataclass(frozen=True)
class CoverageVersion:
    """기간의 줄 하나. 연 줄과 닫은 줄이 따로 있다.

    `code`는 종목코드다. 자료 전체의 기간이면 None이다.
    """

    data: str
    source: str
    code: str | None
    starts_at: int
    ends_at: int | None
    known_at: int
    is_complete: bool


def read_coverage_versions(connection: Connection) -> list[CoverageVersion]:
    """적은 순서 그대로. 테마 하나의 기간은 쓰지 않는다."""
    rows = connection.execute(
        "SELECT v.data, v.source, c.code, v.starts_at, v.ends_at,"
        " v.known_at, v.complete "
        "FROM 지식.coverage v LEFT JOIN 지식.companies c "
        "ON c.id = v.company_id WHERE v.theme_id IS NULL ORDER BY v.seq"
    ).fetchall()
    return [
        CoverageVersion(
            data=data,
            source=source,
            code=code,
            starts_at=convert_datetime(starts_at),
            ends_at=None if ends_at is None else convert_datetime(ends_at),
            known_at=convert_datetime(known_at),
            is_complete=is_complete,
        )
        for data, source, code, starts_at, ends_at, known_at, is_complete
        in rows
    ]
