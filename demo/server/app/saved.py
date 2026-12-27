"""사용자가 만든 것(전략, 백테스트, 모의 계좌, 설정)을 담는 SQLite.

각 모듈이 자기 테이블을 `saved.init(SCHEMA)`로 만든다. 다른 모듈의 테이블은 그 모듈의 함수로만 읽는다.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any


def file_problem(file: Path) -> str | None:
    """서버를 켜기 전에 저장 파일을 한 번 읽고 써 본다. 문제가 있으면 무엇이 문제이고 어떻게 하면 되는지 알려 준다."""
    afresh = "파일이 있는 폴더의 이름을 바꿔 두고 다시 켜면 새로 시작합니다. 있던 파일은 지우지 않습니다."
    try:
        with closing(sqlite3.connect(file)) as db:
            sound = db.execute("PRAGMA quick_check(1)").fetchone() == ("ok",)
            [version] = db.execute("PRAGMA user_version").fetchone()
            db.execute(f"PRAGMA user_version = {version}")  # 쓸 수 있는지 보려고 있던 값을 그대로 다시 적는다
    except sqlite3.OperationalError as e:
        return f"저장 파일을 읽고 쓸 수 없습니다: {file} ({e})\n쓰기 권한과 디스크에 남은 공간을 확인해 주세요. {afresh}"
    except sqlite3.DatabaseError:  # SQLite 파일이 아니거나 알아볼 수 없다
        sound = False
    return None if sound else f"저장 파일이 깨져서 열 수 없습니다: {file}\n{afresh}"


class Saved:
    def __init__(self, path: Path | str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")

    def init(self, schema: str) -> None:
        """CREATE TABLE IF NOT EXISTS 문을 실행한다."""
        with self._lock:
            self._db.executescript(schema)

    def rows(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, params)]

    def one(self, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute(sql, params).fetchone()
        return dict(row) if row else None

    def run(self, sql: str, params: Sequence[Any] = ()) -> int:
        """쓰기 한 번. 새로 넣은 행의 번호를 돌려준다."""
        with self._lock:
            return self._db.execute(sql, params).lastrowid or 0

    @contextmanager
    def together(self) -> Iterator[None]:
        """여러 쓰기를 한 번에 확정한다. 중간에 실패하면 모두 되돌린다."""
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield
                self._db.execute("COMMIT")
            except BaseException:
                if self._db.in_transaction:  # 디스크가 가득 차면 SQLite 가 스스로 되돌리기도 한다
                    self._db.execute("ROLLBACK")
                raise

    def get(self, key: str, default: Any = None) -> Any:
        """작은 설정 하나. JSON 으로 저장한다."""
        row = self.one("SELECT value FROM settings WHERE key = ?", (key,))
        return json.loads(row["value"]) if row else default

    def put(self, key: str, value: Any) -> None:
        self.run("INSERT INTO settings VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                 (key, json.dumps(value, ensure_ascii=False)))

    def close(self) -> None:
        with self._lock:
            self._db.close()
