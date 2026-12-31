"""회사 명단을 주고 처음 짓는 것과, 지으면서 AI에게 묻는 것 (검증 1, 5, 29).

진짜 AI 대신 정해 둔 답을 쓴다. 바깥 서버를 부르지 않는다.
"""

import json
from collections.abc import Iterator, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from kit import (
    COMPANIES,
    CONTRACT_TITLE,
    OPENED_AT,
    MovableClock,
    create_contract_fields,
)
from psycopg import Connection
from scripted_reader import ScriptedReader, create_event

from knowledge_graph import rebuild as program
from knowledge_graph.building.people_choices import Choice
from knowledge_graph.clock import now
from knowledge_graph.errors import GraphError
from knowledge_graph.kinds import EVENT_KINDS
from knowledge_graph.moments import HOUR
from knowledge_graph.parameters import Parameters
from knowledge_graph.prices.daily_prices import FixedPrices
from knowledge_graph.reading.questions import ArticleQuestion
from knowledge_graph.reading.reader_choice import choose_reader
from knowledge_graph.reading.stored_answers import StoredAnswerReader
from knowledge_graph.rebuild import rebuild
from knowledge_graph.reviewing.choice_commands import set_parameter
from knowledge_graph.source_rows import Article, Disclosure, ListedCompany
from knowledge_graph.sources.company_file import read_company_file
from knowledge_graph.sources.source_store import (
    save_articles,
    save_disclosures,
)
from knowledge_graph.storage.database import connect_database

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@pytest.fixture
def connection(empty_url: str, clock: MovableClock) -> Iterator[Connection]:
    clock.set(OPENED_AT)
    with connect_database(empty_url) as opened:
        yield opened


@pytest.fixture
def reader(monkeypatch: pytest.MonkeyPatch) -> ScriptedReader:
    """`--ask`를 붙였을 때만 새로 묻는다."""
    made = ScriptedReader()

    def choose(is_sample: bool, is_asking: bool, _: Parameters) -> object:
        assert not is_sample
        return made if is_asking else StoredAnswerReader(made.models)

    monkeypatch.setattr(program, "choose_reader", choose)
    return made


def test_v5_first_build_shows_the_ai_every_kind(
    connection: Connection, reader: ScriptedReader, tmp_path: Path
) -> None:
    """아무것도 짓지 않은 DB에서도 종류의 목록을 보여 주고, 한 번만 묻는다."""
    _receive(connection, reader)
    companies = read_company_file(_write_companies(tmp_path, COMPANIES))
    rebuild(connection, FixedPrices(), companies, is_asking=True)
    asked = [item for item in reader.asked if isinstance(item, ArticleQuestion)]
    assert sorted(item.title for item in asked) == sorted(_TITLES)
    names = [kind.name for kind in EVENT_KINDS]
    for question in asked:
        assert [kind.name for kind in question.kinds] == names
    assert _read_subjects(connection) == [
        ("가상기계", "투자·증설"),
        ("가상소재", "계약"),
        ("가상화학", "사고"),
    ]


def test_v1_building_again_gives_the_same_without_asking(
    connection: Connection, reader: ScriptedReader
) -> None:
    """받아 둔 답만으로 똑같이 짓는다. 회사 명단도 다시 주지 않는다."""
    _receive(connection, reader)
    rebuild(connection, FixedPrices(), COMPANIES, is_asking=True)
    before, count = _read_subjects(connection), len(reader.asked)
    rebuild(connection, FixedPrices())
    assert _read_subjects(connection) == before
    assert len(reader.asked) == count


def test_failed_question_is_asked_again_next_time(
    connection: Connection, reader: ScriptedReader
) -> None:
    """AI가 답하지 않은 기사는 읽지 않은 채로 두고 나머지를 짓는다."""
    _receive(connection, reader)
    event = create_event("늦은 소식", companies=[])
    _receive_article(connection, "늦은 소식", 9)
    rebuild(connection, FixedPrices(), COMPANIES, is_asking=True)
    assert len(_read_subjects(connection)) == 3
    reader.set_events("늦은 소식", [event])
    rebuild(connection, FixedPrices(), is_asking=True)
    query = "SELECT count(DISTINCT article_id) FROM 지식.event_sources"
    assert connection.execute(query).fetchone() == (3,)


def test_rebuild_follows_what_people_have_set(
    connection: Connection, reader: ScriptedReader, clock: MovableClock
) -> None:
    """한 번에 하나씩, 답하지 않으면 한 번만 묻기로 했다."""
    _receive(connection, reader)
    rebuild(connection, FixedPrices(), COMPANIES, is_asking=True)
    for name in ("reader_worker_count", "reader_give_up_count"):
        set_parameter(connection, name, "1", Choice("사람", "까닭"))
    clock.skip(1)
    _receive_article(connection, "답이 없는 소식", 9)
    event = create_event("답이 있는 소식", companies=[])
    reader.set_events("답이 있는 소식", [event])
    _receive_article(connection, "답이 있는 소식", 10)
    rebuild(connection, FixedPrices(), is_asking=True)
    asked = [item for item in reader.asked if isinstance(item, ArticleQuestion)]
    assert [item.title for item in asked].count("답이 없는 소식") == 1


def test_v29_added_company_is_linked_from_the_start(
    connection: Connection, tmp_path: Path
) -> None:
    """명단에 없던 회사와의 계약도, 회사를 더하면 처음 안 때부터 이어진다."""
    _save_disclosure(connection, "dart", buyer="가상새회사")
    rebuild(connection, FixedPrices(), COMPANIES)
    assert _read_relations(connection) == []
    added = ListedCompany("990070", "가상새회사", "Made-up New", "KOSDAQ")
    renamed = replace(COMPANIES[0], name="가상소재홀딩스")
    path = _write_companies(tmp_path, [added, renamed])
    rebuild(connection, FixedPrices(), read_company_file(path))
    [(seller, buyer, known_at)] = _read_relations(connection)
    assert (seller, buyer) == ("가상소재홀딩스", "가상새회사")
    assert known_at < now() - HOUR
    count = "SELECT count(*) FROM 지식.companies WHERE code IS NOT NULL"
    assert connection.execute(count).fetchone() == (len(COMPANIES) + 1,)


def test_build_without_companies_is_refused(connection: Connection) -> None:
    with pytest.raises(GraphError, match="give them with --companies"):
        rebuild(connection, FixedPrices())


def test_wrong_company_file_is_refused(tmp_path: Path) -> None:
    """짓거나 묻기 전에 어느 줄의 어느 칸인지 알린다."""
    path = tmp_path / "companies.json"
    good = {"code": "990070", "name": "가상새회사", "market": "KOSDAQ"}
    path.write_text(json.dumps([good]), encoding="utf-8")
    assert read_company_file(path) == [
        ListedCompany("990070", "가상새회사", None, "KOSDAQ")
    ]
    for changes, place in (
        ({"code": "99007"}, "1.code"),
        ({"code": 990070}, "1.code"),
        ({"market": "코스닥"}, "1.market"),
        ({"english": "New"}, "1.english"),
    ):
        path.write_text(json.dumps([good, good | changes]), encoding="utf-8")
        with pytest.raises(GraphError, match=place):
            read_company_file(path)
    path.unlink()
    with pytest.raises(GraphError, match="but no file"):
        read_company_file(path)


def test_asking_without_key_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """묻지 않고 지은 것을 물어서 지은 줄 알지 않게 한다."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    with pytest.raises(GraphError, match="ANTHROPIC_API_KEY for --ask"):
        choose_reader(False, True, Parameters())
    reader = choose_reader(False, False, Parameters())
    assert isinstance(reader, StoredAnswerReader)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_TITLES = ("가상기계, 새 공장 짓는다", "가상화학 공장에 불")


def _receive(connection: Connection, reader: ScriptedReader) -> None:
    """공시 하나와 기사 둘. 내용은 모두 지어냈다."""
    _save_disclosure(connection, "dart", buyer="가상전자")
    names, kinds = ("가상기계", "가상화학"), ("투자·증설", "사고")
    for place, title in enumerate(_TITLES):
        event = create_event(
            title, companies=[names[place]], kind=kinds[place]
        )
        reader.set_events(title, [event])
        _receive_article(connection, title, place)


def _save_disclosure(
    connection: Connection, source: str, buyer: str
) -> None:
    moment = OPENED_AT - 24 * HOUR
    disclosure = Disclosure(
        id="made-up-1",
        source=source,
        company_code=COMPANIES[0].code,
        title=CONTRACT_TITLE,
        published_at=moment,
        received_at=moment,
        fields=tuple(create_contract_fields(buyer=buyer).items()),
        link="https://example.com/disclosures/1",
        is_live=False,
    )
    save_disclosures(connection, [disclosure])


def _receive_article(connection: Connection, title: str, place: int) -> None:
    moment = OPENED_AT - (20 - place) * HOUR
    article = Article(
        source="ls",
        source_id=f"made-up-{place}",
        published_at=moment,
        received_at=moment,
        title=title,
        summary=None,
        press=None,
        link=None,
        codes=(),
        is_live=False,
    )
    save_articles(connection, [article])


def _write_companies(folder: Path, companies: Sequence[ListedCompany]) -> Path:
    path = folder / "companies.json"
    listed = [vars(company) for company in companies]
    path.write_text(json.dumps(listed, ensure_ascii=False), encoding="utf-8")
    return path


def _read_subjects(connection: Connection) -> list[tuple]:
    """사건의 주인공과 종류."""
    return connection.execute(
        "SELECT DISTINCT c.name, k.name FROM 지식.event_links l "
        "JOIN 지식.companies c ON c.id = l.company_id "
        "JOIN 지식.events e ON e.event_id = l.event_id "
        "JOIN 지식.event_kinds k ON k.id = e.kind_id "
        "WHERE l.role = 'subject' ORDER BY 1, 2"
    ).fetchall()


def _read_relations(connection: Connection) -> list[tuple]:
    return connection.execute(
        "SELECT a.name, b.name, "
        "(extract(epoch FROM r.known_at) * 1000000)::bigint "
        "FROM 지식.relations r "
        "JOIN 지식.companies a ON a.id = r.from_company_id "
        "JOIN 지식.companies b ON b.id = r.to_company_id"
    ).fetchall()
