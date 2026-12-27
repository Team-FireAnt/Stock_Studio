"""관심 종목. 사용자가 담은 순서를 그대로 지킨다."""
from __future__ import annotations

from collections.abc import Sequence

from ..saved import Saved

SCHEMA = "CREATE TABLE IF NOT EXISTS watchlist (id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL UNIQUE)"
FIRST = ("000660", "042700", "005930", "035420")  # 처음 켠 화면이 비어 있지 않게 넣어 두는 종목


class Watchlist:
    def __init__(self, saved: Saved, known: Sequence[str] = ()):
        """known 은 시세가 있는 종목이다. 비어 있으면 모두 있는 것으로 본다."""
        self._saved = saved
        saved.init(SCHEMA)
        if not saved.get("watchlist_filled"):  # 사용자가 모두 지웠을 때 다시 채우지 않게 한 번만 한다
            with saved.together():
                for symbol in [s for s in FIRST if not known or s in known] or known[: len(FIRST)]:
                    self.add(symbol)
                saved.put("watchlist_filled", True)

    def symbols(self) -> list[str]:
        return [r["symbol"] for r in self._saved.rows("SELECT symbol FROM watchlist ORDER BY id")]

    def add(self, symbol: str) -> None:
        self._saved.run("INSERT INTO watchlist (symbol) VALUES (?) ON CONFLICT DO NOTHING", (symbol,))

    def remove(self, symbol: str) -> None:
        self._saved.run("DELETE FROM watchlist WHERE symbol = ?", (symbol,))
