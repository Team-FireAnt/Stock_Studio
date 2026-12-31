"""서비스 서버. 회원, 전략, 백테스트, 주문, 알림, 공유, 커뮤니티를 답한다(interfaces 4장).

    python -m app.server
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.gzip import GZipMiddleware

from app import config, services, web
from app.errors import Refused
from app.push import Hub, Socket
from app.routes import accounts, backtests, live, members, others, strategies
from app.services import Services
from shared import settings

log = logging.getLogger(__name__)

_DEFAULT_URL = "http://127.0.0.1:18200"
_CLEAN_SECONDS = 3600


def create_app(make_services: Callable[[], Awaitable[Services]]) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.services = found = await make_services()
        app.state.hub = Hub(found)
        tasks = [asyncio.create_task(app.state.hub.run()), asyncio.create_task(_clean_often(found))]
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await found.close()

    # 화면이 쓰는 주소만 연다. 자동 문서는 바깥에 보일 까닭이 없다.
    app = FastAPI(title="Stock Studio 서비스 서버", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(web.RequireOwnPage)
    app.add_middleware(GZipMiddleware, minimum_size=2_000, compresslevel=5)
    web.add_error_shapes(app)
    for module in (members, strategies, backtests, live, accounts, others):
        app.include_router(module.router)
    app.add_api_websocket_route("/ws/user", _user_socket)
    return app


async def _user_socket(websocket: WebSocket) -> None:
    app = websocket.app
    found: Services = app.state.services
    if not web.is_own_origin(websocket.headers.get("origin"), websocket.headers.get("host"), found.public_url):
        await websocket.close(1008)
        return
    user = await found.members.user_of(websocket.cookies.get(config.SESSION_COOKIE))
    await websocket.accept()
    try:
        socket = app.state.hub.join(user)
    except Refused:
        await websocket.close(1013)
        return
    sending = asyncio.create_task(_send_all(websocket, socket))
    try:
        while True:
            app.state.hub.receive(socket, await websocket.receive_json())
    except (WebSocketDisconnect, ValueError, KeyError, RuntimeError):
        pass  # 떨어졌거나 알아들을 수 없는 것을 보냈다. 화면은 알아서 다시 잇는다
    finally:
        app.state.hub.leave(socket)
        sending.cancel()


async def _send_all(websocket: WebSocket, socket: Socket) -> None:
    while True:
        text = await socket.queue.get()
        if text is None:
            await websocket.close(1012)
            return
        await websocket.send_text(text)


async def _clean_often(found: Services) -> None:
    while True:
        try:
            await found.members.clean_up()
        except Exception:
            log.exception("could not clean up old sessions")
        await asyncio.sleep(_CLEAN_SECONDS)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    url = urlsplit(settings.optional("APP_SERVER_URL", _DEFAULT_URL))
    app = create_app(lambda: services.from_settings(pool_size=10))
    # 접속 기록에는 주소와 함께 토큰이 남을 수 있어 켜지 않는다.
    uvicorn.run(app, host=url.hostname or "127.0.0.1", port=url.port or 18200, access_log=False)


if __name__ == "__main__":
    main()
