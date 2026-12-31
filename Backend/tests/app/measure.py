"""전략 여럿을 켜 두고 백테스트 여럿을 함께 눌러, 봉이 끝난 때부터 주문까지와 백테스트를 기다린 시간을 잰다(틱큐 명세 4번 "미리 시험하기").
시험이 아니라 사람이 돌리는 도구다.

    CLOCK_OFFSET_SECONDS=$(cat var/run/clock_offset) python -m tests.app.measure --strategies 100 --backtests 10 --minutes 3

./dev.sh up으로 켠 서비스에 회원을 새로 만들어 쓰고, 끝나면 그 회원이 만든 것과 함께 지운다. 내 컴퓨터의 DB가 아니면 돌리지 않는다.
켜 둔 전략은 사람마다 하나라서 전략 수만큼 회원을 만든다. 시세 서버와 화면은 tests/market_data/measure.py로 함께 잰다.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import math
import secrets
import subprocess
import sys
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from app import db, members
from app.create_user import is_local
from app.mailer import Mailer
from shared import clock, settings

_MAIL = "measure-{}@example.com"
_AT_ONCE = 8
# 켜 둘 전략. 오르면 한 주 사고 내리면 모두 판다. 봉마다 주문이 나와야 늦어진 시간을 잴 수 있다.
_BUSY = """guard { stop_loss = 5% }

on candle(1m) {
    average = sma(close, 20)
    if close > close[1] { buy(1주) }
    if close < close[1] or crosses_below(close, average) { sell(position.shares) }
}
"""
# 백테스트할 전략. 위의 것으로 한 해를 돌리면 사고판 것이 너무 많아 결과를 담지 못한다.
_CALM = """guard { stop_loss = 3% }

on candle(5m) {
    fast = sma(close, 5)
    slow = sma(close, 20)
    if crosses_above(fast, slow) { buy(10주) }
    if crosses_below(fast, slow) { sell(position.shares) }
}
"""


@dataclass
class Member:
    id: int
    http: httpx.AsyncClient

    async def send(self, method: str, path: str, body: Any = None) -> Any:
        answer = await self.http.request(method, path, json=body)
        if answer.is_error:
            raise RuntimeError(f"{method} {path}: {answer.status_code} {answer.text[:300]}")
        return answer.json() if answer.content else None


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--server", default="http://127.0.0.1:18200")
    parser.add_argument("--market", default="http://127.0.0.1:18100")
    parser.add_argument("--strategies", type=int, default=100)
    parser.add_argument("--stocks", type=int, default=10, help="전략 하나가 보는 종목 수")
    parser.add_argument("--backtests", type=int, default=10)
    parser.add_argument("--days", type=int, default=60, help="백테스트 하나의 거래일 수")
    parser.add_argument("--minutes", type=float, default=3)
    options = parser.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # 파일로 받아도 재는 동안 볼 수 있게
    url = settings.required("APP_DATABASE_URL")
    if not is_local(url):
        print("내 컴퓨터의 DB가 아니라서 돌리지 않는다.", file=sys.stderr)
        return 1

    database = db.Database(url, size=4)
    await database.open()
    try:
        async with httpx.AsyncClient(base_url=options.market, timeout=30) as market:
            codes = [row["code"] for row in (await market.get("/api/ranking", params={"by": "value", "limit": 1_000})).json()["rows"]]
            days = [row["day"] for row in (await market.get("/api/market/days")).json()["days"] if row["ready"]]
        async with joined(database, options.server, max(options.strategies, options.backtests)) as people:
            await _measure(database, people, codes, days, options)
    finally:
        await database.close()
    return 0


async def _measure(database: db.Database, people: list[Member], codes: list[str], days: list[str], options: argparse.Namespace) -> None:
    traders, testers = people[: options.strategies], people[: options.backtests]

    async def turn_on(number: int, member: Member) -> None:
        strategy = await member.send("POST", "/api/strategies", {"name": "재는 전략", "source": _BUSY})
        chosen = [codes[(number + k) % len(codes)] for k in range(min(options.stocks, len(codes)))]
        await member.send("POST", "/api/live", {"strategy_id": strategy["id"], "source": _BUSY, "codes": chosen, "fee_pct": 0.015, "tax_pct": 0.2})

    begin = clock.now()
    await gather([turn_on(number, member) for number, member in enumerate(traders)])
    print(f"{len(traders)} strategies x {min(options.stocks, len(codes))} stocks turned on in {clock.now() - begin:.1f}s")
    while await _count_unjudged(database, traders):
        await asyncio.sleep(1)
    print(f"every strategy judged its first bar after {clock.now() - begin:.1f}s")

    start = clock.now()
    used = asyncio.create_task(_watch_programs(options.minutes * 60))
    request = {"source": _CALM, "codes": codes[:20], "from": days[-options.days :][0], "to": days[-1], "cash": 10_000_000, "fee_pct": 0.015, "tax_pct": 0.2}
    await gather([member.send("POST", "/api/backtests", request) for member in testers])
    await asyncio.sleep(options.minutes * 60)
    await _print_orders(database, traders, start)
    await _print_backtests(database, testers)
    for line in await used:
        print(line)


async def _count_unjudged(database: db.Database, people: Sequence[Member]) -> int:
    async with database.begin() as conn:
        return await db.value(
            conn, "SELECT count(*) FROM live_runs WHERE user_id = ANY(%s) AND state = 'on' AND judged_t IS NULL", ([one.id for one in people],)
        )


async def _print_orders(database: db.Database, people: Sequence[Member], start: float) -> None:
    ids = [one.id for one in people]
    async with database.begin() as conn:
        rows = await db.many(
            conn, "SELECT ordered_t - judged_t AS late, filled_t - ordered_t AS filled FROM orders WHERE user_id = ANY(%s) AND judged_t > %s", (ids, start)
        )
        states = await db.many(conn, "SELECT state, judged_t, ended FROM live_runs WHERE user_id = ANY(%s)", (ids,))
        blocked = await db.value(conn, "SELECT count(*) FROM blocked_orders WHERE user_id = ANY(%s)", (ids,))
    print(f"orders: {len(rows):,} sent, {blocked:,} stopped by the constitution")
    print("  from the end of the bar to the order: " + describe([row["late"] for row in rows]))
    print("  from the order to its fill: " + describe([row["filled"] for row in rows if row["filled"] is not None]))
    last = max((row["judged_t"] for row in states), default=0)
    print(f"strategies: {sum(row['state'] == 'on' for row in states)} on, {sum(row['judged_t'] == last for row in states)} have judged the last bar")
    for reason in {row["ended"] for row in states if row["ended"]}:
        print(f"  stopped: {reason}")


async def _print_backtests(database: db.Database, people: Sequence[Member]) -> None:
    async with database.begin() as conn:
        rows = await db.many(conn, "SELECT status, error, created, started, finished FROM backtests WHERE user_id = ANY(%s)", ([one.id for one in people],))
    done = [row for row in rows if row["status"] == "done"]
    print(f"backtests: {len(done)} of {len(rows)} done")
    print("  waited in the line: " + describe([row["started"] - row["created"] for row in done]))
    print("  ran: " + describe([row["finished"] - row["started"] for row in done]))
    print("  from the click to the result: " + describe([row["finished"] - row["created"] for row in done]))
    for error in {row["error"] for row in rows if row["error"]}:
        print(f"  failed: {error}")


# ---------------------------------------------------------------------------
# 도우미
# ---------------------------------------------------------------------------


async def gather(work: Sequence[Any]) -> list[Any]:
    """한 번에 몇 개씩만 한다. 사람 100명이 같은 순간에 누르지는 않는다."""
    room = asyncio.Semaphore(_AT_ONCE)

    async def one(task: Any) -> Any:
        async with room:
            return await task

    return await asyncio.gather(*(one(task) for task in work))


@contextlib.asynccontextmanager
async def joined(database: db.Database, server: str, count: int) -> AsyncIterator[list[Member]]:
    """로그인한 회원 여럿. 끝나면 켠 전략을 끄고, 만든 것과 함께 지운다."""
    people = members.Members(database, Mailer(), secret=settings.required("SESSION_SECRET"), public_url="")
    password = secrets.token_urlsafe(16)

    async def join(number: int) -> Member:
        mail = _MAIL.format(number)
        row = await people.create_confirmed(mail, password, f"재는사람{number}")
        http = httpx.AsyncClient(base_url=server, headers={"X-Requested-With": "stock-studio"}, timeout=30)
        await Member(row["id"], http).send("POST", "/api/auth/login", {"email": mail, "password": password})
        return Member(row["id"], http)

    await _remove(database)
    found: list[Member] = []
    try:
        found += await gather([join(number) for number in range(count)])
        yield found
    finally:
        await gather([_clean(member) for member in found])
        await _remove(database)


async def _clean(member: Member) -> None:
    """켠 전략을 끄고, 결과 파일까지 지워지게 백테스트를 하나씩 지운다."""
    for live in (await member.send("GET", "/api/live"))["strategies"]:
        if live["ended"] is None:
            await member.send("DELETE", f"/api/live/{live['id']}")
    for backtest in (await member.send("GET", "/api/backtests"))["backtests"]:
        await member.send("DELETE", f"/api/backtests/{backtest['id']}")
    await member.http.aclose()


async def _remove(database: db.Database) -> None:
    async with database.begin() as conn:
        await conn.execute("DELETE FROM users WHERE email LIKE %s", (_MAIL.format("%"),))


async def _watch_programs(seconds: float) -> list[str]:
    """2초마다 프로그램이 쓰는 CPU와 메모리를 보고, 평균과 가장 큰 값을 적는다. 100%는 코어 하나다."""
    seen: dict[str, list[tuple[float, float]]] = {}
    end = clock.now() + seconds
    while clock.now() < end:
        found: dict[str, tuple[float, float]] = {}
        listing = await asyncio.to_thread(subprocess.run, ["ps", "-axo", "pcpu=,rss=,command="], capture_output=True, text=True, check=True)
        for line in listing.stdout.splitlines():
            cpu, memory, command = line.split(None, 2)
            name = _name_of(command)
            if name:
                before = found.get(name, (0.0, 0.0))
                found[name] = before[0] + float(cpu), before[1] + int(memory) / 1_000
        for name, value in found.items():
            seen.setdefault(name, []).append(value)
        await asyncio.sleep(2)
    return [
        f"{name}: cpu {sum(cpu for cpu, _ in values) / len(values):.0f}% on average, {max(cpu for cpu, _ in values):.0f}% at most,"
        f" memory {max(memory for _, memory in values):,.0f}MB at most"
        for name, values in sorted(seen.items())
    ]


def _name_of(command: str) -> str | None:
    if "/alchemy" in command.split(" ")[0]:
        return "vm (live)" if "--stream" in command else "vm (backtest)"
    for name in ("app.trader", "app.server", "app.backtest_worker", "market_data.server", "market_data.collector", "market_data.db_writer"):
        if name in command:
            return name
    return None


def describe(values: Sequence[float]) -> str:
    if not values:
        return "none"
    ordered = sorted(values)
    parts = ", ".join(f"{name} {ordered[math.ceil(len(ordered) * part) - 1]:.2f}s" for name, part in (("50%", 0.5), ("95%", 0.95), ("most", 1.0)))
    return f"{parts} ({len(ordered):,})"


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
