"""AI가 채우는 칸(명세 5.2). 칸이 다르거나 모자라면 받지 않는다."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict


class StrictShape(BaseModel):
    """모르는 칸이나 다른 형(숫자 칸의 글자 등)이 있으면 틀린 답이다."""

    model_config = ConfigDict(extra="forbid", strict=True)


class NewKindShape(StrictShape):
    name: str
    meaning: str
    reason: str


class EventShape(StrictShape):
    companies: list[str]
    mentioned: list[str]
    themes: list[str]
    people: list[str]
    date: date | None
    what: str
    kind: str | None
    new_kind: NewKindShape | None
    stage: str
    amount: int | float | None
    currency: str | None
    counterparty: str | None
    subject_name: str | None
    unsure: bool
    evidence: str


class ArticleShape(StrictShape):
    skip: str | None
    events: list[EventShape]


class SameEventShape(StrictShape):
    same: Literal["예", "아니오", "모름"]
    evidence_new: str | None
    evidence_known: str | None
