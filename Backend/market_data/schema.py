"""표를 만든다. 시험용 데이터베이스에서만 돈다: python -m market_data.schema

운영 서버의 표를 바꾸는 일은 사람이 DB/clickhouse의 파일을 보고 직접 한다.
"""

from __future__ import annotations

import re
import sys

from clickhouse_connect.driver.client import Client

from market_data import config as configuration
from market_data import db
from market_data.config import Config
from shared import settings

FOLDER = settings.ROOT / "DB" / "clickhouse"
SAMPLE_MARK = "sample_history"  # market_state에 이 이름이 있으면 지어낸 자료를 넣는 데이터베이스다


def statements(database: str) -> list[str]:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", database):
        raise ValueError(f"unsafe database name: {database!r}")
    found = []
    for path in sorted(FOLDER.glob("*.sql")):
        text = re.sub(r"--[^\n]*", "", path.read_text(encoding="utf-8")).replace("{db}", database)
        found += [part.strip() for part in text.split(";") if part.strip()]
    return found


def apply(config: Config, client: Client | None = None) -> int:
    """두 번 돌려도 같은 결과다. 돌린 문장의 수를 돌려준다."""
    refuse_unless_test(config)
    client = client or db.connect(config, database="default")
    parts = statements(config.clickhouse_db)
    for part in parts:
        client.command(part)
    if not is_marked(client, config.clickhouse_db):
        mark(client, config.clickhouse_db)
    return len(parts)


def refuse_unless_test(config: Config) -> None:
    """지우거나 표를 바꾸기 전에 부른다. 시험용이라는 것이 확실하지 않으면 멈춘다."""
    if not config.is_sample or not config.is_local:
        raise SystemExit("refused: this only runs with MARKET_SOURCE=sample and ClickHouse and Redis on this computer")
    client = db.connect(config, database="default")
    name = config.clickhouse_db
    filled = [row[0] for row in client.query("SELECT name FROM system.tables WHERE database = {name:String} AND total_rows > 0 ORDER BY name", parameters={"name": name}).result_rows]
    if filled and not ("market_state" in filled and is_marked(client, name)):  # 터널을 열어 두면 운영 DB도 이 컴퓨터의 주소로 보인다
        raise SystemExit(f"refused: {name} has rows but was not made by this program ({', '.join(filled[:3])}). it may hold real data. use another CLICKHOUSE_DB")
    client.close()


def is_marked(client: Client, database: str) -> bool:
    return bool(client.query(f"SELECT 1 FROM {database}.market_state WHERE name = {{name:String}} LIMIT 1", parameters={"name": SAMPLE_MARK}).result_rows)


def mark(client: Client, database: str, value: str = "") -> None:
    """지어낸 자료를 넣는 곳이라고 적어 둔다. value는 무엇을 넣었는지다."""
    client.insert("market_state", [[SAMPLE_MARK, value]], column_names=["name", "value"], database=database)


def main() -> None:
    config = configuration.load()
    count = apply(config)
    print(f"{config.clickhouse_db}: {count} statements applied from {FOLDER}")


if __name__ == "__main__":
    sys.exit(main())
