"""증권사 계좌를 연결하고 끊는다(FE-ACCT-02~06). 끊으면 모의 계좌로 돌아간다. 모의 계좌를 처음으로 돌린다(FE-MY-01)."""

from __future__ import annotations

from collections.abc import Mapping

from app import accounts, alerts, db, events, orders
from app.brokers import Broker, Opening, read_values
from app.brokers.keys import KeyBox
from app.errors import Refused, bad_input
from app.money import Lot
from shared import clock


async def connect(
    database: db.Database, brokers: Mapping[str, Broker], keys: KeyBox, user_id: int, broker_id: str, values: Mapping[str, str], confirmed: bool
) -> db.Row:
    broker = brokers.get(broker_id)
    if broker is None:
        raise bad_input("연결할 증권사를 골라 주세요.")
    if not broker.available:
        await broker.open({})  # 까닭을 담아 거절한다. 넣은 값은 넘기지 않는다
    if not confirmed:
        raise Refused(422, "needs_confirm", "연결하면 켜 둔 전략의 주문도 이 계좌로 나가니, 확인을 누른 뒤 연결해 주세요.")
    checked = read_values(broker, values)
    async with database.begin() as conn:
        if (await accounts.active(conn, user_id))["kind"] == "real":
            raise Refused(409, "already_connected", "이미 연결한 계좌가 있으니 먼저 끊은 뒤 다시 연결해 주세요.")
    opening = await broker.open(checked)
    async with database.begin() as conn:
        mock = await accounts.lock_active(conn, user_id)
        if mock["kind"] == "real":
            raise Refused(409, "already_connected", "이미 연결한 계좌가 있으니 먼저 끊은 뒤 다시 연결해 주세요.")
        real = await _open_real(conn, user_id, broker.id, opening)
        await conn.execute(
            "INSERT INTO broker_keys (account_id, sealed, saved) VALUES (%s, %s, %s)"
            " ON CONFLICT (account_id) DO UPDATE SET sealed = EXCLUDED.sealed, saved = EXCLUDED.saved",
            (real["id"], keys.seal(checked, user_id=user_id, broker=broker.id), clock.now()),
        )
        row = await _switch(conn, mock, real["id"], connected_t=clock.now())
        await alerts.add(
            conn, user_id, "account", f"{broker.name} 계좌를 연결했어요", "이제 주문과 켜 둔 전략의 주문이 이 계좌로 나가요.", link="/my"
        )
        return row


async def disconnect(database: db.Database, user_id: int) -> db.Row:
    async with database.begin() as conn:
        real = await accounts.lock_active(conn, user_id)
        if real["kind"] == "mock":
            return real
        mock_id = await db.value(conn, "SELECT id FROM accounts WHERE user_id = %s AND kind = 'mock'", (user_id,))
        await accounts.lock(conn, mock_id)
        await _cancel_all(conn, real["id"], "계좌 연결을 끊어서 취소했어요.")
        await conn.execute("DELETE FROM broker_keys WHERE account_id = %s", (real["id"],))
        row = await _switch(conn, real, mock_id, connected_t=None)
        await alerts.add(conn, user_id, "account", "계좌 연결을 끊었어요", "넣었던 키는 지웠고, 이제 모의 계좌로 주문해요.", link="/my")
        return row


async def reset_mock(database: db.Database, user_id: int) -> None:
    """모의 계좌를 시작 금액만 있는 처음으로 돌린다. 지난 주문의 기록은 남긴다."""
    async with database.begin() as conn:
        account = await accounts.lock_active(conn, user_id)
        if account["kind"] != "mock":
            raise Refused(409, "not_mock", "실제 계좌는 처음으로 돌릴 수 없으니, 모의 계좌로 바꾼 뒤 다시 해 주세요.")
        if await db.one(conn, "SELECT 1 FROM live_runs WHERE user_id = %s AND state = 'on'", (user_id,)):
            raise Refused(409, "in_use", "켜 둔 매매 전략이 있어서 돌릴 수 없으니 먼저 전략을 꺼 주세요.")
        await _cancel_all(conn, account["id"], "계좌를 처음으로 돌려서 취소했어요.")
        await accounts.start_over(conn, account["id"])
        await events.publish(conn, "account", user=user_id)


async def _cancel_all(conn: db.Connection, account_id: int, reason: str) -> None:
    rows = await db.many(conn, "SELECT * FROM orders WHERE account_id = %s AND status IN ('armed', 'waiting', 'partial')", (account_id,))
    for row in rows:
        await orders.close(conn, row, "cancelled", reason)


async def _open_real(conn: db.Connection, user_id: int, broker: str, opening: Opening) -> db.Row:
    """처음 연결하면 그때의 잔고로 계좌를 만든다. 다시 연결하면 앞에 쓰던 것을 이어 쓴다."""
    row = await db.one(conn, "SELECT * FROM accounts WHERE user_id = %s AND kind = 'real' AND broker = %s FOR UPDATE", (user_id, broker))
    if row is not None:
        return row
    now = clock.now()
    row = await db.one(
        conn,
        "INSERT INTO accounts (user_id, kind, broker, active, start_cash, cash, created, reset_at)"
        " VALUES (%s, 'real', %s, false, NULL, %s, %s, %s) RETURNING *",
        (user_id, broker, opening.cash, now, now),
    )
    assert row is not None
    for held in opening.holdings:
        await accounts.save_lot(conn, row["id"], held.code, Lot(held.shares, held.cost, 0, now))
    return row


async def _switch(conn: db.Connection, old: db.Row, new_id: int, *, connected_t: float | None) -> db.Row:
    """주문이 나갈 계좌를 바꾼다. 켜 둔 전략도 새 계좌로 옮긴다(FE-ACCT-06).

    전략의 보유는 계좌마다 따로다. `epoch`가 바뀌면 전략 실행이 새 계좌의 보유로 VM을 다시 시작한다.
    """
    await conn.execute("UPDATE accounts SET active = false, connected_t = NULL WHERE id = %s", (old["id"],))
    row = await db.one(conn, "UPDATE accounts SET active = true, connected_t = %s WHERE id = %s RETURNING *", (connected_t, new_id))
    assert row is not None
    runs = await db.many(
        conn,
        "UPDATE live_runs SET account_id = %s, epoch = epoch + 1, conditions = '[]' WHERE user_id = %s AND state = 'on' RETURNING id",
        (new_id, old["user_id"]),
    )
    for run in runs:
        await orders.close_live(conn, run["id"], "주문이 나가는 계좌를 바꿔서 취소했어요.")
        await events.publish(conn, "live", user=old["user_id"], id=run["id"])
    await events.publish(conn, "account", user=old["user_id"])
    return row
