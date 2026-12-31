from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter

from app import config, shapes, strategies
from app.assistant.rules import Said
from app.codes import check_code
from app.errors import bad_input
from app.web import App, Body, Id, Me

router = APIRouter()


class NewStrategy(Body):
    name: str
    source: str


class ChangedStrategy(Body):
    name: str | None = None
    source: str | None = None
    base_updated: int


class Order(Body):
    ids: list[int]


class Message(Body):
    role: Literal["user", "assistant"]
    text: str


class Talk(Body):
    messages: list[Message]
    source: str = ""
    code: str | None = None  # 차트에 띄운 종목


@router.get("/api/strategies")
async def list_all(app: App, me: Me) -> dict[str, Any]:
    async with app.db.begin() as conn:
        return {"strategies": [shapes.strategy(row) for row in await strategies.list_all(conn, me["id"])]}


@router.post("/api/strategies")
async def create(body: NewStrategy, app: App, me: Me) -> dict[str, Any]:
    async with app.db.begin() as conn:
        return shapes.strategy(await strategies.create(conn, me["id"], body.name, body.source))


@router.get("/api/strategies/examples")
async def examples(app: App) -> dict[str, Any]:
    return {"examples": [vars(example) for example in await strategies.examples(app.alchemy)]}


@router.post("/api/strategies/chat")
async def chat(body: Talk, app: App, me: Me) -> dict[str, Any]:
    """말로 코드를 고친다. 저장하지 않고 고친 코드만 돌려준다."""
    if not body.messages or body.messages[-1].role != "user" or not body.messages[-1].text.strip():
        raise bad_input("어떤 전략을 만들지 말해 주세요.")
    if len(body.messages[-1].text) > config.CHAT_TEXT_MAX:
        raise bad_input(f"한 번에 {config.CHAT_TEXT_MAX:,}자까지 보낼 수 있으니 줄여서 다시 보내 주세요.")
    source = strategies.check_source(body.source)
    code = check_code(body.code) if body.code else None
    app.ai_uses.check(me["id"])
    talk = [Said(message.role == "user", message.text[: config.CHAT_TEXT_MAX]) for message in body.messages[-config.CHAT_TURNS :]]
    return shapes.chat_answer(await app.assistant.chat.answer(talk, source, code))


@router.put("/api/strategies/order", status_code=204)
async def reorder(body: Order, app: App, me: Me) -> None:
    if len(body.ids) > config.STRATEGY_LIMIT:
        raise bad_input("전략의 수가 너무 많아요.")
    async with app.db.begin() as conn:
        await strategies.reorder(conn, me["id"], body.ids)


@router.get("/api/strategies/{strategy_id}")
async def get(strategy_id: Id, app: App, me: Me) -> dict[str, Any]:
    async with app.db.begin() as conn:
        return shapes.strategy(await strategies.get(conn, me["id"], strategy_id))


@router.put("/api/strategies/{strategy_id}")
async def update(strategy_id: Id, body: ChangedStrategy, app: App, me: Me) -> dict[str, Any]:
    async with app.db.begin() as conn:
        return shapes.strategy(await strategies.update(conn, me["id"], strategy_id, body.name, body.source, body.base_updated))


@router.delete("/api/strategies/{strategy_id}", status_code=204)
async def delete(strategy_id: Id, app: App, me: Me) -> None:
    async with app.db.begin() as conn:
        await strategies.delete(conn, me["id"], strategy_id)


@router.post("/api/strategies/{strategy_id}/copy")
async def copy(strategy_id: Id, app: App, me: Me) -> dict[str, Any]:
    async with app.db.begin() as conn:
        return shapes.strategy(await strategies.copy(conn, me["id"], strategy_id))
