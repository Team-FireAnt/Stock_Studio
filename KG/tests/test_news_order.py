"""회사 화면의 소식은 연관 점수와 기사 수로 늘어놓는다 (검증 1, 2, 16, 17)."""

from typing import Any

import numpy as np
import pytest
from conftest import open_client
from fastapi.testclient import TestClient
from kit import CONTRACT_TITLE, BuildKit, create_contract_fields
from scripted_reader import create_event

from knowledge_graph.building.people_choices import Choice, save_approved
from knowledge_graph.clock import now
from knowledge_graph.graph.edges import COMPANY, EVENT, Edge, Node
from knowledge_graph.graph.event_edges import find_related_news
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.news_scores import calculate_news_scores
from knowledge_graph.graph.surroundings import find_surroundings
from knowledge_graph.moments import DAY, SECOND, format_moment
from knowledge_graph.prices.daily_prices import FixedPrices
from knowledge_graph.scores.attention import count_articles

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

CENTER = "company:990010"
CHOICE = Choice("김가상", "시험에서 고름")
WEIGHT = "news_relatedness_weight"


def test_v16_big_news_comes_before_small_recent_news(kit: BuildKit) -> None:
    """큰 소식 뒤에 작은 소식이 여섯 번 와도 큰 소식이 맨 앞이다."""
    _set(kit, news_full_article_count=10, news_min_score=0.0)
    _receive_news(kit, "가상소재", "새 공장", 9)
    for i in range(6):
        _receive_news(kit, "가상소재", f"봉사활동 {i}회", 1)
    found = _list_summaries(kit, "가상소재", "subject")
    assert found[0] == "새 공장"
    # 점수가 같으면 최근 것이 먼저다
    assert found[1:] == [f"봉사활동 {i}회" for i in reversed(range(6))]


def test_screen_cuts_news_by_score_and_not_by_count(kit: BuildKit) -> None:
    _set(kit, news_full_article_count=3, news_min_score=0.9)
    for i in range(7):
        _receive_news(kit, "가상소재", f"새 공장 {i}호", 3)
    _receive_news(kit, "가상소재", "봉사활동", 1)
    with open_client(kit.url, FixedPrices(())) as client:
        first = _ask(client, now())
        more = _ask(client, now(), kind="subject", limit=100)
    assert len(first["edges"]) == 7
    assert "봉사활동" not in _list_names(first)
    assert first["counts"]["subject"] == len(more["edges"]) == 8
    assert _list_names(more)[-1] == "봉사활동"


def test_disclosure_is_not_pushed_behind_small_news(kit: BuildKit) -> None:
    _set(kit, news_full_article_count=10)
    _receive_news(kit, "가상소재", "새 공장", 9)
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
    kit.run()
    _receive_news(kit, "가상소재", "봉사활동", 1)
    edges = _find_edges(kit, "가상소재", "subject")
    counts = [count_articles(kit.graph, [_get_event(e)], now()) for e in edges]
    assert counts == [9, 0, 1]


def test_news_of_related_company_reaches_center(kit: BuildKit) -> None:
    """고객사의 큰 소식만 온다. 이어지지 않은 회사의 것은 커도 안 온다."""
    _set(kit, news_full_article_count=3, news_min_score=0.9)
    _connect(kit, "가상전자", "30,000,000,000")
    _receive_news(kit, "가상전자", "공장 화재", 3)
    _receive_news(kit, "가상전자", "봉사활동", 1)
    _receive_news(kit, "가상항공", "새 노선", 3)
    with open_client(kit.url, FixedPrices(())) as client:
        answer = _ask(client, now())
    related = [e for e in answer["edges"] if e["kind"] == "related"]
    names = {node["id"]: node["name"] for node in answer["nodes"]}
    assert [names[edge["from"]] for edge in related] == ["공장 화재"]
    assert related[0]["to"] == CENTER
    assert related[0]["strength"] > 0
    assert answer["counts"]["related"] == 1


def test_v17_weight_changes_order_from_its_day_only(kit: BuildKit) -> None:
    """가까운 회사의 작은 소식과 먼 회사의 큰 소식이 비율에 따라 뒤집힌다."""
    _set(kit, news_full_article_count=10, news_min_score=0.0)
    _connect(kit, "가상전자", "15,000,000,000")
    _connect(kit, "가상화학", "3,000,000,000")
    _receive_news(kit, "가상전자", "작은 소식", 1)
    _receive_news(kit, "가상화학", "큰 소식", 10)
    before = now()
    kit.clock.skip(60)
    _set(kit, **{WEIGHT: 0.9})
    kit.clock.skip(60)
    names = ["작은 소식", "큰 소식"]
    assert _list_related(kit, now(), names) == names
    assert _list_related(kit, before, names) == names[::-1]


def test_v1_past_order_uses_only_articles_known_then(kit: BuildKit) -> None:
    _set(kit, news_full_article_count=10)
    _receive_news(kit, "가상소재", "새 공장", 2)
    _receive_news(kit, "가상소재", "새 제품", 3)
    before = now()
    kit.clock.skip(60)
    _add_articles(kit, "가상소재", "새 공장", range(2, 9))
    assert _list_summaries(kit, "가상소재", "subject") == ["새 공장", "새 제품"]
    past = _list_summaries(kit, "가상소재", "subject", before)
    assert past == ["새 제품", "새 공장"]


def test_v16_changes_follow_articles_and_rules(kit: BuildKit) -> None:
    """기사가 늘어 연관된 소식이 나타나고, 기준이 높아져 사라진다."""
    first = now()
    _set(kit, news_full_article_count=3, news_min_score=0.9)
    _connect(kit, "가상전자", "30,000,000,000")
    moments = [now()]
    for count in range(3):
        kit.clock.skip(60)
        _add_articles(kit, "가상전자", "공장 화재", [count])
        moments.append(now())
    kit.clock.skip(60)
    _set(kit, news_full_article_count=50)
    kit.clock.skip(2)
    moments.append(now())
    seen = []
    with open_client(kit.url, FixedPrices(())) as client:
        for last in moments:
            answer = _ask(client, last, limit=50)
            values = {
                "id": CENTER,
                "from": format_moment(first),
                "to": format_moment(last + SECOND),
            }
            log = client.get("/graph/changes", params=values).json()
            edges = _apply(log)
            assert edges == {_find_key(edge) for edge in answer["edges"]}
            seen.append(any(kind == "related" for *_, kind in edges))
    assert seen == [False, False, False, True, False]


def test_v23_outdated_scores_are_not_used(kit: BuildKit) -> None:
    """이은 회사가 바뀌고 아직 다시 셈하지 않았으면 그 점수로 잇지 않는다."""
    _set(kit, news_min_score=0.0)
    _connect(kit, "가상전자", "30,000,000,000")
    _receive_news(kit, "가상전자", "공장 화재", 1)
    graph, at = kit.graph, now()
    center = Node(COMPANY, kit.find_place("가상소재"))
    [edge] = find_related_news(graph, center, at)
    links = graph.event_links
    last = int(links.find_rows("event", _get_event(edge), at)[-1])
    row = {name: links[name][last] for name in links.table.names}
    links.add(
        {
            **row,
            "company": kit.find_place("가상항공"),
            "seq": graph.last_change + 1,
            "known_at": at,
            "starts_at": at,
            "ends_at": at + DAY,
            "is_active": True,
        }
    )
    assert find_related_news(graph, center, at) == []
    assert find_related_news(graph, center, at - 1) == [edge]


@pytest.mark.parametrize("weight", [0.0, 0.3, 1.0])
def test_scores_match_rules_followed_one_by_one(
    kit: BuildKit, weight: float
) -> None:
    """한꺼번에 셈한 것이 식을 그대로 따라간 것과 같다. 베낀 기사도 있다."""
    _set(kit, **{WEIGHT: weight}, news_full_article_count=7)
    _receive_news(kit, "가상소재", "새 공장", 4)
    kit.receive_article("가상소재 새 공장 소식 0…", "새 공장 본문 0")
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
    kit.run()
    graph, at = kit.graph, now()
    events = np.unique(graph.events["event"]).astype(np.int64)
    relatedness = np.linspace(0.1, 0.9, len(events))
    found = calculate_news_scores(graph, events, relatedness, at)
    expected = [
        weight * value + (1 - weight) * _measure_size(graph, event, at)
        for event, value in zip(events.tolist(), relatedness, strict=True)
    ]
    assert found.tolist() == pytest.approx(expected)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _set(kit: BuildKit, **values: Any) -> None:
    save_approved(kit.workspace, (), values, CHOICE)


def _receive_news(
    kit: BuildKit, company: str, what: str, count: int
) -> None:
    """같은 일을 다룬 기사 `count`개."""
    _add_articles(kit, company, what, range(count))


def _add_articles(
    kit: BuildKit, company: str, what: str, numbers: range | list[int]
) -> None:
    """글이 서로 달라 베낀 기사가 아니고, AI는 모두 같은 일이라고 답한다."""
    kit.reader.set_same(what, what)
    for number in numbers:
        title = f"{company} {what} 소식 {number}"
        words = _make_words(title)
        event = create_event(
            title, companies=[company], kind="투자·증설", what=what
        )
        kit.reader.set_events(title, [event])
        kit.receive_article(title, f"{title} {words}")
        kit.run()


def _make_words(seed: str) -> str:
    """제목마다 전혀 다른 글자."""
    random = np.random.default_rng(list(seed.encode()))
    letters = random.integers(ord("가"), ord("힣"), 200).tolist()
    return "".join(chr(letter) for letter in letters)


def _connect(kit: BuildKit, buyer: str, amount: str) -> None:
    """가상소재가 그 회사에 판다. 금액이 클수록 굵게 이어진다."""
    fields = create_contract_fields(amount, buyer)
    kit.receive_disclosure(CONTRACT_TITLE, fields)
    kit.run()


def _find_edges(
    kit: BuildKit, company: str, kind: str, at: int | None = None
) -> tuple[Edge, ...]:
    center = Node(COMPANY, kit.find_place(company))
    moment = now() if at is None else at
    return find_surroundings(kit.graph, center, moment).edges[kind]


def _get_event(edge: Edge) -> int:
    assert edge.start.type == EVENT
    return edge.start.number


def _list_summaries(
    kit: BuildKit, company: str, kind: str, at: int | None = None
) -> list[str]:
    edges = _find_edges(kit, company, kind, at)
    return [_read_summary(kit, _get_event(edge)) for edge in edges]


def _read_summary(kit: BuildKit, event: int) -> str:
    query = "SELECT summary FROM 지식.events WHERE event_id = %s ORDER BY seq"
    return kit.fetch_value(query, event)


def _list_related(kit: BuildKit, at: int, names: list[str]) -> list[str]:
    found = _list_summaries(kit, "가상소재", "related", at)
    return [name for name in found if name in names]


def _measure_size(graph: Graph, event: int, at: int) -> float:
    parameters = graph.parameters.find(at)
    count = count_articles(graph, [event], at)
    size = np.log(1 + count) / np.log(1 + parameters.news_full_article_count)
    sources = graph.event_sources
    rows = sources.find_rows("event", event, at)
    has_disclosure = not sources["is_article"][rows].all()
    least = parameters.news_disclosure_size if has_disclosure else 0
    return max(min(size, 1), least)


def _ask(client: TestClient, at: int, **values: int | str) -> dict:
    values = {"id": CENTER, "at": format_moment(at + SECOND), **values}
    response = client.get("/graph", params=values)
    assert response.status_code == 200, response.text
    return response.json()


def _list_names(answer: dict) -> list[str]:
    return [node["name"] for node in answer["nodes"]]


def _apply(log: dict) -> set[tuple[str, str, str]]:
    edges = {_find_key(edge) for edge in log["start"]["edges"]}
    for change in log["changes"]:
        if "edge" not in change:
            continue
        key = _find_key(change["edge"])
        if change["do"] == "remove":
            edges.remove(key)
        else:
            edges.add(key)
    return edges


def _find_key(edge: dict) -> tuple[str, str, str]:
    return edge["from"], edge["to"], edge["kind"]

