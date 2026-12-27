"""끝난 날의 계산 결과를 파일로 남긴다.

끝난 날도 바뀐다. 수집기가 저장하지 못했던 시세를 나중에 다시 넣거나, .env 를 다른 DB 로 바꿀 수 있다. 그래서 무엇으로 계산했는지
(made_from: DB 이름, 체결 수, 마지막 수신 시각)를 함께 적고, 읽을 때 달라졌으면 없는 것으로 친다.
"""
from __future__ import annotations

import json
import logging
import threading
from datetime import date
from pathlib import Path
from typing import Any

log = logging.getLogger("stock-studio")


class DayFiles:
    def __init__(self, folder: Path | None):
        self._folder = folder  # None 이면 남기지 않는다

    def read(self, kind: str, day: date, made_from: Any) -> dict[str, Any] | None:
        if self._folder is None:
            return None
        try:
            saved = json.loads(self._path(kind, day).read_text(encoding="utf-8"))
        except (OSError, ValueError):  # 없거나 깨진 파일은 다시 계산해서 덮어쓴다
            return None
        return saved["value"] if saved["made_from"] == json.loads(json.dumps(made_from)) else None

    def write(self, kind: str, day: date, made_from: Any, value: dict[str, Any]) -> None:
        """디스크가 가득 차서 남기지 못해도 이미 계산한 값은 쓸 수 있으므로 실패하지 않는다."""
        if self._folder is None:
            return
        path, text = self._path(kind, day), json.dumps({"made_from": made_from, "value": value}, separators=(",", ":"))
        half = path.with_suffix(f".{threading.get_ident()}")  # 쓰다가 꺼져도 반쪽짜리를 읽는 일이 없게, 다 쓴 뒤에 이름을 바꾼다
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            half.write_text(text, encoding="utf-8")
            half.replace(path)
        except OSError as e:
            log.warning("계산한 값을 남기지 못했습니다. 다음에 켜면 다시 계산합니다: %s", e)
            if half.exists():
                half.unlink()

    def _path(self, kind: str, day: date) -> Path:
        assert self._folder is not None
        return self._folder / f"{kind}-{day}.json"
