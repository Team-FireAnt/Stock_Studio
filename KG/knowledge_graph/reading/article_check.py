"""기사를 읽은 AI의 답을 코드가 확인한다(명세 5.2) (검증 3, 5, 26, 29, 30).

근거, 종류, 단계가 어긋난 일은 버린다. 글에 없는 이름과 금액은 그 칸만
비운다. 짐작해서 채우지 않는다.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from pydantic import ValidationError

from knowledge_graph.company_names import CompanyDirectory, simplify_name
from knowledge_graph.kinds import SKIP_REASONS, STAGES
from knowledge_graph.reading.amounts import WrittenAmount, find_amounts
from knowledge_graph.reading.answer_shapes import ArticleShape, EventShape
from knowledge_graph.reading.questions import ArticleQuestion
from knowledge_graph.reading.written_text import (
    find_sentence,
    find_written,
    is_day_written,
    is_name_written,
)
from knowledge_graph.readings import FoundName, Reading

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NameBook:
    """우리 목록. `themes`는 줄인 이름마다 테마의 번호다."""

    companies: CompanyDirectory
    themes: Mapping[str, int] = field(default_factory=dict)

    def find_company(self, name: str) -> tuple[int | None, str | None]:
        """찾은 번호, 못 찾았으면 까닭."""
        match = self.companies.find_one(name)
        return (match.companies or (None,))[0], match.reason

    def find_theme(self, name: str) -> tuple[int | None, str | None]:
        number = self.themes.get(simplify_name(name))
        return number, None if number is not None else "우리 목록에 없는 테마"


@dataclass(frozen=True)
class NewKind:
    """맞는 종류가 없을 때 AI가 낸 새 종류."""

    name: str
    meaning: str
    reason: str


@dataclass(frozen=True)
class CheckedAnswer:
    """`skip_reason`이 있으면 뺄 기사다.

    `problems`는 버리거나 비운 것의 까닭, `unknown_names`는 글에는 있는데
    우리 목록에 없는 이름과 까닭이다.
    """

    skip_reason: str | None = None
    readings: tuple[Reading, ...] = ()
    new_kinds: tuple[NewKind, ...] = ()
    problems: tuple[str, ...] = ()
    unknown_names: tuple[tuple[str, str], ...] = ()

    @property
    def is_accepted(self) -> bool:
        return self.skip_reason is not None or bool(self.readings)


def check_article_answer(
    answer: str, question: ArticleQuestion, names: NameBook
) -> CheckedAnswer:
    """받아들일 것이 없으면 `is_accepted`가 거짓이다. 에러를 내지 않는다."""
    try:
        shape = ArticleShape.model_validate_json(answer)
    except ValidationError as error:
        return CheckedAnswer(problems=(_format_shape_error(error),))
    if shape.skip is not None:
        return _check_skip(shape)
    if not shape.events:
        return CheckedAnswer(problems=("events: expected at least one",))
    return _check_events(shape.events, question, names)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _format_shape_error(error: ValidationError) -> str:
    """어느 칸이 틀렸는지만 적는다. 답에 있던 글은 옮기지 않는다."""
    places = [
        ".".join(map(str, item["loc"])) + f" ({item['type']})"
        for item in error.errors()
    ]
    return f"shape: expected the fixed fields but got {', '.join(places)}"


def _check_skip(shape: ArticleShape) -> CheckedAnswer:
    if shape.skip not in SKIP_REASONS:
        return CheckedAnswer(problems=("skip: not one of the eight reasons",))
    if shape.events:
        return CheckedAnswer(problems=("skip: expected no events",))
    return CheckedAnswer(skip_reason=shape.skip)


def _check_events(
    events: Sequence[EventShape], question: ArticleQuestion, names: NameBook
) -> CheckedAnswer:
    check = _EventCheck(question, names)
    readings = [check.read(event) for event in events]
    return CheckedAnswer(
        readings=tuple(item for item in readings if item is not None),
        new_kinds=tuple(check.new_kinds),
        problems=tuple(check.problems),
        unknown_names=tuple(dict.fromkeys(check.unknown_names)),
    )


type _Finder = Callable[[str], tuple[int | None, str | None]]


class _EventCheck:
    """일을 하나씩 확인하면서 버린 까닭을 모은다."""

    def __init__(self, question: ArticleQuestion, names: NameBook) -> None:
        self._question = question
        self._text = question.source_text
        self._names = names
        self._kinds = {kind.name for kind in question.kinds}
        self.new_kinds: list[NewKind] = []
        self.problems: list[str] = []
        self.unknown_names: list[tuple[str, str]] = []

    def read(self, event: EventShape) -> Reading | None:
        """근거, 종류, 단계, 요약이 어긋나면 버린다."""
        evidence = find_written(event.evidence, self._text)
        kind = self._find_kind(event)
        problems = {
            "evidence: not written in the article": evidence is None,
            f"kind: {event.kind!r} is not in the list": kind is None,
            f"stage: {event.stage!r} is not in the list": (
                event.stage not in STAGES
            ),
            "what: expected a summary but it is empty": not event.what.strip(),
        }
        found = [text for text, is_wrong in problems.items() if is_wrong]
        self.problems.extend(found)
        if found or evidence is None or kind is None:
            return None
        return self._create_reading(event, kind, evidence)

    def _find_kind(self, event: EventShape) -> str | None:
        """목록의 종류나 새 종류. 새 종류는 칸이 다 차 있어야 한다."""
        if event.kind is not None:
            return event.kind if event.kind in self._kinds else None
        if event.new_kind is None:
            return None
        parts = (
            event.new_kind.name.strip(),
            event.new_kind.meaning.strip(),
            event.new_kind.reason.strip(),
        )
        if not all(parts):
            return None
        if parts[0] not in self._kinds:
            self.new_kinds.append(NewKind(*parts))
        return parts[0]

    def _create_reading(
        self, event: EventShape, kind: str, evidence: str
    ) -> Reading:
        find_company = self._names.find_company
        counterparty = self._keep_written(event.counterparty, "counterparty")
        partner = None
        if counterparty is not None:
            partner = find_company(counterparty)[0]
        subjects, unlisted = self._find_names(event.companies, find_company)
        others = tuple(name for name in subjects if name.number != partner)
        subjects = others or subjects
        excluded = {partner, *(name.number for name in subjects)}
        mentioned, _ = self._find_names(event.mentioned, find_company)
        amount = self._find_amount(event)
        return Reading(
            kind=kind,
            stage=event.stage,
            summary=event.what.strip(),
            evidence=evidence,
            subjects=subjects,
            mentioned=tuple(
                name for name in mentioned if name.number not in excluded
            ),
            themes=self._find_names(event.themes, self._names.find_theme)[0],
            partners=() if partner is None else (partner,),
            unlisted_names=unlisted,
            people=tuple(
                person
                for person in dict.fromkeys(event.people)
                if is_name_written(person, self._text)
            ),
            happened_on=self._find_day(event),
            amount=None if amount is None else amount.value,
            amount_unit=None if amount is None else amount.unit,
            currency=None if amount is None else amount.currency,
            counterparty=counterparty,
            subject_name=self._keep_written(
                event.subject_name, "subject_name"
            ),
            is_unsure=event.unsure,
        )

    def _keep_written(self, text: str | None, field_name: str) -> str | None:
        """글에 적혀 있지 않으면 그 칸만 비운다."""
        if text is None or not text.strip():
            return None
        written = find_written(text, self._text)
        if written is None:
            self.problems.append(f"{field_name}: not written in the article")
        return written

    def _find_names(
        self, listed: Sequence[str], find: _Finder
    ) -> tuple[tuple[FoundName, ...], tuple[str, ...]]:
        """우리 목록에 있는 것과, 글에는 있는데 목록에 없는 이름."""
        found: dict[int, FoundName] = {}
        unlisted = []
        for name in listed:
            if not is_name_written(name, self._text):
                self.problems.append(f"name: {name!r} is not in the article")
                continue
            number, reason = find(name)
            if number is None:
                self.unknown_names.append((name, reason or ""))
                unlisted.append(name)
                continue
            sentence = find_sentence(name, self._text)
            found.setdefault(number, FoundName(number, sentence))
        return tuple(found.values()), tuple(dict.fromkeys(unlisted))

    def _find_amount(self, event: EventShape) -> WrittenAmount | None:
        if event.amount is None:
            return None
        for written in find_amounts(self._text):
            is_same_currency = event.currency in (None, written.currency)
            if written.value == Decimal(event.amount) and is_same_currency:
                return written
        self.problems.append("amount: not written in the article")
        return None

    def _find_day(self, event: EventShape) -> date | None:
        published_on = self._question.published_on
        if event.date is None:
            return None
        if is_day_written(event.date, published_on, self._text):
            return event.date
        self.problems.append("date: not written in the article")
        return None
