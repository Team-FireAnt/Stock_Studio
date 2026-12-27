"""백테스트, 실행, 모의 계좌, 거래 헌법, 알림."""
from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from ..engine.runs import Mode
from ..engine.service import TradingService
from ..services import Services, services
from .values import Id, Source, Word

router = APIRouter()


def trading(svc: Services = Depends(services)) -> TradingService:
    return svc.trading


Trading = Annotated[TradingService, Depends(trading)]


class PreviewIn(BaseModel):
    source: Source
    symbol: Word | None = None
    days: int = 2


class BacktestIn(BaseModel):
    strategy_id: Id | None = None
    source: Source | None = None
    name: Word | None = None
    symbol: Word | None = None
    first: Word = Field(alias="from")
    last: Word = Field(alias="to")
    cash: int = 10_000_000
    fee_pct: float = 0.015


class RunIn(BaseModel):
    strategy_id: Id
    mode: Mode
    day: Word | None = None
    start: Word | None = None
    speed: int | None = None
    cash: int | None = None
    symbol: Word | None = None
    restart: bool = False


class ControlIn(BaseModel):
    action: Literal["pause", "resume", "stop", "speed", "seek"]
    value: float | None = Field(None, allow_inf_nan=False)


class TriggerIn(BaseModel):
    price: int
    when: Literal["above", "below"]


class OrderChangeIn(BaseModel):
    quantity: int
    limit_price: int | None = None
    trigger: TriggerIn | None = None


class OrderIn(OrderChangeIn):
    symbol: Word
    side: Literal["buy", "sell"]


@router.post("/alchemy/preview")
def preview(body: PreviewIn, engine: Trading) -> dict[str, Any]:
    return engine.preview(body.source, body.symbol, body.days)


# ---- 백테스트 ----------------------------------------------------------------


@router.get("/backtests")
def backtests(engine: Trading) -> list[dict[str, Any]]:
    return engine.backtests()


@router.post("/backtests")
def start_backtest(body: BacktestIn, engine: Trading) -> dict[str, Any]:
    return engine.start_backtest(body.model_dump(by_alias=True, exclude_none=True))


@router.get("/backtests/{backtest_id}")
def backtest(backtest_id: Id, engine: Trading) -> dict[str, Any]:
    return engine.backtest(backtest_id)


@router.delete("/backtests/{backtest_id}", status_code=204)
def delete_backtest(backtest_id: Id, engine: Trading) -> None:
    engine.delete_backtest(backtest_id)


@router.get("/backtests/{backtest_id}/debug/{no}")
def debug(backtest_id: Id, no: int, engine: Trading) -> dict[str, Any]:
    return engine.debug(backtest_id, no)


# ---- 실행 -------------------------------------------------------------------


@router.get("/runs")
def runs(engine: Trading, strategy_id: Id | None = None, mode: Mode | None = None) -> list[dict[str, Any]]:
    return engine.runs(strategy_id, mode)


@router.post("/runs")
def start_run(body: RunIn, engine: Trading) -> dict[str, Any]:
    return engine.start_run(body.model_dump(exclude_none=True))


@router.get("/runs/{run_id}")
def run(run_id: Id, engine: Trading) -> dict[str, Any]:
    return engine.run(run_id)


@router.post("/runs/{run_id}/control")
def control(run_id: Id, body: ControlIn, engine: Trading) -> dict[str, Any]:
    return engine.control(run_id, body.action, body.value)


# ---- 모의 계좌 ----------------------------------------------------------------


@router.get("/account")
def account(engine: Trading) -> dict[str, Any]:
    return engine.account()


@router.post("/account/reset")
def reset_account(engine: Trading) -> dict[str, Any]:
    return engine.reset_account()


@router.get("/orders")
def orders(engine: Trading, limit: Annotated[int, Query(ge=1, le=500)] = 100) -> list[dict[str, Any]]:
    return engine.orders(limit)


@router.post("/orders")
def order(body: OrderIn, engine: Trading) -> dict[str, Any]:
    return engine.order(body.model_dump())


@router.put("/orders/{order_id}")
def change_order(order_id: Id, body: OrderChangeIn, engine: Trading) -> dict[str, Any]:
    return engine.change_order(order_id, body.model_dump())


@router.delete("/orders/{order_id}")
def cancel_order(order_id: Id, engine: Trading) -> dict[str, Any]:
    return engine.cancel_order(order_id)


# ---- 거래 헌법과 알림 ------------------------------------------------------------


@router.get("/constitution")
def constitution(engine: Trading) -> dict[str, Any]:
    return engine.constitution()


@router.put("/constitution")
def change_constitution(values: dict[Word, float], engine: Trading) -> dict[str, Any]:
    """`{규칙 id: 값}`. 줄이는 것은 바로, 늘리는 것은 다음 거래일부터 적용된다."""
    return engine.change_constitution(values)


@router.get("/alerts")
def alerts(engine: Trading) -> list[dict[str, Any]]:
    return engine.alerts.recent()


@router.post("/alerts/read", status_code=204)
def read_alerts(engine: Trading) -> None:
    engine.alerts.read_all()
