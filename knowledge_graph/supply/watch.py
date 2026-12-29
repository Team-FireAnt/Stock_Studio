"""켜 두면 새 공시를 1분마다 찾아 PostgreSQL에 더한다. (검증 32, 35)

실행: python -m knowledge_graph.supply.watch
"""

import os
import time

import psycopg

from knowledge_graph.supply import alias_file
from knowledge_graph.supply.clickhouse import ClickHouse
from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.live_updater import LiveUpdater

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def main() -> None:
    """끝나지 않는다. 끊기면 다시 연결해 처음부터 읽는다."""
    source = ClickHouse(
        os.environ["CLICKHOUSE_URL"],
        os.environ["CLICKHOUSE_USER"],
        os.environ["CLICKHOUSE_PASSWORD"],
    )
    while True:
        try:
            follow_disclosures(os.environ["GRAPH_DATABASE_URL"], source)
        except (SupplyError, psycopg.Error) as error:
            print(f"error: {error}. 다시 연결함", flush=True)
            time.sleep(_RETRY_SECONDS)


def follow_disclosures(url: str, source: ClickHouse) -> None:
    """새로 만들어야 할 때 끝난다."""
    aliases = alias_file.read_aliases(alias_file.ALIAS_PATH)
    with psycopg.connect(url, autocommit=True) as connection:
        updater = LiveUpdater(connection, source, aliases)
        while updater.poll():
            time.sleep(_POLL_SECONDS)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 수집기가 새 공시를 받는 간격에 맞춘다. 저장이 길어야 1분 늦어진다.
_POLL_SECONDS = 60
_RETRY_SECONDS = 10


if __name__ == "__main__":
    main()
