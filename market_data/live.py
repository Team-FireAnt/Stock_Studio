"""장이 열려 있는 동안 1분봉을 화면에 보낸다.

끝난 봉(candle): 1분이 끝날 때마다 서버에 쌓인 체결로 오늘의 봉을 다시 만들고, 지난번과 달라진 봉만 보낸다.
그래서 체결이 늦게 오거나 나중에 채워지면 고쳐진 봉도 저절로 나간다.
움직이는 봉(forming): 아직 끝나지 않은 봉이다. 1초마다 이번 1분의 체결만 읽고, 달라졌으면 보낸다.
빠르게 보여 주려는 값이라 조금 틀릴 수 있고, 끝난 봉이 오면 그것으로 바뀐다.
데이터베이스를 읽는 횟수는 보는 사람 수와 상관없다.
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ValidationError

from messages import Codes, to_error_message

logger = logging.getLogger("uvicorn.error")

SEOUL = timezone(timedelta(hours=9))
# candles.py가 봉이 끝나고 5초 뒤부터 봉을 준다. 딱 5초에 읽으면 한 번 놓칠 수 있어 조금 더 기다린다.
READ_DELAY = timedelta(seconds=5.5)
FORMING_INTERVAL = 1.0  # 초
READ_FAILED = {"type": "error", "message": "봉을 읽지 못했습니다. 서버 로그를 보세요."}


class Watch(BaseModel):
    type: Literal["watch"]
    codes: Codes


def next_read_time(now: datetime) -> datetime:
    this_minute = now.replace(second=0, microsecond=0) + READ_DELAY
    return this_minute if this_minute > now else this_minute + timedelta(minutes=1)


class Live:
    """오늘의 봉을 기억해 두고, 보는 사람마다 있는 우편함(Queue)에 새 봉과 고쳐진 봉을 넣는다."""

    def __init__(self, load: Callable[[date, list[str]], list[dict]],
                 load_forming: Callable[[datetime, list[str]], list[dict]],
                 now: Callable[[], datetime] = lambda: datetime.now(SEOUL)):
        self.load = load
        self.load_forming = load_forming
        self.now = now
        self.day: date | None = None
        self.candles: dict[str, dict[str, dict]] = {}  # 종목 코드 -> 봉이 시작한 시각 -> 봉
        self.forming: dict[tuple[str, str], dict] = {}  # (종목 코드, 봉이 시작한 시각) -> 마지막으로 보낸 움직이는 봉
        self.viewers: dict[asyncio.Queue, set[str]] = {}
        self.lock = asyncio.Lock()  # 읽는 도중에 들어온 사람이 봉을 놓치지 않게 한다

    async def watch(self, mailbox: asyncio.Queue, codes: set[str]) -> None:
        """이 종목들을 보기 시작한다. 오늘 이미 끝난 봉을 먼저 한꺼번에 준다."""
        async with self.lock:
            if self.day != self.now().date():
                await self._update()
            if new_codes := codes - self.candles.keys():
                await self._read(new_codes)
            self.viewers[mailbox] = codes
            mailbox.put_nowait(self._history(codes))
            # 보낸 기록을 지워서, 방금 온 사람도 1초 안에 움직이는 봉을 받게 한다
            self.forming = {key: candle for key, candle in self.forming.items() if key[0] not in codes}
            self._forget_unwatched()

    def leave(self, mailbox: asyncio.Queue) -> None:
        self.viewers.pop(mailbox, None)
        self._forget_unwatched()

    async def update(self) -> None:
        async with self.lock:
            await self._update()

    async def update_forming(self) -> None:
        """움직이는 봉을 읽어 보낸다. 끝난 봉을 읽는 몇 초 동안에도 멈추지 않도록 lock을 기다리지 않는다."""
        if not self.viewers:
            return
        # 1분이 막 끝났을 때는 끝난 봉이 나가기 전까지 그 봉도 함께 읽는다
        since = (self.now() - READ_DELAY).replace(second=0, microsecond=0)
        codes = sorted(set().union(*self.viewers.values()))
        fresh = await asyncio.to_thread(self.load_forming, since, codes)
        sent, self.forming = self.forming, {}
        for candle in fresh:
            finished = self.candles.get(candle["code"], {})
            if candle["time"] in finished:
                continue
            candle["prev_close"] = next(iter(finished.values()))["prev_close"] if finished else None
            key = candle["code"], candle["time"]
            self.forming[key] = candle
            if sent.get(key) != candle:
                self._send({"type": "forming", "candle": candle})

    async def run(self) -> None:
        await asyncio.gather(self._run_finished(), self._run_forming())

    async def _run_forming(self) -> None:
        while True:
            await asyncio.sleep(FORMING_INTERVAL)
            try:
                await self.update_forming()
            except Exception as error:  # 1초 뒤에 다시 읽으면 되므로 화면에는 알리지 않는다
                logger.warning("움직이는 봉을 읽지 못했습니다: %s", error)

    async def _run_finished(self) -> None:
        while True:
            now = self.now()
            await asyncio.sleep((next_read_time(now) - now).total_seconds())
            try:
                await self.update()
            except Exception:  # 한 번 실패해도 멈추지 않는다. 다음 1분에 다시 읽으면 놓친 봉까지 나간다
                logger.exception("장중 봉을 읽지 못했습니다")
                for mailbox in self.viewers:
                    mailbox.put_nowait(READ_FAILED)

    async def _update(self) -> None:
        is_new_day = self.day != self.now().date()
        changed = await self._read(set().union(*self.viewers.values()))
        if is_new_day:
            for mailbox, codes in self.viewers.items():
                mailbox.put_nowait(self._history(codes))
        else:
            for candle in changed:
                self._send({"type": "candle", "candle": candle})
        self._forget_unwatched()

    def _send(self, message: dict) -> None:
        for mailbox, codes in self.viewers.items():
            if message["candle"]["code"] in codes:
                mailbox.put_nowait(message)

    async def _read(self, codes: set[str]) -> list[dict]:
        """오늘의 봉을 다시 읽고, 새로 생겼거나 값이 바뀐 봉만 돌려준다."""
        day = self.now().date()
        fresh = await asyncio.to_thread(self.load, day, sorted(codes)) if codes else []
        if day != self.day:
            self.day, self.candles = day, {}
        for code in codes:
            self.candles.setdefault(code, {})
        changed = [candle for candle in fresh if self.candles[candle["code"]].get(candle["time"]) != candle]
        for candle in changed:
            self.candles[candle["code"]][candle["time"]] = candle
        return changed

    def _history(self, codes: set[str]) -> dict:
        candles = [candle for code in codes for candle in self.candles.get(code, {}).values()]
        return {"type": "history", "candles": sorted(candles, key=lambda candle: (candle["time"], candle["code"]))}

    def _forget_unwatched(self) -> None:
        watched = set().union(*self.viewers.values())
        self.candles = {code: candles for code, candles in self.candles.items() if code in watched}


async def show(socket: WebSocket, live: Live) -> None:
    mailbox: asyncio.Queue = asyncio.Queue()

    async def deliver() -> None:
        while True:
            await socket.send_json(await mailbox.get())

    delivery = asyncio.create_task(deliver())
    try:
        while True:
            text = await socket.receive_text()
            try:
                await live.watch(mailbox, set(Watch.model_validate_json(text).codes))
            except ValidationError as error:
                mailbox.put_nowait(to_error_message(error))
            except (RuntimeError, OSError):  # 데이터베이스가 꺼졌거나 조회에 실패했다
                logger.exception("봉을 읽지 못했습니다: %s", text)
                mailbox.put_nowait(READ_FAILED)
    except WebSocketDisconnect:
        pass
    finally:
        delivery.cancel()
        live.leave(mailbox)
