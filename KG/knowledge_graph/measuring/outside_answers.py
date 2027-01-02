"""사람이 바깥 AI(GPT)에게 물어 온 답을 읽는다(명세 8.3의 3번) (검증 1).

여기서는 바깥 AI를 부르지 않는다. 제목을 파일로 써 주면 사람이 묻고, 받은
답을 파일로 두면 읽는다.
"""

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from psycopg import Connection

from knowledge_graph.company_names import (
    CompanyDirectory,
    NamedCompany,
    read_aliases,
)
from knowledge_graph.errors import GraphError
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.nodes import Company
from knowledge_graph.measuring.contest import ContestEvent, Picks
from knowledge_graph.moments import format_moment
from knowledge_graph.storage.event_titles import (
    EventTitle,
    read_event_titles,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 우리 목록에 없는 회사. 지어낸 회사일 수 있어 틀린 답으로 센다.
WRONG_COMPANY = -1


@dataclass(frozen=True)
class OutsidePicks:
    """`picks`는 사건의 번호마다 고른 회사의 자리다.

    `trained_until`은 그 AI가 배운 마지막 날이다. 그 뒤에 나온 것만 센다.
    """

    model: str
    trained_until: date
    picks: Mapping[int, Picks]


def write_titles(
    connection: Connection,
    events: Sequence[ContestEvent],
    pick_count: int,
    path: Path,
) -> int:
    """물어볼 제목을 파일로 쓰고 몇 개인지 돌려준다.

    LS와 네이버의 기사는 AI에 넣어도 되는지 답을 받지 못해(명세 15절) 뺀다.
    """
    firsts = _find_first_titles(connection, events)
    titles = [
        {
            "source": title.source,
            "published_at": format_moment(title.published_at),
            "company": title.company,
            "title": title.title,
        }
        for title in firsts
        if title.site in _ALLOWED_SITES
    ]
    content = {
        "question": _QUESTION.format(count=pick_count),
        "answer_shape": _ANSWER_SHAPE,
        "titles": titles,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return len(titles)


def read_outside_picks(
    connection: Connection, graph: Graph, path: Path
) -> OutsidePicks | None:
    """답 파일이 없으면 None이다. 겨루지 않은 것으로 적는다."""
    if not path.exists():
        return None
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
        answers = {
            answer["source"]: tuple(answer["companies"])
            for answer in content["answers"]
        }
        model = str(content["model"])
        trained_until = date.fromisoformat(content["trained_until"])
    except (KeyError, TypeError, ValueError) as error:
        raise GraphError(
            f"{path}: expected {_ANSWER_SHAPE} but got {error!r}"
        ) from error
    directory = _create_directory(graph.companies.nodes)
    return OutsidePicks(
        model=model,
        trained_until=trained_until,
        picks={
            event: _find_companies(graph, directory, names)
            for event, names in _find_events(connection, answers, path)
        },
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_ALLOWED_SITES = ("dart", "sample")
_QUESTION = (
    "아래는 한국 상장사의 공시 제목이다. 검색하지 말고 아는 것만으로, 제목마다 "
    "그 회사를 빼고 그날 주가가 크게 움직일 만한 한국 상장사를 {count}곳씩 "
    "골라 줘. 회사 이름은 한국거래소에 올라 있는 그대로 적어 줘."
)
_ANSWER_SHAPE = (
    '{"model": "...", "trained_until": "YYYY-MM-DD", "answers": '
    '[{"source": "disclosure:...", "companies": ["...", ...]}]}'
)


def _find_first_titles(
    connection: Connection, events: Sequence[ContestEvent]
) -> list[EventTitle]:
    """사건마다 맨 먼저 나온 것. 준 순서대로다."""
    firsts: dict[int, EventTitle] = {}
    for title in read_event_titles(connection):
        firsts.setdefault(title.event, title)
    return [
        firsts[event.number] for event in events if event.number in firsts
    ]


def _create_directory(companies: Sequence[Company]) -> CompanyDirectory:
    """번호 대신 자리를 준다. 해외 회사는 고를 수 있는 곳이 아니다."""
    aliases = read_aliases()
    return CompanyDirectory(
        NamedCompany(
            place,
            (
                company.name,
                company.name_en or company.name,
            ),
            tuple(aliases.get(company.code, ())),
        )
        for place, company in enumerate(companies)
        if company.code is not None
    )


def _find_events(
    connection: Connection, answers: Mapping[str, Any], path: Path
) -> Iterable[tuple[int, Sequence[str]]]:
    """답한 제목이 붙은 사건. 답이 여럿이면 먼저 나온 제목의 것이다."""
    titles = read_event_titles(connection)
    unknown = sorted(set(answers) - {title.source for title in titles})
    if unknown:
        raise GraphError(
            f"{path}: expected sources that belong to an event but got "
            f"{unknown[:5]}"
        )
    found: dict[int, Sequence[str]] = {}
    for title in titles:
        if title.source in answers:
            found.setdefault(title.event, answers[title.source])
    return found.items()


def _find_companies(
    graph: Graph, directory: CompanyDirectory, names: Sequence[str]
) -> Picks:
    """이름 대신 종목코드를 적은 것도 받는다."""
    return tuple(_find_company(graph, directory, str(name)) for name in names)


def _find_company(
    graph: Graph, directory: CompanyDirectory, name: str
) -> int:
    place = graph.companies.find_by_code(name)
    if place is not None:
        return place
    companies = directory.find_one(name).companies
    return companies[0] if companies else WRONG_COMPANY
