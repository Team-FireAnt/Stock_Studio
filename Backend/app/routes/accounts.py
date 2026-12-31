from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query

from app import accounts, connection, constitution, orders, shapes, views
from app.codes import check_code
from app.errors import bad_input
from app.web import App, Before, Body, Id, Me

router = APIRouter()

_STATUSES = {"armed", "waiting", "partial", "filled", "cancelled", "rejected"}


class NewOrder(Body):
    code: str
    side: Literal["buy", "sell"]
    order_type: Literal["market", "limit"]
    shares: int
    limit_price: int | None = None
    trigger_price: int | None = None


class ChangedOrder(Body):
    limit_price: int | None = None
    shares: int | None = None


class NewLimits(Body):
    limits: dict[str, Any]


class NewConnection(Body):
    broker: str
    values: dict[str, str] = {}
    confirmed: bool = False


@router.get("/api/account")
async def account(app: App, me: Me) -> dict[str, Any]:
    await orders.expire_old(app.db, me["id"])
    return shapes.account(await views.snapshot(app, me["id"]))


@router.post("/api/account/reset")
async def reset(app: App, me: Me) -> dict[str, Any]:
    await connection.reset_mock(app.db, me["id"])
    return shapes.account(await views.snapshot(app, me["id"]))


@router.get("/api/orders")
async def list_orders(
    app: App,
    me: Me,
    day: date | None = None,
    status: str | None = None,
    code: str | None = None,
    before: Before = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict[str, Any]:
    """`status`는 쉼표로 여럿을 받는다."""
    statuses = status.split(",") if status else None
    if statuses and not set(statuses) <= _STATUSES:
        raise bad_input("모르는 주문 상태이니 화면을 새로 고친 뒤 다시 골라 주세요.")
    await orders.expire_old(app.db, me["id"])
    async with app.db.begin() as conn:
        return await views.order_page(conn, me["id"], day=day, statuses=statuses, code=code, before=before, limit=limit)


@router.post("/api/orders")
async def submit(body: NewOrder, app: App, me: Me) -> dict[str, Any]:
    draft = orders.Draft(
        code=check_code(body.code),
        side=body.side,
        order_type=body.order_type,
        shares=body.shares,
        limit_price=body.limit_price if body.order_type == "limit" else None,
        trigger_price=body.trigger_price,
    )
    row = await orders.submit(app.db, app.market, me["id"], draft)
    return await _order(app, me["id"], row["id"])


@router.put("/api/orders/{order_id}")
async def amend(order_id: Id, body: ChangedOrder, app: App, me: Me) -> dict[str, Any]:
    await orders.amend(app.db, app.market, me["id"], order_id, body.limit_price, body.shares)
    return await _order(app, me["id"], order_id)


@router.delete("/api/orders/{order_id}")
async def cancel(order_id: Id, app: App, me: Me) -> dict[str, Any]:
    await orders.cancel(app.db, me["id"], order_id)
    return await _order(app, me["id"], order_id)


@router.get("/api/constitution")
async def limits(app: App, me: Me) -> dict[str, Any]:
    return await views.limits(app, me["id"])


@router.put("/api/constitution")
async def change_limits(body: NewLimits, app: App, me: Me) -> dict[str, Any]:
    async with app.db.begin() as conn:
        await constitution.change(conn, me["id"], body.limits)
    return await views.limits(app, me["id"])


@router.get("/api/connection")
async def current_connection(app: App, me: Me) -> dict[str, Any]:
    async with app.db.begin() as conn:
        return shapes.connection(await accounts.active(conn, me["id"]), app.brokers.values())


@router.post("/api/connection")
async def connect(body: NewConnection, app: App, me: Me) -> dict[str, Any]:
    row = await connection.connect(app.db, app.brokers, app.keys, me["id"], body.broker, body.values, body.confirmed)
    return shapes.connection(row, app.brokers.values())


@router.delete("/api/connection")
async def disconnect(app: App, me: Me) -> dict[str, Any]:
    return shapes.connection(await connection.disconnect(app.db, me["id"]), app.brokers.values())


async def _order(app: App, user_id: int, order_id: int) -> dict[str, Any]:
    async with app.db.begin() as conn:
        return await views.order(conn, user_id, order_id)
