"""화면이 보낸 Alchemy 코드를 검사하거나 지난 며칠에 돌려서 HTTP로 답한다(이슈 #89).

코드가 틀린 것은 서버의 오류가 아니므로, 200으로 답하고 ok를 false로 둔다. 결과의 모양은 이슈 #72와 같다.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from candles import ALLOWED_MINUTES
from history import FIRST_TICK_DAY, SEOUL, Moment, read_days, read_safely
from messages import Code
from relations import ask_graph_server
from stored_candles import FIRST_STORED_DAY, LAST_STORED_DAY, find_split_codes, read_rows
from strategy import Account, StrategyError, create_rows, open_strategy, run_backtest

logger = logging.getLogger("uvicorn.error")

# 체결로 봉을 만들어 돌리는 양. 이보다 길거나 많으면 저장된 1분봉을 읽고 결과에서 그린 것을 뺀다
MAX_TICK_DAYS = 31
MAX_TICK_CODE_DAYS = 60  # 종목 수 × 평일 수
MAX_CODES = 10
MAX_RUN_CODES = 20  # 5분봉처럼 1분봉보다 긴 봉으로 지난 날을 돌릴 때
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
    codes: Annotated[list[Code], Field(min_length=1, max_length=MAX_RUN_CODES)]
    first: Annotated[date, Field(alias="from")]
    last: Annotated[date, Field(alias="to")]
    drawings: bool = True  # 거짓이면 plots, markers, hlines를 비워서 준다(이슈 #136)
    trace: Trace | None = None

    @model_validator(mode="after")
    def check_values(self) -> "RunRequest":
        if self.first < FIRST_STORED_DAY:
            raise ValueError(f"from: {FIRST_STORED_DAY}부터 돌릴 수 있습니다.")
        if self.last < self.first:
            raise ValueError("to: from과 같거나 뒤여야 합니다.")
        if self.reads_stored and self.last > LAST_STORED_DAY:
            raise ValueError(f"to: {FIRST_TICK_DAY} 전부터 돌리거나, {MAX_TICK_DAYS}일을 넘거나, 종목 수와 평일 수를 곱해 "
                             f"{MAX_TICK_CODE_DAYS}을 넘으면 {LAST_STORED_DAY}까지 돌릴 수 있습니다.")
        if self.trace and self.trace.code not in self.codes:
            raise ValueError("trace: codes에 있는 종목이어야 합니다.")
        if self.trace and self.trace.first > self.trace.last:
            raise ValueError("trace: to는 from과 같거나 뒤여야 합니다.")
        return self

    @property
    def is_long(self) -> bool:
        return ((self.last - self.first).days >= MAX_TICK_DAYS
                or len(self.codes) * len(self.list_weekdays()) > MAX_TICK_CODE_DAYS)

    @property
    def reads_stored(self) -> bool:
        """한 번의 실행에 두 가지 봉이 섞이지 않게, 저장된 봉을 읽으면 처음부터 끝까지 그것만 읽는다."""
        return self.is_long or self.first < FIRST_TICK_DAY

    @property
    def has_drawings(self) -> bool:
        return self.drawings and not self.is_long

    def list_codes(self) -> list[str]:
        """기준 종목까지 봉을 읽을 종목."""
        return list(dict.fromkeys(code for code in (*self.codes, self.leader) if code))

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


async def run(request: RunRequest) -> dict | bytes:
    async with open_strategy(request.source, [SAMPLE_CODE], SAMPLE_CODE) as strategy:
        minutes = int(strategy.started["interval"].removesuffix("m"))
    if minutes not in ALLOWED_MINUTES:
        raise StrategyError([{"message": f"{minutes}분봉은 돌릴 수 없습니다. {ALLOWED_MINUTES} 가운데 하나로 적어 주세요."}])
    if minutes == 1 and len(request.codes) > MAX_CODES:
        raise StrategyError([{"message": f"1분봉 전략은 종목을 {MAX_CODES}개까지 돌릴 수 있습니다."}])
    options = [*request.to_options(), *(request.trace.to_options() if request.trace else ())]
    run_period = run_stored if request.reads_stored else run_ticks
    return await run_period(request, minutes, options)


async def run_ticks(request: RunRequest, minutes: int, options: list[str]) -> bytes:
    candles = await read_days(request.list_weekdays(), minutes, request.list_codes())
    require_candles(request, {candle["code"] for candle in candles})
    return await run_backtest(request.source, create_rows(request.codes, request.leader, candles), options,
                              request.has_drawings)


async def run_stored(request: RunRequest, minutes: int, options: list[str]) -> bytes:
    if split := await read_safely(find_split_codes, request.first, request.last, request.list_codes()):
        raise StrategyError([{"message": "이 기간에 액면분할처럼 주식 수가 바뀌어 가격이 이어지지 않는 종목이라 "
                                         f"돌릴 수 없습니다: {', '.join(split)}"}])

    def read() -> Iterator[str]:
        found: set[str] = set()
        try:
            yield from read_rows(request.first, request.last, minutes, request.codes, request.leader, found)
        except (RuntimeError, OSError) as error:
            logger.exception("저장된 분봉을 읽지 못했습니다")
            raise HTTPException(502, "시세를 읽지 못했습니다. 서버 로그를 보세요.") from error
        require_candles(request, found)
    return await run_backtest(request.source, read(), options, request.has_drawings)


def require_candles(request: RunRequest, found: set[str]) -> None:
    if missing := [code for code in request.codes if code not in found]:
        raise StrategyError([{"message": f"이 기간에는 봉이 없는 종목입니다: {', '.join(missing)}"}])


@router.post("/strategy/check")
async def check_strategy(request: CheckRequest) -> dict:
    async with running, give_up_when_late("코드 검사가"):
        return await check(request.source)


@router.post("/strategy/run")
async def run_strategy(request: RunRequest):
    """지난 봉을 계좌 하나로 이어서 돌리고 결과를 하나로 준다. 산 주식도 다음 날로 이어진다."""
    async with running, give_up_when_late("실행이"):
        await require_graph_server(request)
        try:
            result = await run(request)
        except StrategyError as error:
            result = create_failure(error.errors)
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
