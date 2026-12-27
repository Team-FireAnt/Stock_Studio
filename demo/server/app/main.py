"""서버 시작점: python -m app.main"""
from __future__ import annotations

import asyncio
import fcntl
import logging
import os
import re
import sqlite3
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TextIO

import uvicorn
from clickhouse_connect.driver.exceptions import ClickHouseError
from fastapi import FastAPI, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from . import config
from .api import ai, alchemy, community, graph, market, strategies, trading
from .db import connection_problem
from .market.candle_store import folder_problem
from .saved import file_problem
from .services import Services

log = logging.getLogger("stock-studio")
WEB = config.ROOT / "web" / "dist"
SETTINGS = config.load()
# 이 컴퓨터의 브라우저에서 연 우리 화면만 받는다. 다른 웹사이트가 사용자의 브라우저로 이 서버에 주문을 넣지 못하게 한다.
HOSTS = {f"{h}:{p}" for h in ("localhost", "127.0.0.1") for p in (SETTINGS.port, 5180)}
ORIGINS = {f"http://{h}" for h in HOSTS}
# 다른 웹사이트가 우리 화면을 자기 화면 안에 띄워 놓고 사용자가 주문 단추를 누르게 하지 못하게 한다. 모든 답에 붙인다
NOT_FRAMED = {"Content-Security-Policy": "frame-ancestors 'none'", "X-Frame-Options": "DENY"}
# 시세 DB 를 읽는 주소. 한 화면이 이런 요청을 여러 개 한꺼번에 보내고, DB 가 대답하지 않으면 저마다 스레드 하나를 8초 넘게 붙잡는다.
# 그래서 FastAPI 의 스레드 40개 가운데 절반(SEATS)만 나눠 쓰게 한다. DB 가 멈춰 있어도 나머지 절반으로 계좌를 보고 실행을 멈출 수 있다.
# 시세 DB 를 읽는 주소를 새로 만들면 여기에 더한다. 빠뜨리면 test_server.py 가 알려 준다
READS = re.compile(r"/api/(stocks|graph|ranking|pipeline|ai|alchemy/preview|backtests/\d+/debug)\b")
SEATS = asyncio.Semaphore(20)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.svc = await Services.open(SETTINGS)
    try:
        yield
    finally:
        await app.state.svc.close()


# FastAPI 가 만들어 주는 문서 화면은 바깥에서 스크립트를 읽어 우리 서버의 권한으로 돌리므로 끈다. 문서는 docs/api.md 에 있다
app = FastAPI(title="Stock Studio 데모", lifespan=lifespan, openapi_url="/api/openapi.json", docs_url=None,
              redoc_url=None)
for module in (market, alchemy, strategies, trading, graph, ai, community):
    app.include_router(module.router, prefix="/api")


@app.middleware("http")
async def door(request: Request, answer: Callable[[Request], Awaitable[Response]]) -> Response:
    """모든 요청이 지나는 문. 우리 화면이 보낸 것만 들이고, 예상하지 못한 오류에도 읽을 수 있는 답을 준다."""
    if _from_elsewhere(request):
        reply = JSONResponse({"detail": "이 컴퓨터에서 연 Stock Studio 화면에서만 쓸 수 있습니다."}, status_code=403)
    else:
        try:
            reply = await _in_line(request, answer)
        except Exception:
            log.exception("%s %s 에 답하다가 오류가 났습니다", request.method, request.url.path)
            reply = JSONResponse({"detail": "서버에서 오류가 나서 답하지 못했어요. 까닭은 서버를 켠 창에 적어 두었어요."}, status_code=500)
    reply.headers.update(NOT_FRAMED)
    return reply


def _from_elsewhere(request: Request) -> bool:
    origin = request.headers.get("origin")
    # 다른 웹사이트의 <img> 같은 요청에는 Origin 이 없다. 그 사이트의 링크를 눌러 우리 화면을 여는 것은 괜찮으므로 API 만 막는다
    embedded = request.url.path.startswith("/api") and request.headers.get("sec-fetch-site") == "cross-site"
    return request.headers.get("host") not in HOSTS or bool(origin and origin not in ORIGINS) or embedded


async def _in_line(request: Request, answer: Callable[[Request], Awaitable[Response]]) -> Response:
    """시세 DB 를 읽는 요청은 자리(SEATS)가 날 때까지 기다린다. 나머지는 바로 답한다."""
    if not READS.match(request.url.path):
        return await answer(request)
    async with SEATS:
        if request.method == "GET" and await request.is_disconnected():  # 기다리는 사이에 떠난 화면이다
            return Response(status_code=499)
        return await answer(request)


WRONG = "보낸 값이 올바르지 않아요. 값을 확인하고 다시 해 주세요."
IN_KOREAN = {404: "없는 주소예요.", 405: "이 주소에서는 할 수 없는 요청이에요."}


@app.exception_handler(RequestValidationError)
async def wrong_request(request: Request, error: RequestValidationError) -> JSONResponse:
    return JSONResponse({"detail": WRONG}, status_code=422)


@app.exception_handler(HTTPException)
async def refused(request: Request, error: HTTPException) -> JSONResponse:
    """우리가 적은 까닭은 그대로 보내고, 틀(FastAPI)이 영어로 적은 것만 한국어로 바꾼다."""
    detail = IN_KOREAN.get(error.status_code, WRONG) if error.detail.isascii() else error.detail
    return JSONResponse({"detail": detail}, error.status_code, error.headers)


@app.exception_handler(ClickHouseError)
async def no_database(request: Request, error: ClickHouseError) -> JSONResponse:
    log.warning("%s: 시세 DB 를 읽지 못했습니다: %.300s", request.url.path, error)
    if re.search(r"\bcode:? 159\b", str(error), re.IGNORECASE):  # TIMEOUT_EXCEEDED. 연결은 됐는데 조회가 오래 걸린 것이다
        return JSONResponse({"detail": "읽을 시세가 많아서 시간 안에 끝내지 못했어요. 잠시 뒤 다시 해 주세요."}, status_code=503)
    return JSONResponse({"detail": "시세가 저장된 DB에 연결하지 못했어요. 잠시 뒤 다시 해 주세요."}, status_code=503)


@app.exception_handler(sqlite3.Error)
async def not_saved(request: Request, error: sqlite3.Error) -> JSONResponse:
    log.warning("%s %s: 저장 파일을 읽거나 쓰지 못했습니다: %s", request.method, request.url.path, error)
    detail = "저장 파일을 읽거나 쓰지 못했어요. 디스크에 남은 공간이 있는지 확인하고 다시 해 주세요."
    return JSONResponse({"detail": detail}, status_code=503)


@app.websocket("/ws")
async def ws(socket: WebSocket) -> None:
    if socket.headers.get("origin") not in ORIGINS or socket.headers.get("host") not in HOSTS:
        await socket.close(code=1008)
        return
    await socket.app.state.svc.hub.serve(socket)


def page_file(path: str, web: Path = WEB) -> Path:
    """화면 주소는 모두 index.html 이 받는다. 빌드한 폴더에 실제로 있는 파일이면 그 파일이다. 그 폴더 밖의 파일은 주지 않는다."""
    file = (web / path).resolve()
    return file if file.is_file() and file.is_relative_to(web) else web / "index.html"


if (WEB / "assets").is_dir():  # 빌드하다가 멈춘 폴더에는 assets 가 없다
    app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def page(path: str) -> FileResponse:
        if path.startswith("api/") or "\0" in path:  # NUL 이 든 이름은 운영체제가 받지 않는다
            raise HTTPException(404)
        # 새로 빌드하면 index.html 에 적힌 파일 이름이 바뀐다. 브라우저가 옛것을 그냥 쓰지 않고 바뀌었는지 물어보게 한다
        return FileResponse(page_file(path), headers={"Cache-Control": "no-cache"})


def claim(folder: Path) -> TextIO:
    """자료 폴더를 혼자 쓰겠다고 표시한다. 쓸 수 없으면 까닭과 할 일을 적고 끝낸다. 돌려준 파일을 닫거나 서버가 꺼지면 풀린다.

    서버마다 계좌를 메모리에 들고 있다가 통째로 저장하므로, 두 서버가 한 폴더를 쓰면 서로의 주문을 지운다.
    """
    try:
        folder.mkdir(parents=True, exist_ok=True)
        lock = (folder / "server.lock").open("w")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(f"같은 자료 폴더({folder})를 쓰는 서버가 이미 켜져 있습니다. 그 서버를 먼저 꺼 주세요.")
    except OSError as e:
        sys.exit(f"자료 폴더에 쓸 수 없습니다: {folder} ({e.strerror})\n쓰기 권한과 디스크에 남은 공간을 확인해 주세요.")
    if problem := file_problem(folder / "studio.db"):
        sys.exit(problem)
    return lock


if __name__ == "__main__":
    lock = claim(SETTINGS.data_dir)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for library in ("clickhouse_connect", "urllib3"):  # DB 가 꺼진 동안 같은 오류를 되풀이해 적는다. 우리 로그가 한 번 적는다
        logging.getLogger(library).setLevel(logging.CRITICAL)
    if problem := folder_problem(SETTINGS.sample_dir) if SETTINGS.is_sample else connection_problem(SETTINGS):
        sys.exit(problem)
    if sys.argv[1:] == ["check"]:  # run.sh 가 화면을 빌드하기 전에, 켜도 되는지만 물어본다
        sys.exit()
    # 서버를 끄면서 그만둔 요청은 오류가 아니다
    logging.getLogger("uvicorn.error").addFilter(
        lambda r: not (r.exc_info and isinstance(r.exc_info[1], asyncio.CancelledError)))
    uvicorn.run(app, host="127.0.0.1", port=SETTINGS.port, log_level="warning", timeout_graceful_shutdown=2)
    os._exit(0)  # 저장할 것은 모두 저장했다. 그냥 끝내면 파이썬이 DB 의 대답을 기다리는 스레드를 1분까지 기다린다
