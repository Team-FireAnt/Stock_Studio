from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import Field

from app import accounts, config, views
from app.live import report, runs
from app.web import App, Before, Body, Me

router = APIRouter()


class LiveRequest(Body):
    strategy_id: int | None = None
    source: str = Field(max_length=config.SOURCE_MAX)
    codes: list[str]
    fee_pct: float
    tax_pct: float


@router.get("/api/live")
async def current(app: App, me: Me) -> dict[str, Any]:
    async with app.db.begin() as conn:
        return {"strategies": await views.lives(conn, await runs.current(conn, me["id"]))}


@router.post("/api/live")
async def start(body: LiveRequest, app: App, me: Me) -> dict[str, Any]:
    row = await runs.start(app.db, app.alchemy, app.market, me["id"], body.model_dump())
    async with app.db.begin() as conn:
        return await views.live(conn, me["id"], row["id"])


@router.delete("/api/live/{live_id}")
async def stop(live_id: str, app: App, me: Me) -> dict[str, Any]:
    await runs.stop(app.db, me["id"], live_id)
    async with app.db.begin() as conn:
        return await views.live(conn, me["id"], live_id)


@router.get("/api/live/orders")
async def orders(
    app: App,
    me: Me,
    code: str | None = None,
    first_t: Annotated[int | None, Query(alias="from")] = None,
    last_t: Annotated[int | None, Query(alias="to")] = None,
    before: Before = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> dict[str, Any]:
    async with app.db.begin() as conn:
        rows, more = await report.list_orders(conn, me["id"], code=code, first_t=first_t, last_t=last_t, before=before, limit=limit)
    return {"orders": rows, "more": more}


@router.get("/api/live/report")
async def build_report(app: App, me: Me) -> dict[str, Any]:
    now = await views.snapshot(app, me["id"])
    async with app.db.begin() as conn:
        account = await accounts.active(conn, me["id"])
        codes = set(now.codes) | set(await report.strategy_lots(conn, account["id"]))
        found = await report.build(conn, me["id"], now.quotes if codes <= set(now.quotes) else await app.market.quotes(codes))
        found["runs"] = await views.lives(conn, await runs.past(conn, me["id"]))
    return found
