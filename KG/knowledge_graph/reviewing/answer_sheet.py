"""기사 읽기의 정답지(명세 5.7). 사람과 파일로 주고받는다.

진짜 기사의 제목이 들어 있어서 공개 저장소에 올리지 않는다.
"""

from pathlib import Path
from typing import Annotated

from pydantic import ConfigDict, Field, TypeAdapter

from knowledge_graph.people_files import read_people_file
from knowledge_graph.reading.answer_shapes import StrictShape

# 명세 5.7의 1번 [시작]. 파라미터의 표(명세 13절)에는 없는 숫자다.
BUNDLE_SIZE = 30
HELD_BACK_COUNT = 10


class SheetShape(StrictShape):
    model_config = ConfigDict(frozen=True)


class SheetEvent(SheetShape):
    """기사에 적힌 일 하나. 맞았는지 볼 칸만 둔다."""

    kind: str
    stage: str
    companies: tuple[str, ...] = ()
    themes: tuple[str, ...] = ()


class SheetAnswer(SheetShape):
    """`skip`이 있으면 뺄 기사다. 둘 다 비었으면 아무것도 읽지 못한 것이다."""

    skip: str | None = None
    events: tuple[SheetEvent, ...] = ()


class SheetArticle(SheetShape):
    """`right`는 사람이 고친 맞는 답이다.

    `readings`는 프로그램이 읽은 것이다. 맨 앞이 처음 본 때의 것이고, 달라질
    때마다 뒤에 붙는다. `is_held_back`이면 규칙을 고칠 때 보지 않는다.
    """

    article: int
    title: str
    link: str | None
    is_held_back: bool
    right: SheetAnswer
    readings: Annotated[tuple[SheetAnswer, ...], Field(min_length=1)]


class SheetBundle(SheetShape):
    """`checked_by`가 비어 있으면 아직 아무도 고치지 않은 초안이다."""

    number: int
    checked_by: str | None
    articles: tuple[SheetArticle, ...]


class AnswerSheet(SheetShape):
    bundles: tuple[SheetBundle, ...] = ()


def read_answer_sheet(path: Path) -> AnswerSheet:
    """파일이 없으면 빈 정답지다."""
    if not path.exists():
        return AnswerSheet()
    return read_people_file(path, TypeAdapter(AnswerSheet), "an answer sheet")


def write_answer_sheet(path: Path, sheet: AnswerSheet) -> None:
    """쓰다가 꺼져도 앞의 정답지가 남는다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    written = path.with_suffix(".tmp")
    written.write_text(sheet.model_dump_json(indent=2), encoding="utf-8")
    written.replace(path)
