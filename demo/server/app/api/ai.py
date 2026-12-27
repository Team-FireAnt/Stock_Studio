"""AI: 말을 코드로 옮기기, 종목 질문에 답하기."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..services import Services, services
from .values import Source, Word

router = APIRouter()


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=20_000)


class Option(BaseModel):
    label: str = Field(max_length=5_000)
    message: str = Field(max_length=5_000)


class Question(BaseModel):
    id: Word
    text: str = Field(max_length=5_000)
    options: list[Option] = Field([], max_length=30)


class StrategyIn(BaseModel):
    message: str = Field(max_length=2_500)  # 화면에는 2,000자까지 쓴다. 보기의 문장은 그 말에 몇 마디를 더한 것이다
    source: Source = ""  # 지금 편집기에 있는 코드
    symbol: Word | None = None  # 차트에 띄운 종목
    history: list[ChatTurn] = Field([], max_length=50)
    asked: list[Question] = Field([], max_length=30)  # 바로 앞의 답이 되물은 것


class AskIn(BaseModel):
    symbol: Word
    question: str = Field(max_length=500)


@router.post("/ai/strategy")
def strategy(body: StrategyIn, svc: Services = Depends(services)) -> dict[str, Any]:
    if not body.message.strip():
        raise HTTPException(422, "무엇을 하고 싶은지 적어 주세요.")
    history, asked = [(t.role, t.text) for t in body.history], [q.model_dump() for q in body.asked]
    return svc.ai.strategy(body.message, body.source, body.symbol, history, asked)


@router.post("/ai/ask")
def ask(body: AskIn, svc: Services = Depends(services)) -> dict[str, Any]:
    if body.symbol not in svc.universe:
        raise HTTPException(404, f"{body.symbol} 종목이 없어요. 종목코드를 확인해 주세요.")
    if not body.question.strip():
        raise HTTPException(422, "무엇이 궁금한지 적어 주세요.")
    return svc.ai.ask(body.symbol, body.question)
