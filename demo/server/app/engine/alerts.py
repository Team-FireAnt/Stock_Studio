"""알림. 저장하고, 화면에 보내고, 설정했으면 슬랙에도 보낸다."""
from __future__ import annotations

import logging
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from itertools import count
from typing import Any

import httpx

from ..hub import Hub
from ..market import rules
from ..saved import Saved

log = logging.getLogger("stock-studio.alerts")
logging.getLogger("httpx").setLevel(logging.WARNING)  # httpx 는 요청 주소를 기록에 남긴다. 슬랙 주소는 비밀이라 남기면 안 된다

SCHEMA = """
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, t INTEGER NOT NULL, level TEXT NOT NULL, title TEXT NOT NULL,
    text TEXT NOT NULL, link TEXT NOT NULL, read INTEGER NOT NULL DEFAULT 0
);
"""
SHOWN = 100


class Alerts:
    def __init__(self, saved: Saved, hub: Hub, slack_url: str):
        self._saved = saved
        self._hub = hub
        self._slack_url = slack_url
        # 슬랙이 느려도 주문 처리는 기다리지 않는다
        self._slack = ThreadPoolExecutor(max_workers=1, thread_name_prefix="slack")
        self._slack_failed = False
        self._unsaved_ids = count(-1, -1)  # 저장된 번호와 겹치지 않는다
        saved.init(SCHEMA)

    def add(self, level: str, title: str, text: str, link: str = "") -> None:
        """주문을 처리하는 도중에도 부르므로 실패하지 않는다. 저장하지 못한 알림도 보고 있는 화면과 슬랙에는 보낸다."""
        alert = {"t": int(rules.now()), "level": level, "title": title, "text": text, "link": link}
        try:
            new = self._saved.run("INSERT INTO alerts (t, level, title, text, link) VALUES (?, ?, ?, ?, ?)",
                                  tuple(alert.values()))
        except sqlite3.Error as e:
            log.warning("알림을 저장하지 못했습니다: %s", e)
            new = next(self._unsaved_ids)
        self._hub.publish("alerts", {"id": new, **alert, "read": False})
        if self._slack_url:
            self._slack.submit(self._send, f"*{title}*\n{text}")

    def clear(self) -> None:
        self._saved.run("DELETE FROM alerts")

    def _send(self, text: str) -> None:
        try:
            httpx.post(self._slack_url, json={"text": text}, timeout=5).raise_for_status()
            self._slack_failed = False
        except httpx.HTTPError as e:
            if not self._slack_failed:  # 계속 실패하는 동안 같은 기록을 쌓지 않는다
                log.warning("슬랙에 알림을 보내지 못했습니다: %s", type(e).__name__)  # 오류 문장에는 슬랙 주소가 들어 있다
            self._slack_failed = True

    def recent(self) -> list[dict[str, Any]]:
        """최신부터."""
        rows = self._saved.rows("SELECT * FROM alerts ORDER BY id DESC LIMIT ?", (SHOWN,))
        return [r | {"read": bool(r["read"])} for r in rows]

    def read_all(self) -> None:
        self._saved.run("UPDATE alerts SET read = 1 WHERE read = 0")

    def close(self) -> None:
        self._slack.shutdown(wait=False, cancel_futures=True)
