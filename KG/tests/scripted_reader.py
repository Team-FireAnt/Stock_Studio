"""시험에서 AI를 흉내 낸다. 정해 둔 글자를 그대로 답한다."""

import json
from collections.abc import Mapping, Sequence
from typing import Any

from knowledge_graph.errors import ReaderError
from knowledge_graph.reading.article_reader import ReaderAnswer
from knowledge_graph.reading.questions import (
    ArticleQuestion,
    SameEventQuestion,
)

SCRIPTED_MODEL = "scripted"


class ScriptedReader:
    """제목이나, 제목과 읽은 글마다 답을 정해 둔다. 없으면 답하지 않는다."""

    models = (SCRIPTED_MODEL,)

    def __init__(self) -> None:
        self._answers: dict[tuple[str, str | None], str] = {}
        self._same: list[tuple[str, str]] = []
        self.asked: list[ArticleQuestion | SameEventQuestion] = []

    def set_events(
        self,
        title: str,
        events: Sequence[Mapping[str, Any]],
        read_from: str | None = None,
    ) -> None:
        answer = {"skip": None, "events": list(events)}
        self.set_answer(title, json.dumps(answer), read_from)

    def set_skip(
        self, title: str, reason: str, read_from: str | None = None
    ) -> None:
        answer = {"skip": reason, "events": []}
        self.set_answer(title, json.dumps(answer), read_from)

    def set_answer(
        self, title: str, answer: str, read_from: str | None = None
    ) -> None:
        """모양이 틀린 답도 정해 둘 수 있다."""
        self._answers[title, read_from] = answer

    def set_same(self, first: str, second: str) -> None:
        """두 문장이 양쪽 글에 하나씩 있으면 같은 일이라고 답한다."""
        self._same += [(first, second), (second, first)]

    def read_article(self, question: ArticleQuestion) -> ReaderAnswer:
        self.asked.append(question)
        title = question.title
        for key in ((title, question.read_from), (title, None)):
            if key in self._answers:
                return ReaderAnswer(self._answers[key], SCRIPTED_MODEL)
        raise ReaderError(f"scripted: expected an answer for {title}")

    def compare_events(self, question: SameEventQuestion) -> ReaderAnswer:
        self.asked.append(question)
        answer = {"same": "모름", "evidence_new": None, "evidence_known": None}
        for new, known in self._same:
            if new in question.new_text and known in question.known_text:
                answer = {
                    "same": "예",
                    "evidence_new": new,
                    "evidence_known": known,
                }
        return ReaderAnswer(json.dumps(answer), SCRIPTED_MODEL)


def create_event(evidence: str, **changes: Any) -> dict[str, Any]:
    """AI가 채우는 칸(명세 5.2). 바꿀 칸만 준다."""
    event = {
        "companies": [],
        "mentioned": [],
        "themes": [],
        "people": [],
        "date": None,
        "what": evidence,
        "kind": "계약",
        "new_kind": None,
        "stage": "확정",
        "amount": None,
        "currency": None,
        "counterparty": None,
        "subject_name": None,
        "unsure": False,
        "evidence": evidence,
    }
    return {**event, **changes}
