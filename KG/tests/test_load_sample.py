"""시험 자료를 넣고 다시 짓는 것 (검증 4, 6, 19)."""

from collections.abc import Sequence
from dataclasses import replace

import pytest
from conftest import SAMPLE_NOW, create_sample_prices
from kit import MovableClock
from psycopg import Connection

from knowledge_graph.errors import GraphError
from knowledge_graph.load_sample import load_sample
from knowledge_graph.prices.daily_prices import FixedPrices
from knowledge_graph.rebuild import rebuild
from knowledge_graph.sources.sample_source import read_sample
from knowledge_graph.sources.source_store import save_disclosures
from knowledge_graph.storage.change_writer import read_last_change
from knowledge_graph.storage.database import connect_database

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def test_v6_loading_again_changes_nothing(sample_url: str) -> None:
    with connect_database(sample_url) as connection:
        before = read_last_change(connection)
        prices = create_sample_prices()
        assert not load_sample(connection, read_sample(), prices)
        assert read_last_change(connection) == before


def test_v19_sample_becomes_every_kind_of_row(sample_url: str) -> None:
    """정정, 해지, 모르는 상대, 밝히지 않은 상대까지 빠짐없이 들어간다."""
    sample = read_sample()
    with connect_database(sample_url) as connection:
        saved = _fetch(connection, "SELECT count(*) FROM 원본.disclosures")
        articles = _fetch(connection, "SELECT count(*) FROM 원본.articles")
        buyers = _fetch(
            connection,
            "SELECT text FROM 지식.unresolved WHERE what = '이름' ORDER BY 1",
        )
    assert saved == [(len(sample.disclosures),)]
    assert articles == [(len(sample.articles),)]
    assert buyers == [("노스필드 에어로",), ("비밀 유지로 밝히지 않음",)]


def test_rebuilding_gives_same_graph(sample_url: str) -> None:
    with connect_database(sample_url) as connection:
        before = _read_graph(connection)
        rebuild(connection, create_sample_prices())
        assert _read_graph(connection) == before


def test_v4_prices_filled_later_are_added(
    empty_url: str, clock: MovableClock
) -> None:
    """주가가 없을 때는 "모름"으로 두고, 채워지면 다시 짓는다."""
    clock.set(SAMPLE_NOW)
    sample = read_sample()
    with connect_database(empty_url) as connection:
        assert load_sample(connection, sample, FixedPrices(()))
        assert _count_price_rows(connection) == (0, 0)
        assert load_sample(connection, sample, create_sample_prices())
        months, lines = _count_price_rows(connection)
    assert months > 0 and lines > 0


def test_sample_is_never_mixed_with_real_data(empty_url: str) -> None:
    [disclosure, *_] = read_sample().disclosures
    real = replace(disclosure, id="made-up", source="dart")
    with connect_database(empty_url) as connection:
        save_disclosures(connection, [real])
        with pytest.raises(GraphError, match="must not be mixed"):
            load_sample(connection, read_sample(), FixedPrices(()))
        query = "SELECT count(*) FROM 원본.disclosures"
        assert _fetch(connection, query) == [(1,)]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _fetch(connection: Connection, query: str) -> list[tuple]:
    return connection.execute(query).fetchall()


def _count_price_rows(connection: Connection) -> tuple[int, int]:
    """주가로 계산한 달의 수와 같이 움직임의 수."""
    [(months,)] = _fetch(
        connection, "SELECT count(*) FROM 지식.coverage WHERE data = '주가'"
    )
    [(lines,)] = _fetch(
        connection,
        "SELECT count(*) FROM 지식.relations r "
        "JOIN 지식.relation_kinds k ON k.id = r.kind_id "
        "WHERE k.name = 'co_movement'",
    )
    return months, lines


def _read_graph(connection: Connection) -> list[Sequence[tuple]]:
    """번호는 다시 지으면 달라질 수 있어서 이름과 값만 견준다."""
    return [_fetch(connection, query) for query in _GRAPH_QUERIES]


_GRAPH_QUERIES = (
    'SELECT "table", count(*) FROM 지식.changes GROUP BY 1 ORDER BY 1',
    "SELECT known_at, kind_id, a.code, b.code, t.code, r.status, "
    "r.strength, r.strength_back, r.starts_at, r.ends_at, r.evidence "
    "FROM 지식.relations r "
    "JOIN 지식.companies a ON a.id = r.from_company_id "
    "LEFT JOIN 지식.companies b ON b.id = r.to_company_id "
    "LEFT JOIN 지식.themes t ON t.id = r.to_theme_id ORDER BY r.seq",
    "SELECT known_at, summary, stage, checked_by, amount "
    "FROM 지식.events ORDER BY seq",
    "SELECT data, source, starts_at, ends_at, known_at "
    "FROM 지식.coverage ORDER BY seq",
)
