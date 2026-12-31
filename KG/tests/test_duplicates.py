"""같은 기사를 여러 번 세지 않는다 (검증 6, 23)."""

from kit import BuildKit
from scripted_reader import create_event

from knowledge_graph.clock import now
from knowledge_graph.graph.edges import EVENT, Node
from knowledge_graph.graph.event_lookup import find_subjects
from knowledge_graph.graph.node_details import find_detail
from knowledge_graph.moments import DAY, SECOND
from knowledge_graph.parameters import Parameters
from knowledge_graph.reading.duplicates import calculate_similarity
from knowledge_graph.sources.source_store import save_articles
from knowledge_graph.storage.source_reader import read_articles

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

TITLE = "가상소재, 새 공장 짓는다"
BODY = "가상소재가 가상도시에 새 공장을 짓는다고 밝혔다. 내년 봄에 시작한다."
OTHER_TITLE = "새 공장 소식 이어져"
OTHER_BODY = "가상화학이 가상바다에 새 공장을 짓는다. 가상소재와는 다른 일이다."


def test_v6_same_article_is_saved_once(kit: BuildKit) -> None:
    _set_factory_answer(kit)
    number = kit.receive_article(TITLE, BODY)
    kit.run()
    (article,) = read_articles(kit.connection, [number])
    save_articles(kit.connection, [article, article])
    kit.clock.skip(60)
    kit.run()
    assert kit.fetch_value("SELECT count(*) FROM 원본.articles") == 1
    assert kit.fetch_value("SELECT count(*) FROM 지식.event_sources") == 1
    assert _count_articles(kit, now()) == 1


def test_v6_same_body_is_saved_once(kit: BuildKit) -> None:
    _set_factory_answer(kit)
    number = kit.receive_article(TITLE, BODY)
    kit.run()
    kit.receive_body(number, BODY)
    kit.clock.skip(60)
    kit.run()
    assert kit.fetch_value("SELECT count(*) FROM 원본.article_bodies") == 1
    assert _count_articles(kit, now()) == 1


def test_v6_copied_article_counts_as_one(kit: BuildKit) -> None:
    """다른 신문이 그대로 옮긴 기사는 묻지도, 더 세지도 않는다."""
    _set_factory_answer(kit)
    first = kit.receive_article(TITLE, BODY)
    kit.run()
    asked = len(kit.reader.asked)
    kit.clock.skip(60)
    kit.receive_article(f"[속보] {TITLE}", BODY.replace("내년", "내년  "))
    kit.run()
    assert len(kit.reader.asked) == asked
    assert kit.fetch_value("SELECT count(*) FROM 원본.articles") == 2
    rows = kit.fetch_rows(
        "SELECT duplicate_of FROM 지식.event_sources ORDER BY seq"
    )
    assert rows == [(None,), (first,)]
    assert _count_articles(kit, now()) == 1


def test_v6_similarity_is_shared_pieces_over_all_pieces() -> None:
    """"가나다라마"와 "가나다라바"는 조각 넷 가운데 둘이 같다."""
    assert calculate_similarity("가나다라마", "가 나다라바") == 2 / 4
    assert calculate_similarity(BODY, BODY) == 1
    limit = Parameters().duplicate_similarity
    assert calculate_similarity(BODY, OTHER_BODY) < limit


def test_v23_removed_article_lowers_count_only_later(kit: BuildKit) -> None:
    """제목만 보고 잘못 묶은 기사를 본문을 읽고 뗀다."""
    _set_factory_answer(kit)
    kit.receive_article(TITLE, BODY)
    kit.run()
    kit.clock.skip(60)
    title = f"{OTHER_TITLE}, 가상소재도"
    wrong = create_event(title, companies=["가상소재"], kind="투자·증설")
    kit.reader.set_events(title, [wrong], "title")
    kit.reader.set_same("새 공장 소식", "새 공장을 짓는다")
    article = kit.receive_article(title)
    kit.run()
    joined_at = now()
    kit.clock.skip(60)
    right = create_event(
        "가상화학이 가상바다에 새 공장을 짓는다.",
        companies=["가상화학"],
        kind="투자·증설",
    )
    kit.reader.set_events(title, [right], "body")
    kit.receive_body(article, OTHER_BODY)
    kit.run()
    assert _count_articles(kit, joined_at) == 2
    assert _count_articles(kit, now()) == 1
    assert find_subjects(kit.graph, _find_event_of(kit, article), now()) == [
        kit.find_place("가상화학")
    ]


def test_v23_counts_do_not_change_with_old_article(kit: BuildKit) -> None:
    """며칠 전 기사를 다시 받아도 그 사건의 기사 수는 그대로다."""
    _set_factory_answer(kit)
    number = kit.receive_article(TITLE, BODY)
    kit.run()
    counted_at = now()
    kit.clock.skip(3 * DAY // SECOND)
    save_articles(kit.connection, read_articles(kit.connection, [number]))
    kit.run()
    assert _count_articles(kit, counted_at) == 1
    assert _count_articles(kit, now()) == 1


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _set_factory_answer(kit: BuildKit) -> None:
    event = create_event(
        "가상소재가 가상도시에 새 공장을 짓는다고 밝혔다.",
        companies=["가상소재"],
        kind="투자·증설",
    )
    kit.reader.set_events(TITLE, [event])


def _find_event_of(kit: BuildKit, article: int) -> int:
    """이 기사가 마지막으로 붙은 사건."""
    return kit.fetch_value(
        "SELECT event_id FROM 지식.event_sources "
        "WHERE article_id = %s AND status = 'active' "
        "ORDER BY seq DESC LIMIT 1",
        article,
    )


def _count_articles(kit: BuildKit, at: int) -> int:
    """처음 만든 사건에 붙은 기사 수. 화면에 주는 것과 같은 함수로 센다."""
    event = kit.fetch_value("SELECT min(event_id) FROM 지식.events")
    return find_detail(kit.graph, Node(EVENT, event), at).article_count
