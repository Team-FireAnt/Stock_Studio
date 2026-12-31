"""백테스트의 전체 결과를 압축해 디스크에 둔다. 요약만 PostgreSQL에 둔다(틱큐 명세 8번)."""

from __future__ import annotations

import gzip
import json
import logging
import os
import zlib
from pathlib import Path
from typing import Any

from app.errors import Refused

log = logging.getLogger(__name__)


class ResultStore:
    """결과 하나에 파일 하나. 이름은 PostgreSQL의 `result_file`에 적어 두고, 결과를 지우면 파일도 지운다."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def write(self, backtest_id: int, attempt: int, result: dict[str, Any]) -> str:
        """다 쓴 뒤에 이름을 바꾼다. 쓰다가 멈춰도 반쪽 결과가 보이지 않는다.

        몇 번째 시도인지를 이름에 넣는다. 늦게 끝난 앞의 시도가 다음 시도의 파일을 덮거나 지우지 않는다.
        """
        self._folder.mkdir(parents=True, exist_ok=True)
        name = f"{backtest_id}-{attempt}.json.gz"
        writing = self._folder / f".{name}.{os.getpid()}"
        with gzip.open(writing, "wt", encoding="utf-8", compresslevel=5) as file:
            json.dump(result, file, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        os.replace(writing, self._folder / name)
        return name

    def read(self, name: str) -> bytes:
        """`write`에 준 결과의 JSON. 파일이 없거나 깨졌으면 다시 읽어도 같으므로, 기다리라고 하지 않고 다시 돌리라고 알린다."""
        try:
            return gzip.decompress((self._folder / name).read_bytes())
        except (OSError, EOFError, zlib.error) as error:
            log.error("cannot read the result %s: %r", name, error)
            raise Refused(404, "not_found", "저장해 둔 결과를 읽을 수 없으니 지우고 다시 돌려 주세요.") from error

    def delete(self, name: str) -> None:
        (self._folder / name).unlink(missing_ok=True)
