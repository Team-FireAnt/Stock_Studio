"""켜 둔 매매 전략의 기록(FE-RUN). 서비스 서버와 전략 실행이 함께 쓴다. 지우는 함수는 없다(FE-RUN-12)."""

from __future__ import annotations

import secrets
from decimal import Decimal
from typing import Any

import psycopg

from app import accounts, alerts, config, constitution, db, events, orders, strategies
from app.clients.alchemy import AlchemyClient, why_unsupported
from app.clients.market import MarketClient
from app.codes import check_codes
from app.errors import Refused, bad_input
from app.korean import won
from shared import clock

_PERCENT_MAX = 1  # 수수료와 세금(FE-STRAT-10)


async def start(database: db.Database, alchemy: AlchemyClient, market: MarketClient, user_id: int, request: dict[str, Any]) -> db.Row:
    """전략을 켠다. 여기서는 기록만 하고, 돌리는 일은 전략 실행 프로그램이 한다."""
    codes = check_codes(request["codes"], most=config.LIVE_CODES, what="종목")
    if not all(0 <= request[name] <= _PERCENT_MAX for name in ("fee_pct", "tax_pct")):
        raise bad_input(f"수수료와 세금은 0부터 {_PERCENT_MAX}% 사이로 적어 주세요.")
    if request["strategy_id"] is None:
        raise bad_input("저장하지 않은 전략은 켤 수 없으니 먼저 저장해 주세요.")
    checked = await alchemy.check(request["source"])
    _check_runnable(checked)
    leader = [checked["leader"]["code"]] if checked["leader"] else []
    known = await market.quotes([*codes, *leader])
    missing = [code for code in [*codes, *leader] if code not in known]
    if missing:
        raise bad_input(f"시세가 없는 종목({', '.join(missing)})이 있으니 빼고 다시 켜 주세요.")
    try:
        async with database.begin() as conn:
            account = await accounts.lock_active(conn, user_id)
            strategy = await strategies.get(conn, user_id, request["strategy_id"])
            await conn.execute("SELECT 1 FROM strategies WHERE id = %s FOR UPDATE", (strategy["id"],))
            await _refuse_after_loss(conn, market, account)
            row = await db.one(
                conn,
                "INSERT INTO live_runs (id, user_id, strategy_id, name, request, names, checked, account_id, state, started_t)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'on', %s) RETURNING *",
                (
                    secrets.token_hex(8), user_id, strategy["id"], strategy["name"], db.json_value(request | {"codes": codes}),
                    db.json_value({code: known[code].name for code in codes}), db.json_value(checked), account["id"], clock.now(),
                ),
            )
            assert row is not None
            await events.publish(conn, "live", user=user_id, id=row["id"])
            return row
    except psycopg.errors.UniqueViolation as error:
        raise Refused(409, "already_on", "켜 둔 매매 전략이 있으니 먼저 끈 뒤 다시 켜 주세요.") from error


async def stop(database: db.Database, user_id: int, live_id: str) -> db.Row:
    async with database.begin() as conn:
        row = await db.one(conn, "SELECT * FROM live_runs WHERE id = %s AND user_id = %s", (live_id, user_id))
        if row is None:
            raise Refused(404, "not_found", "켜 둔 전략을 찾지 못했어요.")
    return await finish(database, live_id, "off", "직접 껐어요.", tell=False)


async def finish(database: db.Database, live_id: str, state: str, ended: str, *, tell: bool = True) -> db.Row:
    """전략을 끝낸다. 기다리던 주문은 체결되지 않은 것으로 남긴다(FE-RUN-11). 이미 끝났으면 그대로 둔다."""
    async with database.begin() as conn:
        account_id = await db.value(conn, "SELECT account_id FROM live_runs WHERE id = %s", (live_id,))
        await accounts.lock(conn, account_id)
        row = await db.one(conn, "SELECT * FROM live_runs WHERE id = %s", (live_id,))
        assert row is not None
        if row["state"] != "on":
            return row
        await orders.close_live(conn, live_id, "전략이 꺼져서 취소했어요.")
        row = await db.one(
            conn,
            "UPDATE live_runs SET state = %s, ended = %s, ended_t = %s, no_data_since = NULL WHERE id = %s RETURNING *",
            (state, ended, clock.now(), live_id),
        )
        assert row is not None
        if tell:
            body = ended + await tell_left_shares(conn, row)
            await alerts.add(conn, row["user_id"], "strategy", f"{row['name']} 전략이 꺼졌어요", body, link=f"/strategies/{row['strategy_id']}")
        await events.publish(conn, "live", user=row["user_id"], id=live_id)
        return row


async def tell_left_shares(conn: db.Connection, run: db.Row) -> str:
    """전략이 스스로 꺼지면 손절도 함께 멈춘다. 지켜 주는 줄 알고 두지 않게, 산 주식이 남았으면 알림에 덧붙인다."""
    held = await db.value(
        conn, "SELECT count(*) FROM strategy_holdings WHERE account_id = %s AND strategy_id = %s", (run["account_id"], run["strategy_id"])
    )
    return " 전략이 산 주식은 그대로 있고 손절도 멈췄으니 직접 확인해 주세요." if held else ""


async def current(conn: db.Connection, user_id: int) -> list[db.Row]:
    """켜 둔 것과, 마지막으로 꺼지거나 멈춘 것 하나. 사라진 까닭을 화면이 보여 줄 수 있어야 한다(FE-RUN-10)."""
    return await db.many(
        conn,
        "(SELECT * FROM live_runs WHERE user_id = %s AND state = 'on')"
        " UNION ALL (SELECT * FROM live_runs WHERE user_id = %s AND state <> 'on' ORDER BY ended_t DESC LIMIT 1)",
        (user_id, user_id),
    )


async def past(conn: db.Connection, user_id: int, limit: int = 100) -> list[db.Row]:
    return await db.many(conn, "SELECT * FROM live_runs WHERE user_id = %s ORDER BY started_t DESC LIMIT %s", (user_id, limit))


async def waiting_orders(conn: db.Connection, live_ids: list[str]) -> dict[str, list[db.Row]]:
    found: dict[str, list[db.Row]] = {live_id: [] for live_id in live_ids}
    rows = await db.many(
        conn, "SELECT * FROM orders WHERE live_id = ANY(%s) AND status IN ('armed', 'waiting', 'partial') ORDER BY id", (live_ids,)
    )
    for row in rows:
        found[row["live_id"]].append(row)
    return found


def rates(request: dict[str, Any]) -> tuple[Decimal, Decimal]:
    return Decimal(str(request["fee_pct"])), Decimal(str(request["tax_pct"]))


def _check_runnable(checked: dict[str, Any]) -> None:
    if not checked["ok"]:
        raise Refused(422, "bad_source", "코드에 틀린 곳이 있어서 켤 수 없으니 먼저 고쳐 주세요.", check=checked)
    if checked["kind"] != "trade":
        raise Refused(409, "chart_strategy", "차트 전략은 이 브라우저에서 도니, 차트에서 켜 주세요.")
    if reason := why_unsupported(checked, "live"):
        raise Refused(422, "unsupported", reason, check=checked)


async def _refuse_after_loss(conn: db.Connection, market: MarketClient, account: db.Row) -> None:
    """오늘 손실 한도에 닿았으면 켜자마자 다시 꺼지므로 켜지 않는다."""
    limit = (await constitution.read(conn, account["user_id"]))["limits"].get("daily_loss")
    snapshot = await accounts.load(conn, account)
    snapshot.quotes = await market.quotes(snapshot.codes)
    if limit is not None and snapshot.loss_today >= limit:
        raise Refused(
            409, "blocked", f"오늘 손실이 하루 손실 한도 {won(limit)}에 닿아서 다음 거래일부터 켤 수 있어요.", rule="daily_loss"
        )
