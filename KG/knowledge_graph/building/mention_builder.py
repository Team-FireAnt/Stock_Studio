"""함께 언급 관계를 만들고 고친다(명세 7.6).

기사가 들어오면 그 기사에 나온 짝만, 하루에 한 번은 모든 짝을 다시 센다.
기간이 지나 함께 나온 사건이 없어지면 끝낸다.
"""

from collections.abc import Iterable
from dataclasses import replace

from knowledge_graph.building.workspace import Workspace
from knowledge_graph.graph.relation_lookup import find_linked_pairs
from knowledge_graph.kinds import CO_MENTION
from knowledge_graph.scores.co_mention import (
    MentionCounter,
    MentionScore,
    Pair,
)
from knowledge_graph.storage.change_writer import ChangeBatch
from knowledge_graph.storage.relation_rows import (
    RelationValues,
    append_relation,
    create_relation,
    read_relation,
)
from knowledge_graph.storage.source_reader import read_articles

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def save_article_mentions(
    workspace: Workspace, batch: ChangeBatch, article: int, known_at: int
) -> None:
    """이 기사의 사건에 점수를 매긴 다음에 부른다.

    먼저 부르면 방금 나온 기사가 자기 사건의 점수를 올린다.
    """
    workspace.sync(known_at)
    counter = MentionCounter(workspace.graph, known_at)
    pairs = counter.find_article_pairs(article)
    if pairs:
        _save_pairs(workspace, batch, counter, pairs, known_at)


def save_all_mentions(workspace: Workspace, known_at: int) -> None:
    """하루에 한 번. 기간이 지난 사건이 빠진 만큼 고친다."""
    live = find_linked_pairs(workspace.graph, CO_MENTION, known_at)
    counter = MentionCounter(workspace.graph, known_at)
    pairs = sorted(counter.find_all_pairs() | live.keys())
    if not pairs:
        return
    with workspace.open_batch(known_at) as batch:
        _save_pairs(workspace, batch, counter, pairs, known_at)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _save_pairs(
    workspace: Workspace,
    batch: ChangeBatch,
    counter: MentionCounter,
    pairs: Iterable[Pair],
    known_at: int,
) -> None:
    live = find_linked_pairs(workspace.graph, CO_MENTION, known_at)
    for pair in pairs:
        score = counter.calculate(pair)
        if pair in live:
            _update_pair(workspace, batch, live[pair], pair, score, known_at)
        elif score is not None:
            values = _create_values(workspace, pair, score, known_at)
            create_relation(batch, known_at, values)


def _update_pair(
    workspace: Workspace,
    batch: ChangeBatch,
    relation: int,
    pair: Pair,
    score: MentionScore | None,
    known_at: int,
) -> None:
    """굵기가 그대로면 새 줄을 더하지 않는다."""
    last = read_relation(workspace.connection, relation)
    if score is None:
        ended = replace(last, is_active=False)
        append_relation(batch, relation, known_at, ended)
    elif score.strength != last.strength:
        values = _create_values(workspace, pair, score, known_at)
        values = replace(values, starts_at=last.starts_at)
        append_relation(batch, relation, known_at, values)


def _create_values(
    workspace: Workspace, pair: Pair, score: MentionScore, known_at: int
) -> RelationValues:
    companies = workspace.graph.companies
    days = workspace.graph.parameters.find(known_at).co_mention_days
    article = read_articles(workspace.connection, [score.article])[0]
    return RelationValues(
        kind=workspace.find_relation_kind(CO_MENTION),
        from_company=companies[pair[0]].number,
        to_company=companies[pair[1]].number,
        starts_at=known_at,
        strength=score.strength,
        strength_back=score.strength,
        evidence=f"최근 {days}일에 함께 나온 사건 {score.count}건",
        link=article.link,
        article=score.article,
    )
