"""거래가 끊긴 기간을 PostgreSQL에 저장한다. (검증 23, 24, 25)"""

from collections.abc import Iterable
from pathlib import Path

import psycopg

from knowledge_graph.trading.trading_gap import TradingGap

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def replace_gaps(
    connection: psycopg.Connection, gaps: Iterable[TradingGap]
) -> None:
    """통째로 바꾸고 그래프 서버에 알린다. 실패하면 옛것이 남는다."""
    with connection.transaction():
        connection.execute(_SCHEMA_PATH.read_text(encoding="utf-8"))
        connection.execute("DELETE FROM trading_gaps")
        with connection.cursor() as cursor:
            cursor.executemany(_INSERT, [
                (gap.stock_code, gap.closed_on, gap.reopened_on, gap.reason)
                for gap in gaps
            ])
        connection.execute(f"NOTIFY {_CHANGE_CHANNEL}")


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# graph_server/src/watcher.rs가 같은 이름으로 기다린다.
_CHANGE_CHANNEL = "graph_changed"

_SCHEMA_PATH = Path(__file__).parents[1] / "supply" / "schema.sql"

_INSERT = (
    "INSERT INTO trading_gaps (stock_code, closed_on, reopened_on, reason)"
    " VALUES (%s, %s, %s, %s)"
)
