from __future__ import annotations

import asyncio
import gzip
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import Field

from app import config, shapes
from app.backtest import queue
from app.web import App, Before, Body, Id, Me

router = APIRouter()


class BacktestRequest(Body):
    strategy_id: int | None = None
    source: str = Field(max_length=config.SOURCE_MAX)
    codes: list[str]
    first: str = Field(alias="from")
    last: str = Field(alias="to")
    cash: int
    fee_pct: float
    tax_pct: float
    equity_interval: str = "5m"


@router.get("/api/backtests")
async def list_all(app: App, me: Me, strategy_id: Annotated[Before, Query()] = None) -> dict[str, Any]:
    async with app.db.begin() as conn:
        rows = await queue.list_all(conn, me["id"], strategy_id)
        ahead = {row["id"]: await queue.count_ahead(conn, row) for row in rows if row["status"] == "waiting"}
        count = await queue.count(conn, me["id"])
    return {
        "backtests": [
            shapes.backtest(row, queue_ahead=ahead.get(row["id"]), result={"summary": row["summary"]} if row["summary"] else None)
            for row in rows
        ],
        "count": count,
        "limit": config.BACKTEST_KEEP,
    }


@router.post("/api/backtests", status_code=202)
async def submit(body: BacktestRequest, app: App, me: Me) -> dict[str, Any]:
    row = await queue.submit(app.db, app.alchemy, me["id"], body.model_dump(by_alias=True))
    async with app.db.begin() as conn:
        return shapes.backtest(row, queue_ahead=await queue.count_ahead(conn, row), result=None)


@router.get("/api/backtests/{backtest_id}")
async def get(backtest_id: Id, request: Request, app: App, me: Me) -> Response:
    async with app.db.begin() as conn:
        row = await queue.get(conn, me["id"], backtest_id)
        ahead = await queue.count_ahead(conn, row)
    if row["result_file"] is None:
        return JSONResponse(shapes.backtest(row, queue_ahead=ahead, result=None))

    def make() -> Response:
        """결과는 수십 MB일 수 있다. 따로 도는 스레드에서 풀고 묶어, 그동안에도 다른 사람의 요청에 답한다."""
        body = shapes.backtest_json(row, queue_ahead=ahead, result=app.results.read(row["result_file"]))
        if "gzip" not in request.headers.get("accept-encoding", ""):
            return Response(body, media_type="application/json")
        return Response(gzip.compress(body, 5), media_type="application/json", headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"})

    return await asyncio.to_thread(make)


@router.delete("/api/backtests/{backtest_id}", status_code=204)
async def delete(backtest_id: Id, app: App, me: Me) -> None:
    await queue.delete(app.db, app.results, me["id"], backtest_id)
