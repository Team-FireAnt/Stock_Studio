"""가짜 LS가 보낸 체결이 화면까지 가는 데 걸린 시간과 프로그램이 쓴 CPU를 잰다. 시험이 아니라 사람이 돌리는 도구다.

    python -m tests.market_data.measure --seconds 60 --screens 2 --pid server=1234 --pid collector=1235

가짜 LS, 수집기, 시세 서버가 이미 켜져 있어야 한다. 화면마다 종목 20개(또는 --codes개)의 틱을 받는다.
한 컴퓨터에서 재므로 보낸 때와 받은 때를 같은 시계로 읽는다. 인터넷을 지나는 시간은 들어 있지 않다.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import subprocess
import time
from collections import Counter, defaultdict
from collections.abc import Iterable

import httpx
from websockets.asyncio.client import connect


async def watch(address: str, codes: list[str], until: float) -> tuple[list[tuple[str, int, float]], list[str]]:
    """화면 하나가 받은 (종목, 누적 거래량, 받은 때)와, 몰려서 `snapshot`으로 바뀌어 온 종목."""
    arrived: list[tuple[str, int, float]] = []
    skipped: list[str] = []
    async with connect(f"ws://{address}/ws/market", max_size=None, compression=None) as socket:
        await socket.send(json.dumps({"type": "watch", "ticks": codes, "quotes": codes, "orderbook": codes[:1]}))
        started = set()
        while (left := until - time.time()) > 0:
            try:
                text = await asyncio.wait_for(socket.recv(), left)
            except TimeoutError:
                break
            now = time.time()
            message = json.loads(text)
            if message["type"] == "ticks":
                arrived += [(row[0], row[4], now) for row in message["rows"]]
            elif message["type"] == "snapshot":
                if message["code"] in started:
                    skipped.append(message["code"])
                started.add(message["code"])
    return arrived, skipped


def count_wrong(arrived: list[tuple[str, int, float]], skipped: list[str], sent: Iterable[tuple[str, int]]) -> tuple[int, int]:
    """한 화면이 처음 받은 체결과 마지막에 받은 체결 사이에서 (빠진 수, 두 번 온 수). `snapshot`으로 바뀐 종목은 뺀다."""
    got: dict[str, list[int]] = defaultdict(list)
    for code, cum, _ in arrived:
        if code not in skipped:
            got[code].append(cum)
    asked = Counter(code for code, cum in sent if code in got and min(got[code]) <= cum <= max(got[code]))
    return sum(asked[code] - len(set(cums)) for code, cums in got.items()), sum(len(cums) - len(set(cums)) for cums in got.values())


def used(pids: dict[str, int]) -> dict[str, tuple[float, float]]:
    """프로그램마다 (지금까지 쓴 CPU 초, 메모리 MB)."""
    found = {}
    for name, pid in pids.items():
        times, memory = subprocess.run(["ps", "-o", "time=,rss=", "-p", str(pid)], capture_output=True, text=True, check=True).stdout.split()
        seconds = 0.0
        for part in times.replace("-", ":").split(":"):
            seconds = seconds * 60 + float(part)
        found[name] = seconds, int(memory) / 1_000
    return found


def share(values: list[float], part: float) -> float:
    return values[math.ceil(len(values) * part) - 1]


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ls", default="http://127.0.0.1:18090")
    parser.add_argument("--server", default="127.0.0.1:18100")
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--screens", type=int, default=2)
    parser.add_argument("--codes", type=int, default=20, help="화면 하나가 보는 종목 수")
    parser.add_argument("--pid", action="append", default=[], metavar="이름=번호")
    options = parser.parse_args()
    pids = {name: int(number) for name, number in (item.split("=") for item in options.pid)}

    async with httpx.AsyncClient(timeout=30) as http:
        codes = [row["code"] for row in (await http.get(f"http://{options.server}/api/ranking", params={"by": "value", "limit": 3_000})).json()["rows"]]
        before, begin = used(pids), time.time()
        until = begin + options.seconds
        size = min(options.codes, len(codes))
        chosen = [[codes[(i * size + k) % len(codes)] for k in range(size)] for i in range(options.screens)]
        screens = await asyncio.gather(*(watch(options.server, mine, until) for mine in chosen))
        after, wall = used(pids), time.time() - begin
        sent = {(code, cum): moment for code in codes for cum, moment in (await http.get(f"{options.ls}/control/sent", params={"code": code})).json()["sent"]}

    arrived = [row for rows, _ in screens for row in rows]
    snapshots = sum(len(skipped) for _, skipped in screens)
    wrong = [count_wrong(rows, skipped, sent) for rows, skipped in screens]
    delays = sorted(moment - sent[code, cum] for code, cum, moment in arrived if (code, cum) in sent)
    in_time = sum(begin <= moment < until for moment in sent.values())
    print(f"{len(codes)} stocks, {options.screens} screens x {size} stocks, {wall:.0f} seconds")
    print(f"trades: {in_time:,} sent ({in_time / wall:,.0f} a second), {len(arrived):,} received by screens, {snapshots} snapshots because of bursts")
    print(f"  {sum(missing for missing, _ in wrong)} missing, {sum(twice for _, twice in wrong)} received twice")
    if delays:
        print("delay from the fake LS to a screen: " + ", ".join(f"{name} {share(delays, part) * 1000:.0f}ms" for name, part in (("50%", 0.5), ("95%", 0.95), ("99%", 0.99), ("most", 1.0))))
    for name in pids:
        print(f"{name}: cpu {(after[name][0] - before[name][0]) / wall * 100:.1f}% of one core, memory {after[name][1]:.0f}MB")


if __name__ == "__main__":
    asyncio.run(main())
