"""줄에서 일을 꺼내고, 살아 있다고 알리고, 끝을 적는다. 실행 프로그램(app/backtest_worker.py)만 쓴다.

실행 프로그램이 여럿이어도 한 일은 하나만 가져간다. 가져간 프로그램이 죽으면 다른 프로그램이 이어받는다.
"""

from __future__ import annotations

from typing import Any

from app import alerts, config, db, events
from app.backtest.queue import tell_waiting
from shared import clock

_CLAIM_LOCK = 7_310_002  # 꺼내기는 한 번에 하나만 한다. 도는 긴 일의 수를 세고 고르는 사이에 바뀌면 안 된다
_LONG_WAIT_SECONDS = 60  # 긴 일은 자기보다 이만큼 늦게 온 짧은 일까지만 먼저 보낸다
_TRIES = 2
_LOST = "돌리던 프로그램이 두 번 멈춰서 끝내지 못했어요. 종목이나 기간을 줄여 다시 돌려 주세요."


async def say_alive(database: db.Database, worker: str) -> None:
    async with database.begin() as conn:
        await conn.execute(
            "INSERT INTO backtest_workers (id, seen) VALUES (%s, %s) ON CONFLICT (id) DO UPDATE SET seen = excluded.seen",
            (worker, clock.now()),
        )


async def say_goodbye(database: db.Database, worker: str) -> None:
    async with database.begin() as conn:
        await conn.execute("DELETE FROM backtest_workers WHERE id = %s", (worker,))


async def claim(database: db.Database, worker: str) -> db.Row | None:
    """다음에 돌릴 일. 없으면 None."""
    async with database.begin() as conn:
        silent = clock.now() - config.BACKTEST_SILENT_SECONDS
        if not await db.value(
            conn, "SELECT EXISTS (SELECT 1 FROM backtests WHERE status = 'waiting' OR (status = 'running' AND heartbeat < %s))", (silent,)
        ):
            return None
        await conn.execute("SELECT pg_advisory_xact_lock(%s)", (_CLAIM_LOCK,))
        await _take_back_silent(conn, silent)
        job = await db.one(
            conn,
            "UPDATE backtests SET status = 'running', worker = %(worker)s, heartbeat = %(now)s, started = %(now)s, progress = 0,"
            " attempts = attempts + 1 WHERE id = ("
            "  SELECT id FROM backtests WHERE status = 'waiting' AND (lane = 'short' OR %(long)s)"
            "  ORDER BY created + CASE lane WHEN 'long' THEN %(wait)s ELSE 0 END, id LIMIT 1 FOR UPDATE SKIP LOCKED"
            ") RETURNING *",
            {"worker": worker, "now": clock.now(), "long": await _has_room_for_long(conn, silent), "wait": _LONG_WAIT_SECONDS},
        )
        if job is not None:
            await events.publish(conn, "backtest", user=job["user_id"], id=job["id"])
            await tell_waiting(conn, job["lane"])
        return job


async def _has_room_for_long(conn: db.Connection, silent: float) -> bool:
    """긴 일은 한 자리를 비워 두고 쓴다. 그래야 짧은 일이 긴 일에 막히지 않는다."""
    workers = await db.value(conn, "SELECT count(*) FROM backtest_workers WHERE seen >= %s", (silent,))
    running = await db.value(conn, "SELECT count(*) FROM backtests WHERE status = 'running' AND lane = 'long'")
    return running < max(1, workers - 1)


async def _take_back_silent(conn: db.Connection, silent: float) -> None:
    """소식이 끊긴 프로그램의 일을 줄로 되돌린다. 두 번째에도 끊기면 그 일이 프로그램을 멈추게 하는 것으로 본다."""
    await conn.execute("DELETE FROM backtest_workers WHERE seen < %s", (silent,))
    for job in await db.many(conn, "SELECT * FROM backtests WHERE status = 'running' AND heartbeat < %s FOR UPDATE SKIP LOCKED", (silent,)):
        if job["attempts"] < _TRIES:
            await conn.execute("UPDATE backtests SET status = 'waiting', worker = NULL, progress = 0 WHERE id = %s", (job["id"],))
            await events.publish(conn, "backtest", user=job["user_id"], id=job["id"])
        else:
            await _end(conn, job, "failed", error=_LOST)


async def keep(database: db.Database, job: db.Row, progress: float) -> bool:
    """어디까지 했는지 적는다. 사용자가 지웠거나 다른 프로그램이 가져갔으면 False."""
    async with database.begin() as conn:
        kept = await db.one(
            conn,
            "UPDATE backtests SET progress = %s, heartbeat = %s WHERE id = %s AND worker = %s AND attempts = %s AND status = 'running' RETURNING id",
            (progress, clock.now(), job["id"], job["worker"], job["attempts"]),
        )
        if kept is not None:
            await events.publish(conn, "backtest", user=job["user_id"], id=job["id"])
        return kept is not None


async def finish(database: db.Database, job: db.Row, summary: dict[str, Any], result_file: str) -> bool:
    async with database.begin() as conn:
        return await _end(conn, job, "done", summary=summary, result_file=result_file)


async def fail(database: db.Database, job: db.Row, error: str) -> bool:
    async with database.begin() as conn:
        return await _end(conn, job, "failed", error=error)


async def give_back(database: db.Database, job: db.Row) -> None:
    """실행 프로그램을 끌 때 하던 일을 줄로 되돌린다. 이 일의 잘못이 아니므로 횟수를 세지 않는다."""
    async with database.begin() as conn:
        given = await db.one(
            conn,
            "UPDATE backtests SET status = 'waiting', worker = NULL, progress = 0, attempts = attempts - 1"
            " WHERE id = %s AND worker = %s AND attempts = %s AND status = 'running' RETURNING id",
            (job["id"], job["worker"], job["attempts"]),
        )
        if given is not None:
            await events.publish(conn, "backtest", user=job["user_id"], id=job["id"])


async def _end(
    conn: db.Connection, job: db.Row, status: str, *, error: str | None = None, summary: dict[str, Any] | None = None, result_file: str | None = None
) -> bool:
    """끝을 적고 알린다. 그사이 지워졌거나 남이 가져갔으면 False."""
    ended = await db.one(
        conn,
        "UPDATE backtests SET status = %s, error = %s, summary = %s, result_file = %s, finished = %s"
        " WHERE id = %s AND worker = %s AND attempts = %s AND status = 'running' RETURNING id",
        (status, error, None if summary is None else db.json_value(summary), result_file, clock.now(), job["id"], job["worker"], job["attempts"]),
    )
    if ended is None:
        return False
    title = f"{job['name']} 백테스트가 끝났어요" if status == "done" else f"{job['name']} 백테스트를 끝내지 못했어요"
    await alerts.add(conn, job["user_id"], "backtest", title, error or "결과를 열어 볼 수 있어요.", link=f"/backtests/{job['id']}")
    await events.publish(conn, "backtest", user=job["user_id"], id=job["id"])
    return True
