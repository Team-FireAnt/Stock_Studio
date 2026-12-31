from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response

from app import config, shapes
from app.members import Login
from app.web import App, Body, MaybeMe, client_ip

router = APIRouter()


class Signup(Body):
    email: str
    password: str
    nickname: str


class Email(Body):
    email: str


class Token(Body):
    token: str


class Reset(Body):
    token: str
    password: str


class LoginRequest(Body):
    email: str
    password: str


@router.get("/api/me")
async def me(user: MaybeMe) -> dict[str, Any]:
    return {"user": shapes.user(user)}


@router.post("/api/auth/signup", status_code=202)
async def signup(body: Signup, request: Request, app: App) -> dict[str, Any]:
    await app.members.signup(body.email, body.password, body.nickname, client_ip(request))
    return {"sent": True}


@router.post("/api/auth/verify")
async def verify(body: Token, response: Response, app: App) -> dict[str, Any]:
    return _signed_in(response, app, await app.members.verify(body.token))


@router.post("/api/auth/resend", status_code=202)
async def resend(body: Email, app: App) -> dict[str, Any]:
    await app.members.resend(body.email)
    return {"sent": True}


@router.post("/api/auth/forgot", status_code=202)
async def forgot(body: Email, app: App) -> dict[str, Any]:
    await app.members.forgot(body.email)
    return {"sent": True}


@router.post("/api/auth/reset")
async def reset(body: Reset, request: Request, response: Response, app: App) -> dict[str, Any]:
    login = await app.members.reset(body.token, body.password, client_ip(request))
    request.app.state.hub.drop_user(login.user["id"])
    return _signed_in(response, app, login)


@router.post("/api/auth/login")
async def login(body: LoginRequest, request: Request, response: Response, app: App) -> dict[str, Any]:
    return _signed_in(response, app, await app.members.login(body.email, body.password, client_ip(request)))


@router.post("/api/auth/logout", status_code=204)
async def logout(request: Request, response: Response, app: App, user: MaybeMe) -> None:
    session = request.cookies.get(config.SESSION_COOKIE)
    if session:
        await app.members.logout(session)
    if user is not None:
        request.app.state.hub.drop_user(user["id"])
    response.delete_cookie(config.SESSION_COOKIE, path="/", httponly=True, samesite="lax", secure=_is_https(app))


def _signed_in(response: Response, app: App, login: Login) -> dict[str, Any]:
    response.set_cookie(
        config.SESSION_COOKIE, login.session, max_age=config.SESSION_DAYS * 86_400, path="/", httponly=True, samesite="lax", secure=_is_https(app)
    )
    return {"user": shapes.user(login.user)}


def _is_https(app: App) -> bool:
    return app.public_url.startswith("https://")
