"""받은 체결을 Redis 큐(ticks:trade)에도 넣는다. DB 저장과는 따로 돈다.

새 구조(Stock_Studio 의 틱 큐 명세 1번)를 장중에 시험하려고 넣었다. 큐가 멈춰도 체결 저장은 그대로다.
큐로 보내지 못한 것은 메모리에 LIMIT 건까지만 두고, 넘으면 오래된 것부터 버린다. DB 에는 모두 남아 있다.
끄기: 환경 변수 TICK_QUEUE 를 off 로 한다.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from collections import deque
from datetime import datetime
from itertools import islice

log = logging.getLogger("queue")

ADDRESS = os.environ.get("TICK_QUEUE", "stock-redis:6379")
STREAM = "ticks:trade"
LIMIT = 200_000
BATCH = 2_000
SEND_SECONDS = 0.05
KEEP_SECONDS = 7_200  # 큐에는 2시간치만 둔다
MAX_ENTRIES = 8_000_000  # Redis 메모리 한도(2GB)를 넘지 않게
SIGNS = {"1": 1, "2": 1, "4": -1, "5": -1}  # 상한, 상승, 하한, 하락


def _int(value) -> int:
    return abs(int(value)) if value else 0


def command(*parts) -> bytes:
    out = [b"*%d\r\n" % len(parts)]
    for part in parts:
        data = part if isinstance(part, bytes) else str(part).encode()
        out.append(b"$%d\r\n%b\r\n" % (len(data), data))
    return b"".join(out)


class QueueOut:
    def __init__(self) -> None:
        self.waiting: deque[bytes] = deque(maxlen=LIMIT)
        self.sent = 0
        self.unreadable = 0

    def put(self, symbol: str, ts: datetime, recv: datetime, venue: str, side: str, body: dict, key_id: str) -> None:
        """체결마다 불린다. 어떤 값이 와도 예외를 내지 않는다. 여기서 난 오류로 수집이 멈추면 안 된다."""
        if ADDRESS == "off":
            return
        try:
            change = _int(body.get("change")) * SIGNS.get(str(body.get("sign") or ""), 0)
            self.waiting.append(command(
                "XADD", STREAM, "*", "v", 1, "symbol", symbol, "ts", int(ts.timestamp()), "recv_ts", int(recv.timestamp() * 1_000_000),
                "venue", venue, "price", _int(body.get("price")), "volume", _int(body.get("cvolume")), "side", side,
                "cum_volume", _int(body.get("volume")), "sell_n", _int(body.get("mdchecnt")), "buy_n", _int(body.get("mschecnt")),
                "sell_vol", _int(body.get("mdvolume")), "buy_vol", _int(body.get("msvolume")), "value", _int(body.get("value")),
                "change", change, "key_id", key_id,
            ))
        except Exception as e:  # noqa: BLE001
            self.unreadable += 1
            if self.unreadable <= 5:
                log.warning("큐에 넣을 모양으로 바꾸지 못함 (%s: %s)", type(e).__name__, e)

    async def run(self) -> None:
        """끝나지 않는다. 연결이 끊기면 1초 뒤 다시 붙는다."""
        failures = 0
        while ADDRESS != "off":
            started = time.monotonic()
            try:
                await self._stay()
            except Exception as e:  # noqa: BLE001 - 큐 때문에 수집이 멈추면 안 된다
                failures = 1 if time.monotonic() - started > 60 else failures + 1
                if failures == 1 or failures % 300 == 0:
                    log.warning("큐에 보내지 못함 (%s: %s). 체결 저장은 그대로이고, 다시 붙는 중 (%d건 기다림)", type(e).__name__, e, len(self.waiting))
            await asyncio.sleep(1)
        await asyncio.Event().wait()

    async def _stay(self) -> None:
        host, port = ADDRESS.rsplit(":", 1)
        reader, writer = await asyncio.wait_for(asyncio.open_connection(host, int(port)), 5)
        try:
            await self._ask(reader, writer, [command("PING")])
            log.info("큐에 연결됨 (%d건 기다림)", len(self.waiting))
            next_trim = 0.0
            while True:
                if time.monotonic() >= next_trim:
                    next_trim = time.monotonic() + 5
                    oldest = int((time.time() - KEEP_SECONDS) * 1000)
                    await self._ask(reader, writer, [command("XTRIM", STREAM, "MINID", "~", oldest), command("XTRIM", STREAM, "MAXLEN", "~", MAX_ENTRIES)])
                while self.waiting:
                    batch = list(islice(self.waiting, BATCH))
                    await self._ask(reader, writer, batch)
                    self.sent += len(batch)
                    for sent in batch:  # 기다리는 사이 넘쳐서 앞쪽이 이미 버려졌을 수 있다
                        if self.waiting and self.waiting[0] is sent:
                            self.waiting.popleft()
                await asyncio.sleep(SEND_SECONDS)
        finally:
            writer.close()

    async def _ask(self, reader, writer, commands: list[bytes]) -> list[bytes]:
        async def ask() -> list[bytes]:
            writer.write(b"".join(commands))
            await writer.drain()
            return [await _answer(reader) for _ in commands]

        answers = await asyncio.wait_for(ask(), 10)
        errors = [a for a in answers if a.startswith(b"-")]
        if errors:
            raise RuntimeError(errors[0].decode(errors="replace"))
        return answers


async def _answer(reader) -> bytes:
    line = await reader.readuntil(b"\r\n")
    if line[:1] == b"$" and line != b"$-1\r\n":
        return await reader.readexactly(int(line[1:]) + 2)
    return line.rstrip()


async def check() -> None:
    """큐에 붙는지만 본다. 체결은 넣지 않는다."""
    host, port = ADDRESS.rsplit(":", 1)
    reader, writer = await asyncio.wait_for(asyncio.open_connection(host, int(port)), 5)
    out = QueueOut()
    print("큐 확인:", (await out._ask(reader, writer, [command("PING")]))[0].decode(), "/ 들어 있는 체결", (await out._ask(reader, writer, [command("XLEN", STREAM)]))[0].decode().lstrip(":"), "건")
    writer.close()


if __name__ == "__main__":
    asyncio.run(check())
