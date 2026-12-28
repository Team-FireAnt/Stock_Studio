"""저장한 하루의 1분봉을 실제 장처럼 시간 순서대로 화면에 보낸다.

실행: python replay.py                    samples 폴더의 봉으로 튼다
      python replay.py --source server   서버에 쌓인 체결로 봉을 만들어 튼다. 장중 봉과 호가(live.py),
                                         지난 봉과 종목 정보(history.py), 공급 관계(relations.py)도 함께 나간다
시험 화면: http://127.0.0.1:8100
환경 변수 REPLAY_KEY를 두면 주소 뒤에 ?key=열쇠 를 붙인 연결만 받는다.
주고받는 말의 모양은 market-data.md의 "재생기"와 "장중 1분봉"에 있다.
"""

import argparse
import asyncio
import hmac
import json
import logging
import os
import time as clock
from bisect import bisect_right
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from candles import read_candles, read_finished_candles, read_forming_candles
from history import router as history
from live import Live, show
from messages import Codes, to_error_message
from orderbook import read_orderbooks
from relations import router as relations

logger = logging.getLogger("uvicorn.error")
WRONG_KEY = "열쇠가 없거나 맞지 않습니다. 주소 뒤에 ?key=열쇠 를 붙이세요."

SEOUL = timezone(timedelta(hours=9))
SAMPLES = Path(__file__).parent.parent / "samples"
TEST_PAGE = Path(__file__).parent / "replay_test.html"

Speed = Literal[1, 10, 60]
CandleLoader = Callable[[date, list[str]], list[dict]]


class Start(BaseModel):
    type: Literal["start"]
    day: date
    codes: Codes
    at: time = time(8, 0)
    speed: Speed = 1


class Pause(BaseModel):
    type: Literal["pause"]


class Resume(BaseModel):
    type: Literal["resume"]


class Seek(BaseModel):
    type: Literal["seek"]
    at: time


class SetSpeed(BaseModel):
    type: Literal["speed"]
    speed: Speed


Command = TypeAdapter(Annotated[Start | Pause | Resume | Seek | SetSpeed, Field(discriminator="type")])


class Playback:
    """재생 시계. now에는 계속 늘어나기만 하는 초(time.monotonic)를 넣는다."""

    def __init__(self, day: date, candles: list[dict], at: time, speed: int, now: float):
        self.day = day
        self.candles = candles  # 끝난 시각 순서
        self.closes = [datetime.fromisoformat(candle["bar_close_time"]) for candle in candles]
        self.speed = speed
        self.is_playing = True
        self.seek(at, now)

    def time_at(self, now: float) -> datetime:
        """재생 시계가 지금 가리키는 시각. 마지막 봉이 끝난 시각을 넘지 않는다."""
        if not self.is_playing:
            return self.anchor_time
        moved = self.anchor_time + timedelta(seconds=(now - self.anchor_now) * self.speed)
        return min(moved, max(self.closes[-1], self.anchor_time))

    def _anchor(self, at: datetime, now: float) -> None:
        self.anchor_time, self.anchor_now = at, now

    def seek(self, at: time, now: float) -> None:
        self._anchor(datetime.combine(self.day, at.replace(tzinfo=None), SEOUL), now)
        self.sent = bisect_right(self.closes, self.anchor_time)

    def pause(self, now: float) -> None:
        self._anchor(self.time_at(now), now)
        self.is_playing = False

    def resume(self, now: float) -> None:
        self._anchor(self.time_at(now), now)
        self.is_playing = True

    def set_speed(self, speed: int, now: float) -> None:
        self._anchor(self.time_at(now), now)
        self.speed = speed

    def history(self) -> list[dict]:
        """지금 시각까지 이미 끝난 봉. 중간부터 틀어도 차트와 지표가 비지 않게 한꺼번에 보낸다."""
        return self.candles[:self.sent]

    def take_due(self, now: float) -> list[dict]:
        """지난번에 꺼낸 뒤로 새로 끝난 봉"""
        begin, self.sent = self.sent, max(self.sent, bisect_right(self.closes, self.time_at(now)))
        return self.candles[begin:self.sent]

    @property
    def is_finished(self) -> bool:
        return self.sent == len(self.candles)

    def seconds_until_next(self, now: float) -> float | None:
        """다음 봉까지 기다릴 실제 시간(초). 멈췄거나 남은 봉이 없으면 None"""
        if not self.is_playing or self.is_finished:
            return None
        return max(0.0, (self.closes[self.sent] - self.time_at(now)).total_seconds() / self.speed)

    def state(self, now: float) -> dict:
        return {"type": "state", "time": self.time_at(now).isoformat(timespec="seconds"),
                "playing": self.is_playing, "speed": self.speed}


def load_from_samples(day: date, codes: list[str]) -> list[dict]:
    path = SAMPLES / f"{day:%Y%m%d}-candles.jsonl"
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as lines:
        return [candle for candle in map(json.loads, lines) if candle["code"] in codes]


def load_from_server(day: date, codes: list[str]) -> list[dict]:
    return list(read_candles(day, 1, codes))


def load_finished_from_server(opened: datetime, codes: list[str]) -> list[dict]:
    return list(read_finished_candles(opened, codes))


def load_forming_from_server(since: datetime, codes: list[str]) -> list[dict]:
    return list(read_forming_candles(since, codes))


def load_orderbooks_from_server(since: datetime, codes: list[str]) -> list[dict]:
    return list(read_orderbooks(since, codes))


async def play(socket: WebSocket, load: CandleLoader) -> None:
    """연결 하나가 재생 하나다. 한 사람이 멈춰도 다른 사람의 재생은 그대로 간다."""
    playback: Playback | None = None
    incoming = asyncio.create_task(socket.receive_text())
    try:
        while True:
            wait = playback.seconds_until_next(clock.monotonic()) if playback else None
            await asyncio.wait({incoming}, timeout=wait)

            if playback:
                was_finished = playback.is_finished
                for candle in playback.take_due(clock.monotonic()):
                    await socket.send_json({"type": "candle", "candle": candle})
                if playback.is_finished and not was_finished:
                    await socket.send_json({"type": "end"})

            if not incoming.done():
                continue
            text = incoming.result()  # 연결이 끊겼으면 여기서 WebSocketDisconnect가 난다
            incoming = asyncio.create_task(socket.receive_text())

            try:
                command = Command.validate_json(text)
            except ValidationError as error:
                await socket.send_json(to_error_message(error))
                continue

            if isinstance(command, Start):
                try:
                    candles = await asyncio.to_thread(load, command.day, command.codes)
                except (RuntimeError, OSError):  # 데이터베이스가 꺼졌거나 조회에 실패했다
                    logger.exception("봉을 읽지 못했습니다: %s %s", command.day, command.codes)
                    await socket.send_json({"type": "error", "message": "봉을 읽지 못했습니다. 서버 로그를 보세요."})
                    continue
                if not candles:
                    await socket.send_json({"type": "error", "message": f"{command.day} 봉이 없습니다."})
                    continue
                playback = Playback(command.day, candles, command.at, command.speed, clock.monotonic())
            elif playback is None:
                await socket.send_json({"type": "error", "message": "먼저 start를 보내야 합니다."})
                continue

            now = clock.monotonic()
            match command:
                case Pause():
                    playback.pause(now)
                case Resume():
                    playback.resume(now)
                case Seek():
                    playback.seek(command.at, now)
                case SetSpeed():
                    playback.set_speed(command.speed, now)
            if isinstance(command, Start | Seek):  # 화면은 history를 받으면 차트를 비우고 다시 그린다
                await socket.send_json({"type": "history", "candles": playback.history()})
            await socket.send_json(playback.state(now))
    except WebSocketDisconnect:
        pass
    finally:
        incoming.cancel()


def is_right_key(given: str, key: str | None) -> bool:
    return key is None or hmac.compare_digest(given.encode(), key.encode())


async def accept(socket: WebSocket, key: str | None) -> bool:
    """실제 시세를 아무나 보지 못하게, 열쇠가 있으면 맞는 연결만 받는다."""
    await socket.accept()
    if is_right_key(socket.query_params.get("key", ""), key):
        return True
    await socket.send_json({"type": "error", "message": WRONG_KEY})
    await socket.close(1008)
    return False


def create_app(load: CandleLoader, live: Live | None = None, key: str | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        reading = asyncio.create_task(live.run()) if live else None
        yield
        if reading:
            reading.cancel()

    def check_key(given: Annotated[str, Query(alias="key")] = "") -> None:
        if not is_right_key(given, key):
            raise HTTPException(403, WRONG_KEY)

    app = FastAPI(title="재생기", lifespan=lifespan)
    # 화면은 다른 주소에서 켜지므로, 브라우저가 답을 읽게 하려면 허락해야 한다
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"])
    if live:
        app.include_router(history, dependencies=[Depends(check_key)])
        app.include_router(relations, dependencies=[Depends(check_key)])

    @app.get("/")
    def test_page() -> FileResponse:
        return FileResponse(TEST_PAGE)

    @app.websocket("/replay")
    async def replay(socket: WebSocket) -> None:
        if await accept(socket, key):
            await play(socket, load)

    @app.websocket("/live")
    async def show_live(socket: WebSocket) -> None:
        if not await accept(socket, key):
            return
        if live:
            await show(socket, live)
        else:
            await socket.send_json({"type": "error", "message": "장중 봉은 --source server로 켰을 때만 나옵니다."})
            await socket.close()

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="저장한 하루의 1분봉을 다시 튼다.")
    parser.add_argument("--source", choices=("samples", "server"), default="samples")
    parser.add_argument("--host", default="127.0.0.1", help="다른 컴퓨터에서도 붙게 하려면 0.0.0.0")
    parser.add_argument("--port", type=int, default=8100)
    arguments = parser.parse_args()
    key = os.environ.get("REPLAY_KEY") or None
    if arguments.host != "127.0.0.1" and key is None:
        parser.error("다른 컴퓨터에서 붙게 하려면 환경 변수 REPLAY_KEY에 열쇠를 넣어야 합니다. 실제 시세가 공개될 수 있습니다.")
    if arguments.source == "samples":
        app = create_app(load_from_samples, key=key)
    else:
        live = Live(load_from_server, load_finished_from_server, load_forming_from_server, load_orderbooks_from_server)
        app = create_app(load_from_server, live, key)
    print(f"재생기를 켰습니다: http://127.0.0.1:{arguments.port}", flush=True)
    # info 기록에는 열쇠가 든 주소가 남으므로 warning부터 남긴다
    uvicorn.run(app, host=arguments.host, port=arguments.port, log_level="warning")


if __name__ == "__main__":
    main()
