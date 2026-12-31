"""시험 날을 처음부터 다시 시작할 때, 앞서 켰을 때 남은 "지금보다 뒤"의 기록을 되돌린다. `./dev.sh up`이 부른다.

    python -m app.restart_day

`./dev.sh up`은 켤 때마다 시계를 시험 날 09:30으로 되돌리고 그날의 시세도 처음부터 다시 시작한다. 앞서 10:10까지 가며 낸 주문과 켜 둔 전략이
DB에 남아 있으면, 10:10이 다시 올 때까지 전략은 판단하지 않고 기다리는 주문은 체결되지 않는다.

기록을 지우므로 내 컴퓨터의 DB이고 시계를 시험 날로 옮긴 때에만 한다. 서버 한 대로 운영하면 운영의 DB도 "내 컴퓨터"라서 시계까지 본다.
"""

from __future__ import annotations

import asyncio
import math
import sys
from typing import Any

import psycopg

from app import accounts, db
from app.create_user import is_local
from shared import clock, settings

_WAIT_SECONDS = 5  # 방금 끈 프로그램의 연결이 닫힐 때까지는 기다린다
_ENDED = "시험 날을 처음부터 다시 시작해서 껐어요."

# 돈이나 켜 둔 전략에 지금보다 뒤의 일이 있는 사람. filled_t는 체결된 봉이 끝나는 때라 updated_t보다 늦을 수 있다.
# 계좌가 아니라 사람으로 찾는다. 증권사를 연결하면 한 전략의 주문이 두 계좌에 나뉜다.
_FIND_PEOPLE = """
SELECT user_id FROM orders WHERE GREATEST(updated_t, filled_t) > %(now)s
UNION SELECT user_id FROM live_runs WHERE GREATEST(started_t, judged_t, no_data_since, ended_t) > %(now)s
UNION SELECT user_id FROM accounts WHERE kind = 'real' AND GREATEST(created, connected_t) > %(now)s"""

# 지우지 않고 지금으로 당기는 시각. 목록은 모두 번호나 놓인 자리로 줄을 세우므로 차례는 그대로다.
_PULLED = {
    "users": ("created",),
    "signups": ("created",),
    "accounts": ("created", "reset_at"),
    "strategies": ("created", "updated"),
    "backtests": ("created", "started", "finished", "heartbeat"),
    "shared_strategies": ("created",),
    "posts": ("t",),
    "comments": ("t",),
    # 앞선 날에 낸 주문과 켠 전략은 기록으로 남는다
    "orders": ("updated_t",),
    "live_runs": ("judged_t", "ended_t"),
}


def main() -> int:
    url = settings.required("APP_DATABASE_URL")
    if not is_local(url):
        return _refuse("내 컴퓨터의 DB가 아니라서 되돌리지 않는다.")
    if settings.optional("MARKET_SOURCE") != "sample" or clock.offset_seconds() == 0:
        return _refuse("시계를 시험 날로 옮긴 때(MARKET_SOURCE=sample, CLOCK_OFFSET_SECONDS)가 아니라서 되돌리지 않는다.")
    try:
        done = asyncio.run(turn_back(url))
    except psycopg.errors.LockNotAvailable:
        return _refuse("app.trader나 app.server가 DB를 쓰고 있어서 되돌리지 않는다. 먼저 끄고 다시 한다.")
    if done:
        print(done)
    return 0


def _refuse(reason: str) -> int:
    print(reason, file=sys.stderr)
    return 1


async def turn_back(url: str, *, schema: str = "public") -> str:
    """무엇을 몇 개 되돌렸는지 한 줄로 준다. 되돌릴 것이 없으면 빈 글이다."""
    await db.apply_sql(url, schema=schema)
    database = db.Database(url, schema=schema, size=1)
    await database.open()
    try:
        async with database.begin() as conn:
            await conn.execute("SELECT set_config('lock_timeout', %s, true)", (f"{_WAIT_SECONDS}s",))
            # 도는 전략은 메모리에도 상태가 있어서, 전략 실행이 켜져 있으면 되돌린 것을 다시 덮어쓴다
            await conn.execute("SELECT pg_advisory_xact_lock(%s, hashtext(current_schema()))", (db.TRADER_LOCK,))
            # 초를 올린다. 내리면 여기서 적는 reset_at이 지금보다 뒤가 되어, 바로 또 돌릴 때 다시 되돌린다
            counts = await _turn_back(conn, math.ceil(clock.now()))
    finally:
        await database.close()
    told = [f"{what} {count}개" for what, count in counts.items() if count]
    return f"지금보다 뒤의 기록을 되돌렸다: {', '.join(told)}" if told else ""


async def _turn_back(conn: db.Connection, now: int) -> dict[str, int]:
    people = [row["user_id"] for row in await db.many(conn, _FIND_PEOPLE, {"now": now})]
    rows = await db.many(conn, "SELECT id, kind FROM accounts WHERE user_id = ANY(%s) ORDER BY id FOR UPDATE", (people,))
    mock, real = ([row["id"] for row in rows if row["kind"] == kind] for kind in ("mock", "real"))
    today = clock.to_kst(now).date()
    values: dict[str, Any] = {
        "now": now, "today": today, "begin": clock.day_start(today), "ended": _ENDED, "people": people, "mock": mock, "real": real,
    }  # fmt: skip

    async def change(query: str) -> int:
        return (await conn.execute(query, values)).rowcount

    counts = {
        "처음으로 돌린 모의 계좌": len(mock),
        "지운 주문": await change("DELETE FROM orders WHERE user_id = ANY(%(people)s) AND day >= %(today)s"),  # 체결도 함께 지워진다
        "지운 전략 실행": await change(
            "DELETE FROM live_runs WHERE user_id = ANY(%(people)s) AND (started_t >= %(begin)s OR account_id = ANY(%(real)s))"
        ),
        "끈 전략": await change(
            "UPDATE live_runs SET state = 'off', ended = %(ended)s, ended_t = %(now)s, no_data_since = NULL"
            " WHERE user_id = ANY(%(people)s) AND state = 'on'"
        ),
        # 증권사 계좌는 통째로 지운다. 처음의 잔고를 적어 두지 않아서 되돌릴 수 없다. 다시 연결하면 처음 연결한 것과 같다
        "지운 증권사 계좌": await change("DELETE FROM accounts WHERE id = ANY(%(real)s)"),
        "지운 막힌 주문": await change("DELETE FROM blocked_orders WHERE t > %(now)s"),
        "지운 알림": await change("DELETE FROM alerts WHERE t > %(now)s"),
        "시각을 당긴 기록": await _pull(change),
    }
    await change("UPDATE accounts SET active = true WHERE id = ANY(%(mock)s)")
    for account_id in mock:
        await accounts.start_over(conn, account_id)
    await change("DELETE FROM live_profits WHERE t > %(now)s OR (account_id = ANY(%(mock)s) AND t >= %(begin)s)")
    # 손실이 사라졌으니, 다시 한도에 닿으면 다시 알려야 한다
    await change("UPDATE constitutions SET loss_alerted = NULL WHERE user_id = ANY(%(people)s) AND loss_alerted >= %(today)s")

    # 사람의 기록이 아니라서 세지 않는다. 남기면 그때까지 로그인이 막히거나, 꺼진 프로그램이 도는 것처럼 보인다.
    # 큐를 읽은 자리(trader_state.value)는 옮긴 시계가 아니라 진짜 시각으로 적혀 있어서 그대로 맞다.
    await change("DELETE FROM attempts WHERE t > %(now)s")
    await change("DELETE FROM backtest_workers WHERE seen > %(now)s")
    await change("UPDATE trader_state SET t = %(now)s WHERE t > %(now)s")
    return counts


async def _pull(change: Any) -> int:
    # 로그인은 남은 기간을 그대로 두고 옮긴다
    count = await change("UPDATE sessions SET expires = expires - (created - %(now)s), created = %(now)s WHERE created > %(now)s")
    for table, columns in _PULLED.items():
        # LEAST는 비어 있는 시각까지 지금으로 채운다
        changes = ", ".join(f"{column} = CASE WHEN {column} > %(now)s THEN %(now)s ELSE {column} END" for column in columns)
        count += await change(f"UPDATE {table} SET {changes} WHERE GREATEST({', '.join(columns)}) > %(now)s")
    return count


if __name__ == "__main__":
    sys.exit(main())
