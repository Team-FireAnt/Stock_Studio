"""커뮤니티: 종목마다 남기는 글, 댓글, 좋아요. 시세 DB 를 읽지 않는다."""
from __future__ import annotations

import re
import secrets
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel

from ..community import Community, Sort
from ..services import Services, services
from .market import stock_code
from .values import Id, Source

router = APIRouter(prefix="/community")

COOKIE = "stock-studio-visitor"
OURS = re.compile(r"[\w-]{43}", re.ASCII)  # secrets.token_urlsafe(32)의 모양. 우리가 만들지 않은 번호는 없는 것으로 본다
YEAR_S = 365 * 24 * 3600
MOST = 200


def community(svc: Services = Depends(services)) -> Community:
    return svc.community


def visitor(request: Request) -> str:
    """이 브라우저의 번호. 아직 없으면 빈 글자."""
    given = request.cookies.get(COOKIE, "")
    return given if OURS.fullmatch(given) else ""


def writer(response: Response, known: str = Depends(visitor)) -> str:
    """글을 쓰거나 좋아요를 누르는 브라우저의 번호. 없으면 만들어 준다. 쓸 때마다 다시 1년 동안 간직하게 한다."""
    known = known or secrets.token_urlsafe(32)
    response.set_cookie(COOKIE, known, max_age=YEAR_S, path="/api", httponly=True, samesite="strict")
    return known


def reader(response: Response, known: str = Depends(visitor)) -> str:
    """글 목록을 읽는 브라우저의 번호. 처음 온 브라우저에는 이때 만들어 준다.

    쓸 때 처음 만들면, 한꺼번에 보낸 첫 좋아요 둘이 서로 다른 번호를 받아서 하나는 되돌릴 수 없게 된다.
    """
    return known or writer(response, known)


Board = Annotated[Community, Depends(community)]
Visitor = Annotated[str, Depends(visitor)]
Reader = Annotated[str, Depends(reader)]
Writer = Annotated[str, Depends(writer)]


class WordsIn(BaseModel):
    name: Source  # 길이는 앞뒤 빈칸을 뗀 뒤에 재고 까닭을 알려 준다
    text: Source


class LikeIn(BaseModel):
    on: bool


@router.get("/{symbol}")
def posts(board: Board, who: Reader, symbol: str = Depends(stock_code), sort: Sort = "new",
          limit: int = 20) -> dict[str, Any]:
    return board.posts(symbol, who, sort, max(1, min(limit, MOST)))


@router.post("/{symbol}")
def write(body: WordsIn, board: Board, who: Writer, symbol: str = Depends(stock_code)) -> dict[str, Any]:
    return board.write(symbol, who, body.name, body.text)


@router.delete("/posts/{post_id}", status_code=204)
def delete(post_id: Id, board: Board, who: Visitor) -> None:
    board.delete(post_id, who)


@router.put("/posts/{post_id}/like")
def like(post_id: Id, body: LikeIn, board: Board, who: Writer) -> dict[str, Any]:
    return board.like(post_id, who, body.on)


@router.get("/posts/{post_id}/comments")
def comments(post_id: Id, board: Board, who: Visitor) -> list[dict[str, Any]]:
    return board.comments(post_id, who)


@router.post("/posts/{post_id}/comments")
def answer(post_id: Id, body: WordsIn, board: Board, who: Writer) -> dict[str, Any]:
    return board.answer(post_id, who, body.name, body.text)


@router.delete("/comments/{comment_id}", status_code=204)
def delete_comment(comment_id: Id, board: Board, who: Visitor) -> None:
    board.delete_comment(comment_id, who)
