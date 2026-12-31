"""백테스트의 요청을 살피고 줄에 세운다. 돌리는 일은 app/backtest_worker.py가 한다.

줄은 PostgreSQL의 표다(틱큐 명세 8번). 사람마다 한 번에 하나만 돌고(FE-BT-21), 짧은 일과 긴 일의 줄이 따로다.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import psycopg

from app import config, db, events, strategies
from app.backtest.store import ResultStore
from app.clients.alchemy import AlchemyClient, why_unsupported
from app.codes import check_codes
from app.errors import Refused, bad_input, not_found
from shared import clock, market_calendar

EQUITY_SECONDS = {"1m": 60, "5m": 300, "30m": 1800}
_CASH_MAX = 1_000_000_000_000
_PERCENT_MAX = 10
_UNSAVED_NAME = "저장하지 않은 전략"


async def submit(database: db.Database, alchemy: AlchemyClient, user_id: int, request: dict[str, Any]) -> db.Row:
    request = _check_request(request)
    async with database.begin() as conn:
        name = _UNSAVED_NAME
        if request["strategy_id"] is not None:
            name = (await strategies.get(conn, user_id, request["strategy_id"]))["name"]
        await _refuse_if_busy(conn, user_id)
    checked = await alchemy.check(request["source"])
    _check_runnable(checked)
    try:
        async with database.begin() as conn:
            row = await db.one(
                conn,
                "INSERT INTO backtests (user_id, strategy_id, name, request, checked, lane, status, created)"
                " VALUES (%s, %s, %s, %s, %s, %s, 'waiting', %s) RETURNING *",
                (user_id, request["strategy_id"], name, db.json_value(request), db.json_value(checked), _lane(request), clock.now()),
            )
            assert row is not None
            await events.publish(conn, "backtest", user=user_id, id=row["id"])
            return row
    except psycopg.errors.UniqueViolation as error:
        raise _running() from error


async def list_all(conn: db.Connection, user_id: int, strategy_id: int | None) -> list[db.Row]:
    return await db.many(
        conn,
        "SELECT * FROM backtests WHERE user_id = %s AND (%s::bigint IS NULL OR strategy_id = %s) ORDER BY id DESC",
        (user_id, strategy_id, strategy_id),
    )


async def count(conn: db.Connection, user_id: int) -> int:
    return await db.value(conn, "SELECT count(*) FROM backtests WHERE user_id = %s", (user_id,))


async def get(conn: db.Connection, user_id: int, backtest_id: int) -> db.Row:
    row = await db.one(conn, "SELECT * FROM backtests WHERE id = %s AND user_id = %s", (backtest_id, user_id))
    if row is None:
        raise not_found("백테스트 결과를 찾지 못했어요. 다른 곳에서 지웠을 수 있어요.")
    return row


async def delete(database: db.Database, results: ResultStore, user_id: int, backtest_id: int) -> None:
    """도는 중이면 줄이 사라진 것을 실행 프로그램이 보고 멈춘다."""
    async with database.begin() as conn:
        await get(conn, user_id, backtest_id)
        row = await db.one(conn, "DELETE FROM backtests WHERE id = %s RETURNING *", (backtest_id,))
        if row is not None and row["status"] == "waiting":
            await tell_waiting(conn, row["lane"])
    if row is not None and row["result_file"]:
        results.delete(row["result_file"])


async def count_ahead(conn: db.Connection, row: db.Row) -> int | None:
    """같은 줄에서 앞에 기다리는 수. 기다리는 중이 아니면 None."""
    if row["status"] != "waiting":
        return None
    return await db.value(
        conn,
        "SELECT count(*) FROM backtests WHERE status = 'waiting' AND lane = %s AND (created, id) < (%s, %s)",
        (row["lane"], row["created"], row["id"]),
    )


async def tell_waiting(conn: db.Connection, lane: str) -> None:
    """앞에 있던 일이 빠지면 뒤에 선 사람들의 화면이 남은 수를 고치게 한다."""
    for row in await db.many(conn, "SELECT id, user_id FROM backtests WHERE status = 'waiting' AND lane = %s", (lane,)):
        await events.publish(conn, "backtest", user=row["user_id"], id=row["id"])


# --- 살피기 ---


def _check_request(request: dict[str, Any]) -> dict[str, Any]:
    first, last = _day(request["from"]), _day(request["to"])
    if first > last:
        raise bad_input("첫날이 마지막 날보다 늦으니 기간을 다시 골라 주세요.")
    if last > clock.today():
        raise bad_input("아직 오지 않은 날은 돌릴 수 없으니 기간을 다시 골라 주세요.")
    if not market_calendar.trading_days(first, last):
        raise bad_input("고른 기간에 장이 열린 날이 없으니 기간을 다시 골라 주세요.")
    if not 1 <= request["cash"] <= _CASH_MAX:
        raise bad_input(f"시작 금액은 1원부터 {_CASH_MAX:,}원 사이로 적어 주세요.")
    if not all(0 <= request[name] <= _PERCENT_MAX for name in ("fee_pct", "tax_pct")):
        raise bad_input(f"수수료와 세금은 0부터 {_PERCENT_MAX}% 사이로 적어 주세요.")
    if request["equity_interval"] not in EQUITY_SECONDS:
        raise bad_input(f"자산 곡선의 간격은 {', '.join(EQUITY_SECONDS)} 가운데 하나로 보내 주세요.")
    return request | {"codes": check_codes(request["codes"], most=config.BACKTEST_CODES, what="종목")}


def _day(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError as error:
        raise bad_input("날짜의 모양이 맞지 않으니 기간을 다시 골라 주세요.") from error


def _check_runnable(checked: dict[str, Any]) -> None:
    if not checked["ok"]:
        raise Refused(422, "bad_source", "코드에 틀린 곳이 있어서 돌릴 수 없으니 먼저 고쳐 주세요.", check=checked)
    if checked["kind"] != "trade":
        raise Refused(422, "chart_strategy", "차트 전략은 사고팔지 않아 백테스트할 것이 없으니 매매 전략을 골라 주세요.", check=checked)
    if reason := why_unsupported(checked, "backtest"):
        raise Refused(422, "unsupported", reason, check=checked)


async def _refuse_if_busy(conn: db.Connection, user_id: int) -> None:
    if await db.one(conn, "SELECT 1 FROM backtests WHERE user_id = %s AND status IN ('waiting', 'running')", (user_id,)):
        raise _running()
    if await count(conn, user_id) >= config.BACKTEST_KEEP:
        raise Refused(409, "full", f"결과는 {config.BACKTEST_KEEP}개까지 둘 수 있으니 쓰지 않는 결과를 지운 뒤 다시 돌려 주세요.")


def _running() -> Refused:
    return Refused(409, "running", "백테스트는 한 번에 하나만 돌릴 수 있으니 지금 도는 것이 끝난 뒤 다시 돌려 주세요.")


def _lane(request: dict[str, Any]) -> str:
    """종목 수 × 거래일이 걸리는 시간에 거의 비례한다."""
    days = len(market_calendar.trading_days(_day(request["from"]), _day(request["to"])))
    return "short" if days * len(request["codes"]) <= config.BACKTEST_SHORT_DAYS else "long"
