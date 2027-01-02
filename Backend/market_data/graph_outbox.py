"""그래프 DB에 넣을 것을 파일로 내놓는다. 서버 A의 graph_writer가 가져가 그래프 DB에 넣는다.

ClickHouse에 넣는 일과 서로 기다리지 않게 하려는 것이다. 어느 한쪽이 멈춰도 다른 쪽은 계속 들어간다.
예전 수집기(Collector 저장소)에도 deploy/graph/on_a.sh가 이 파일을 그대로 복사해 쓴다. 그래서 표준 라이브러리만 쓴다.
폴더가 없으면 아무것도 하지 않는다. graph_writer를 켤 때 폴더를 만든다.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

TABLES = {"dart_disclosures", "dart_supply_contracts", "news_articles", "ls_news", "ls_news_bodies", "ls_themes"}


def _encode(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.timestamp()
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(type(value).__name__)


def drop(folder: str | Path, table: str, columns: Sequence[str], rows: Iterable[Sequence[Any]]) -> None:
    """시각은 Unix 초로 적는다. 실패해도 받는 일은 멈추지 않는다. 빠진 것은 graph_writer가 ClickHouse에서 찾아 넣는다."""
    folder = Path(folder)
    if table not in TABLES or not folder.is_dir():
        return
    try:
        name = f"{time.time_ns()}-{os.getpid()}-{table}"
        writing = folder / f"{name}.writing"
        with writing.open("w", encoding="utf-8") as file:
            file.writelines(json.dumps(dict(zip(columns, row, strict=True)), ensure_ascii=False, default=_encode) + "\n" for row in rows)
        writing.rename(folder / f"{name}.jsonl")
    except (OSError, TypeError, ValueError) as error:
        log.warning("cannot hand %s to the graph writer: %s", table, type(error).__name__)
