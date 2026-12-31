"""HTTP를 받는 데 두루 쓰는 것. 로그인 확인, 오류의 모양, 요청의 모양."""

from __future__ import annotations

import logging
from typing import Annotated, Any
from urllib.parse import urlsplit

import psycopg
from fastapi import Depends, FastAPI, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout
from pydantic import BaseModel, ConfigDict
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Receive, Scope, Send

from app import config, db, shapes
from app.errors import Refused
from app.services import Services
from app.strategies import Conflict

log = logging.getLogger(__name__)

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
_BIGGEST_ID = 2**53  # 브라우저가 정확히 다루는 가장 큰 정수
_BIGGEST_BODY = 1_000_000

Id = Annotated[int, Path(ge=1, le=_BIGGEST_ID)]
Before = Annotated[int | None, Query(ge=0, le=_BIGGEST_ID)]


class Body(BaseModel):
    """요청의 본문. 모르는 칸은 무시한다. 화면이 먼저 바뀌어도 서버가 거절하지 않게 한다."""

    model_config = ConfigDict(extra="ignore", str_max_length=200_000)


# --- 로그인 ---


def services_of(request: Request) -> Services:
    return request.app.state.services


async def maybe_user(request: Request) -> db.Row | None:
    return await services_of(request).members.user_of(request.cookies.get(config.SESSION_COOKIE))


async def signed_in_user(user: Annotated[db.Row | None, Depends(maybe_user)]) -> db.Row:
    if user is None:
        raise Refused(401, "login_required", "로그인한 뒤에 쓸 수 있으니 먼저 로그인해 주세요.")
    return user


App = Annotated[Services, Depends(services_of)]
Me = Annotated[db.Row, Depends(signed_in_user)]
MaybeMe = Annotated[db.Row | None, Depends(maybe_user)]


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def is_own_origin(origin: str | None, host: str | None, public_url: str) -> bool:
    """WebSocket은 다른 사이트에서도 쿠키를 싣고 붙을 수 있어서 어디서 왔는지 본다. 브라우저가 아니면 origin이 없다."""
    if origin is None:
        return True
    return urlsplit(origin).netloc in {host, urlsplit(public_url).netloc}


# --- 다른 사이트가 보낸 요청 막기 ---


class RequireOwnPage:
    """바꾸는 요청은 우리 화면만 붙이는 머리글이 있어야 받는다(interfaces 2장)."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in _SAFE_METHODS:
            headers = dict(scope["headers"])
            refused = None
            if headers.get(b"x-requested-with") != b"stock-studio":
                refused = Refused(403, "forbidden", "Stock Studio 화면에서 보낸 요청이 아니라서 받지 않았어요.")
            elif int(headers.get(b"content-length") or 0) > _BIGGEST_BODY:
                refused = Refused(413, "too_big", "보낸 내용이 너무 커서 받지 않았어요.")
            if refused is not None:
                await JSONResponse(refused.body(), refused.status)(scope, receive, send)
                return
        await self._app(scope, receive, send)


# --- 오류의 모양 ---


def add_error_shapes(app: FastAPI) -> None:
    @app.exception_handler(Refused)
    async def refused(_: Request, error: Refused) -> JSONResponse:
        body = error.body()
        if isinstance(error, Conflict):
            body["current"] = shapes.strategy(error.row)
        return JSONResponse(body, error.status)

    @app.exception_handler(RequestValidationError)
    async def bad_shape(_: Request, error: RequestValidationError) -> JSONResponse:
        where = ".".join(str(part) for part in error.errors()[0]["loc"][1:]) or "본문"
        return _error(422, "bad_input", f"보낸 값 가운데 {where}이(가) 맞지 않으니 다시 확인해 주세요.")

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, error: HTTPException) -> JSONResponse:
        if error.status_code == 404:
            return _error(404, "not_found", "찾는 주소가 없어요.")
        return _error(error.status_code, "bad_request", "받을 수 없는 요청이에요.")

    @app.exception_handler(PoolTimeout)
    @app.exception_handler(psycopg.OperationalError)
    async def no_database(_: Request, error: Exception) -> JSONResponse:
        log.error("database is not answering: %s", type(error).__name__)
        return _error(503, "busy", "지금 서버가 답하지 못하고 있으니 잠시 뒤에 다시 해 주세요.")

    @app.exception_handler(Exception)
    async def broken(request: Request, error: Exception) -> JSONResponse:
        log.error("%s %s failed", request.method, request.url.path, exc_info=error)
        return _error(500, "server_error", "서버에 문제가 생겨서 하지 못했으니 잠시 뒤에 다시 해 주세요.")


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status)
