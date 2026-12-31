"""말로 전략을 만드는 일(chat.py)과 종목에 대해 묻는 일(ask.py).

ANTHROPIC_API_KEY가 없으면 정해 둔 규칙으로만 답하고, 답의 `mode`가 "rules"다.
"""

from __future__ import annotations

import logging
from pathlib import Path

from app.assistant.ask import StockQuestions
from app.assistant.chat import StrategyChat
from app.assistant.claude import Claude
from app.clients.alchemy import AlchemyClient
from app.clients.graph import GraphClient
from app.clients.market import MarketClient
from shared import settings

log = logging.getLogger(__name__)

_GUIDE = settings.ROOT / "Alchemy" / "guide" / "ai-guide.md"


class Assistant:
    def __init__(self, alchemy: AlchemyClient, market: MarketClient, graph: GraphClient, *, claude: Claude | None = None) -> None:
        self._claude = claude
        self.chat = StrategyChat(claude, read_guide() if claude else "", alchemy, market)
        self.questions = StockQuestions(claude, market, graph)

    async def close(self) -> None:
        if self._claude is not None:
            await self._claude.close()


def read_guide(path: Path = _GUIDE) -> str:
    """언어를 만드는 쪽이 AI에게 주려고 쓴 설명서. 없으면 빈 글이고, 그때는 AI로 코드를 만들지 않는다."""
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        log.error("no language guide for the AI: %s", path)
        return ""


def from_key(alchemy: AlchemyClient, market: MarketClient, graph: GraphClient, api_key: str) -> Assistant:
    return Assistant(alchemy, market, graph, claude=Claude(api_key) if api_key else None)
