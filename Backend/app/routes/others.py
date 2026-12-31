"""관심 종목, 알림, 전략 공유, 커뮤니티, 묻기, 관계, 서버의 상태"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response

from app import alerts, community, config, shapes, share, views, watchlist
from app.codes import check_code
from app.errors import bad_input
from app.web import App, Before, Body, Id, MaybeMe, Me

router = APIRouter()

Limit = Annotated[int, Query(ge=1, le=100)]


# --- 관심 종목 ---


class Codes(Body):
    codes: list[str]


@router.get("/api/watchlist")
async def get_watchlist(app: App, me: Me) -> dict[str, Any]:
    async with app.db.begin() as conn:
        return {"codes": await watchlist.get(conn, me["id"])}


@router.put("/api/watchlist")
async def put_watchlist(body: Codes, app: App, me: Me) -> dict[str, Any]:
    async with app.db.begin() as conn:
        return {"codes": await watchlist.put(conn, me["id"], body.codes)}


# --- 알림 ---


class Read(Body):
    ids: list[int] | None = None
    all: bool = False


@router.get("/api/alerts")
async def list_alerts(app: App, me: Me, before: Before = None, limit: Limit = 50) -> dict[str, Any]:
    async with app.db.begin() as conn:
        rows, more = await alerts.list_page(conn, me["id"], before, limit)
        return {"alerts": [shapes.alert(row) for row in rows], "unread": await alerts.unread_count(conn, me["id"]), "more": more}


@router.post("/api/alerts/read")
async def read_alerts(body: Read, app: App, me: Me) -> dict[str, Any]:
    async with app.db.begin() as conn:
        return {"unread": await alerts.mark_read(conn, me["id"], None if body.all else body.ids or [])}


# --- 전략 공유 ---


class NewShare(Body):
    title: str
    description: str = ""
    strategy_id: int
    backtest_id: int | None = None


@router.get("/api/share")
async def list_shares(
    app: App, me: MaybeMe, kind: Literal["trade", "chart"] | None = None, q: str | None = None, before: Before = None, limit: Limit = 20
) -> dict[str, Any]:
    async with app.db.begin() as conn:
        rows, more = await share.list_page(conn, kind=kind, text=q, before=before, limit=limit)
    return {"posts": [shapes.shared_post(row, _id(me)) for row in rows], "more": more}


@router.post("/api/share")
async def new_share(body: NewShare, app: App, me: Me) -> dict[str, Any]:
    app.writes.check(me["id"])
    row = await share.create(app.db, app.alchemy, me["id"], body.title, body.description, body.strategy_id, body.backtest_id)
    return shapes.shared_post(row, me["id"])


@router.get("/api/share/{post_id}")
async def get_share(post_id: Id, app: App, me: MaybeMe) -> dict[str, Any]:
    async with app.db.begin() as conn:
        return shapes.shared_post(await share.get(conn, post_id), _id(me))


@router.post("/api/share/{post_id}/import")
async def import_share(post_id: Id, app: App, me: Me) -> dict[str, Any]:
    async with app.db.begin() as conn:
        return shapes.strategy(await share.import_to(conn, me["id"], post_id))


@router.delete("/api/share/{post_id}", status_code=204)
async def delete_share(post_id: Id, app: App, me: Me) -> None:
    async with app.db.begin() as conn:
        await share.delete(conn, me["id"], post_id)


# --- 커뮤니티 ---


class Text(Body):
    text: str


class Like(Body):
    liked: bool


@router.get("/api/community/{code}/posts")
async def list_posts(
    code: str, app: App, me: MaybeMe, sort: Literal["latest", "popular"] = "latest", before: Before = None, limit: Limit = 20
) -> dict[str, Any]:
    async with app.db.begin() as conn:
        rows, more = await community.list_posts(conn, _id(me), check_code(code), sort=sort, before=before, limit=limit)
    return {"posts": [shapes.post(row) for row in rows], "more": more}


@router.post("/api/community/{code}/posts")
async def write_post(code: str, body: Text, app: App, me: Me) -> dict[str, Any]:
    app.writes.check(me["id"])
    async with app.db.begin() as conn:
        return shapes.post(await community.write_post(conn, me["id"], check_code(code), body.text))


@router.delete("/api/community/posts/{post_id}", status_code=204)
async def delete_post(post_id: Id, app: App, me: Me) -> None:
    async with app.db.begin() as conn:
        await community.delete_post(conn, me["id"], post_id)


@router.put("/api/community/posts/{post_id}/like")
async def like_post(post_id: Id, body: Like, app: App, me: Me) -> dict[str, Any]:
    async with app.db.begin() as conn:
        return shapes.post(await community.like(conn, me["id"], post_id, body.liked))


@router.get("/api/community/posts/{post_id}/comments")
async def list_comments(post_id: Id, app: App, me: MaybeMe) -> dict[str, Any]:
    async with app.db.begin() as conn:
        return {"comments": [shapes.comment(row) for row in await community.list_comments(conn, _id(me), post_id)]}


@router.post("/api/community/posts/{post_id}/comments")
async def write_comment(post_id: Id, body: Text, app: App, me: Me) -> dict[str, Any]:
    app.writes.check(me["id"])
    async with app.db.begin() as conn:
        return {"comments": [shapes.comment(row) for row in await community.write_comment(conn, me["id"], post_id, body.text)]}


@router.delete("/api/community/comments/{comment_id}", status_code=204)
async def delete_comment(comment_id: Id, app: App, me: Me) -> None:
    async with app.db.begin() as conn:
        await community.delete_comment(conn, me["id"], comment_id)


# --- 묻기 ---


class Question(Body):
    code: str
    question: str


@router.post("/api/ask")
async def ask(body: Question, app: App, me: Me) -> dict[str, Any]:
    question = body.question.strip()
    if not question:
        raise bad_input("무엇이 궁금한지 적어 주세요.")
    if len(question) > config.ASK_TEXT_MAX:
        raise bad_input(f"한 번에 {config.ASK_TEXT_MAX}자까지 물을 수 있으니 줄여서 다시 보내 주세요.")
    code = check_code(body.code)
    app.ai_uses.check(me["id"])
    return shapes.ask_answer(await app.assistant.questions.answer(code, question))


# --- 관계. KG의 답을 손대지 않고 전한다 ---

NodeId = Annotated[str, Query(alias="id", max_length=40)]


@router.get("/api/graph")
async def graph(node: NodeId, app: App, at: str | None = None, kind: str | None = None, limit: int | None = None) -> Response:
    """관계 명세 10.2의 JSON이다."""
    return _passed(await app.graph.raw("/graph", {"id": node, "at": at, "kind": kind, "limit": limit}))


@router.get("/api/graph/changes")
async def graph_changes(node: NodeId, app: App, first: Annotated[str, Query(alias="from")], last: Annotated[str, Query(alias="to")]) -> Response:
    """관계 명세 10.3의 JSON이다."""
    return _passed(await app.graph.raw("/graph/changes", {"id": node, "from": first, "to": last}))


@router.get("/api/relations")
async def relations(code: str, app: App, t: int | None = None) -> Response:
    """위의 JSON에 없는 살아 있는 계약, 공시의 말, 함께 움직인 날."""
    return _passed(await app.graph.raw("/relations", {"code": check_code(code), "t": t}))


@router.get("/api/relations/history")
async def relation_history(
    code: str, app: App, first_t: Annotated[int, Query(alias="from")], last_t: Annotated[int, Query(alias="to")]
) -> Response:
    return _passed(await app.graph.raw("/relations/history", {"code": check_code(code), "from": first_t, "to": last_t}))


def _passed(answer: Any) -> Response:
    return Response(answer.content, answer.status_code, media_type=answer.headers.get("content-type", "application/json"))


# --- 서버의 상태 ---


@router.get("/api/health")
async def health(app: App) -> dict[str, bool]:
    async with app.db.begin() as conn:
        return await views.health(conn)


def _id(user: MaybeMe) -> int | None:
    return user["id"] if user else None
