"""같은 일인지 묻는 질문의 답을 확인한다(명세 5.4의 4번) (검증 5)."""

from dataclasses import dataclass

from pydantic import ValidationError

from knowledge_graph.reading.answer_shapes import SameEventShape
from knowledge_graph.reading.questions import SameEventQuestion
from knowledge_graph.reading.written_text import find_written


@dataclass(frozen=True)
class SameEventAnswer:
    """`problem`이 있으면 믿지 못할 답이다. 그때는 같지 않은 것으로 본다."""

    is_same: bool
    problem: str | None = None


def check_same_event_answer(
    answer: str, question: SameEventQuestion
) -> SameEventAnswer:
    """"예"이고 근거 문장이 양쪽 글에 그대로 있을 때만 같은 일이다."""
    try:
        shape = SameEventShape.model_validate_json(answer)
    except ValidationError:
        return SameEventAnswer(False, "shape: expected the fixed fields")
    if shape.same != "예":
        return SameEventAnswer(False)
    is_written = (
        find_written(shape.evidence_new or "", question.new_text) is not None
        and find_written(shape.evidence_known or "", question.known_text)
        is not None
    )
    if not is_written:
        return SameEventAnswer(False, "evidence: not written on both sides")
    return SameEventAnswer(True)
