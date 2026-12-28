"""화면이 보낸 Alchemy 코드를 검사하거나 지난 며칠에 돌려서 HTTP로 답한다(이슈 #89).

코드가 틀린 것은 서버의 오류가 아니므로, 200으로 답하고 ok를 false로 둔다. 결과의 모양은 이슈 #72와 같다.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from history import FIRST_TICK_DAY, SEOUL, read_days
from messages import Code
from relations import ask_graph_server
from strategy import StrategyError, open_strategy

logger = logging.getLogger("uvicorn.error")

MAX_DAYS = 31
TIMEOUT_SECONDS = 60
LISTS = ("markers", "hlines", "signals", "fills", "unfilled")
SAMPLE_CODE = "000660"  # 검사할 때는 봉을 넣지 않아서 어떤 종목이든 괜찮다

router = APIRouter()
running = asyncio.Semaphore(1)  # 수집기와 같은 서버라서 전략은 한 번에 하나만 돌린다


class CheckRequest(BaseModel):
    source: Annotated[str, Field(max_length=100_000)]


class RunRequest(CheckRequest):
    code: Code
    leader: Code | None = None
    first: Annotated[date, Field(alias="from")]
    last: Annotated[date, Field(alias="to")]

    @model_validator(mode="after")
    def check_days(self) -> "RunRequest":
        if self.first < FIRST_TICK_DAY:
            raise ValueError(f"from: {FIRST_TICK_DAY}부터 돌릴 수 있습니다.")
        if not 0 <= (self.last - self.first).days < MAX_DAYS:
            raise ValueError(f"to: from과 같거나 뒤여야 하고, {MAX_DAYS}일까지 돌릴 수 있습니다.")
        return self


def create_failure(errors: list[dict]) -> dict:
    empty = {"line": None, "column": None, "type": "E_RUN"}
    return ({"ok": False, "code": None, "interval": None, "return_pct": None, "trade_count": None, "plots": []}
            | {name: [] for name in LISTS} | {"errors": [empty | error for error in errors]})


def merge_results(results: list[dict]) -> dict:
    """봉마다 새로 생긴 것만 담긴 결과를 하나로 잇는다. 모두 이으면 VM이 한 번에 돌린 결과와 같다."""
    merged = {key: value for key, value in results[-1].items() if key != "pending_order"}
    for name in LISTS:
        merged[name] = [item for result in results for item in result[name]]
    plots: dict[tuple, dict] = {}
    for plot in (plot for result in results for plot in result["plots"]):
        key = (plot["panel"], plot["name"], plot["color"], plot["unit"])
        plots.setdefault(key, plot | {"points": []})["points"] += plot["points"]
    merged["plots"] = list(plots.values())
    return merged


async def check(source: str) -> dict:
    try:
        async with open_strategy(source, SAMPLE_CODE, SAMPLE_CODE) as strategy:
            return {"ok": True, "interval": strategy.started["interval"], "errors": []}
    except StrategyError as error:
        return {"ok": False, "interval": None, "errors": create_failure(error.errors)["errors"]}


async def run(request: RunRequest, candles: list[dict]) -> dict:
    try:
        async with open_strategy(request.source, request.code, request.leader) as strategy:
            results = [result async for result in strategy.feed(candles)]
            if not results:
                return create_failure([{"message": "이 기간에는 이 종목의 봉이 없습니다."}])
            if cancelled := await strategy.finish():
                results.append(cancelled)
            return merge_results(results)
    except StrategyError as error:
        return create_failure(error.errors)


@router.post("/strategy/check")
async def check_strategy(request: CheckRequest) -> dict:
    async with running, _give_up_when_late("코드 검사가"):
        return await check(request.source)


@router.post("/strategy/run")
async def run_strategy(request: RunRequest) -> dict:
    """며칠을 이어서 돌리고 결과를 하나로 준다. 산 주식도 다음 날로 이어진다."""
    codes = list(dict.fromkeys(code for code in (request.code, request.leader) if code))
    days = [request.first + timedelta(days=count) for count in range((request.last - request.first).days + 1)]
    async with running, _give_up_when_late("실행이"):
        await _require_graph_server(request)
        return await run(request, await read_days(days, codes))


@asynccontextmanager
async def _give_up_when_late(what: str) -> AsyncIterator[None]:
    """전략 하나가 끝나지 않아 다음 사람이 계속 기다리는 일을 막는다. VM도 함께 꺼진다."""
    try:
        async with asyncio.timeout(TIMEOUT_SECONDS):
            yield
    except TimeoutError as error:
        raise HTTPException(504, f"{what} {TIMEOUT_SECONDS}초 안에 끝나지 않았습니다.") from error


async def _require_graph_server(request: RunRequest) -> None:
    """VM은 관계를 모르면 사지 않기만 한다. 그래프 서버가 꺼진 것을 '살 때가 없었다'로 보이지 않게 먼저 확인한다."""
    if not any(word in request.source for word in (".suppliers", ".customers")):
        return
    now = int(datetime.now(SEOUL).timestamp())
    try:
        await ask_graph_server("RELATIONS", request.leader or request.code, str(now))
    except (OSError, EOFError, ValueError) as error:
        logger.warning("그래프 서버가 답하지 않아 전략을 돌리지 않았습니다: %r", error)
        raise HTTPException(502, "공급 관계를 읽지 못했습니다. 그래프 서버가 켜져 있는지 보세요.") from error
