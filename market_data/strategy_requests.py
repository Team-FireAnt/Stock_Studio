"""화면이 보낸 Alchemy 코드를 검사하거나 지난 며칠에 돌려서 HTTP로 답한다(이슈 #89).

코드가 틀린 것은 서버의 오류가 아니므로, 200으로 답하고 ok를 false로 둔다. 결과의 모양은 이슈 #72와 같다.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from history import FIRST_TICK_DAY, SEOUL, Moment, read_days
from messages import Code
from relations import ask_graph_server
from strategy import Account, StrategyError, open_strategy, run_backtest

logger = logging.getLogger("uvicorn.error")

MAX_DAYS = 31
MAX_CODES = 10
MAX_CODE_DAYS = 60  # 종목 수 × 평일 수. 더 많으면 메모리가 모자라 시세까지 멈출 수 있다
MAX_CASH = 1_000_000_000_000  # VM이 셀 수 있는 돈의 한도(약 9조 원)보다 작게 둔다
TIMEOUT_SECONDS = 60
LISTS = ("plots", "markers", "hlines", "signals", "fills", "unfilled", "equity", "trace")
SAMPLE_CODE = "000660"  # 검사할 때는 봉을 넣지 않아서 어떤 종목이든 괜찮다

router = APIRouter()
running = asyncio.Semaphore(1)  # 수집기와 같은 서버라서 전략은 한 번에 하나만 돌린다

Percent = Annotated[float, Field(ge=0, lt=100)]


class CheckRequest(BaseModel):
    source: Annotated[str, Field(max_length=100_000)]


class AccountRequest(CheckRequest):
    """계좌 하나로 여러 종목을 사고파는 전략. 지난 며칠에 돌릴 때와 장중에 켤 때가 같다."""

    codes: Annotated[list[Code], Field(min_length=1, max_length=MAX_CODES)]
    leader: Code | None = None
    cash: Annotated[int, Field(gt=0, le=MAX_CASH)]
    fee_pct: Percent = 0  # 사고팔 때 각각 낸다
    tax_pct: Percent = 0  # 팔 때만 낸다

    @field_validator("codes")
    @classmethod
    def check_codes(cls, codes: list[str]) -> list[str]:
        if len(set(codes)) < len(codes):
            raise ValueError("codes: 같은 종목이 두 번 들어 있습니다.")
        return codes

    def to_options(self) -> list[str]:
        return Account(self.cash, self.fee_pct, self.tax_pct).to_options()


class Trace(BaseModel):
    """봉마다의 조건 값을 볼 종목과 구간. 봉이 끝난 시각이고 둘 다 포함한다(이슈 #117)."""

    code: Code
    first: Annotated[Moment, Field(alias="from")]
    last: Annotated[Moment, Field(alias="to")]

    def to_options(self) -> list[str]:
        return ["--trace", self.code, str(int(self.first.timestamp())), str(int(self.last.timestamp()))]


class RunRequest(AccountRequest):
    first: Annotated[date, Field(alias="from")]
    last: Annotated[date, Field(alias="to")]
    trace: Trace | None = None

    @model_validator(mode="after")
    def check_values(self) -> "RunRequest":
        if self.first < FIRST_TICK_DAY:
            raise ValueError(f"from: {FIRST_TICK_DAY}부터 돌릴 수 있습니다.")
        if not 0 <= (self.last - self.first).days < MAX_DAYS:
            raise ValueError(f"to: from과 같거나 뒤여야 하고, {MAX_DAYS}일까지 돌릴 수 있습니다.")
        if len(self.codes) * len(self.list_weekdays()) > MAX_CODE_DAYS:
            raise ValueError(f"codes: 종목 수와 평일 수를 곱해 {MAX_CODE_DAYS}까지 돌릴 수 있습니다.")
        if self.trace and self.trace.code not in self.codes:
            raise ValueError("trace: codes에 있는 종목이어야 합니다.")
        if self.trace and self.trace.first > self.trace.last:
            raise ValueError("trace: to는 from과 같거나 뒤여야 합니다.")
        return self

    def list_weekdays(self) -> list[date]:
        days = (self.first + timedelta(days=count) for count in range((self.last - self.first).days + 1))
        return [day for day in days if day.weekday() < 5]


def create_failure(errors: list[dict]) -> dict:
    empty = {"line": None, "column": None, "type": "E_RUN"}
    return ({"ok": False, "code": None, "interval": None, "return_pct": None, "trade_count": None}
            | {name: [] for name in LISTS} | {"errors": [empty | error for error in errors]})


async def check(source: str) -> dict:
    try:
        async with open_strategy(source, [SAMPLE_CODE], SAMPLE_CODE) as strategy:
            return {"ok": True, "interval": strategy.started["interval"], "errors": []}
    except StrategyError as error:
        return {"ok": False, "interval": None, "errors": create_failure(error.errors)["errors"]}


async def run(request: RunRequest, candles: list[dict]) -> dict | bytes:
    traded = {candle["code"] for candle in candles}
    if missing := [code for code in request.codes if code not in traded]:
        return create_failure([{"message": f"이 기간에는 봉이 없는 종목입니다: {', '.join(missing)}"}])
    options = [*request.to_options(), *(request.trace.to_options() if request.trace else ())]
    try:
        return await run_backtest(request.source, request.codes, request.leader, candles, options)
    except StrategyError as error:
        return create_failure(error.errors)


@router.post("/strategy/check")
async def check_strategy(request: CheckRequest) -> dict:
    async with running, give_up_when_late("코드 검사가"):
        return await check(request.source)


@router.post("/strategy/run")
async def run_strategy(request: RunRequest):
    """며칠을 계좌 하나로 이어서 돌리고 결과를 하나로 준다. 산 주식도 다음 날로 이어진다."""
    codes = list(dict.fromkeys(code for code in (*request.codes, request.leader) if code))
    async with running, give_up_when_late("실행이"):
        await require_graph_server(request)
        result = await run(request, await read_days(request.list_weekdays(), codes))
    return Response(result, media_type="application/json") if isinstance(result, bytes) else result


@asynccontextmanager
async def give_up_when_late(what: str) -> AsyncIterator[None]:
    """전략 하나가 끝나지 않아 다음 사람이 계속 기다리는 일을 막는다. VM도 함께 꺼진다."""
    try:
        async with asyncio.timeout(TIMEOUT_SECONDS):
            yield
    except TimeoutError as error:
        raise HTTPException(504, f"{what} {TIMEOUT_SECONDS}초 안에 끝나지 않았습니다.") from error


async def require_graph_server(request: AccountRequest) -> None:
    """VM은 관계를 모르면 사지 않기만 한다. 그래프 서버가 꺼진 것을 '살 때가 없었다'로 보이지 않게 먼저 확인한다."""
    if not any(word in request.source for word in (".suppliers", ".customers")):
        return
    now = int(datetime.now(SEOUL).timestamp())
    try:
        await ask_graph_server("RELATIONS", request.leader or request.codes[0], str(now))
    except (OSError, EOFError, ValueError) as error:
        logger.warning("그래프 서버가 답하지 않아 전략을 돌리지 않았습니다: %r", error)
        raise HTTPException(502, "공급 관계를 읽지 못했습니다. 그래프 서버가 켜져 있는지 보세요.") from error
