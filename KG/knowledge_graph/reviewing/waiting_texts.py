"""사람을 기다리는 것을 터미널에 보여 줄 글로 바꾼다."""

from collections.abc import Sequence

from knowledge_graph.graph.kind_history import KindRow
from knowledge_graph.moments import find_day
from knowledge_graph.reviewing.proposals import Proposed, Refusal
from knowledge_graph.reviewing.waiting import (
    KindCandidate,
    UnknownTitle,
    Waiting,
)
from knowledge_graph.storage.review_rows import OpenItem

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def describe_waiting(waiting: Waiting, is_all: bool) -> list[str]:
    """`is_all`이 아니면 목록마다 많이 나온 것 몇 개만 보여 준다."""
    count = None if is_all else _SHOWN_COUNT
    return [
        *_describe_kinds(waiting.kinds, count),
        "",
        *_describe_items(waiting.items, count),
        "",
        *_describe_titles(waiting.titles, count),
        "",
        *_describe_relations(waiting.relations),
        "",
        *_describe_proposed(waiting.proposed),
    ]


def describe_names(proposed: Proposed) -> list[str]:
    """제안을 승인하면 바뀔 것. 한 줄에 하나씩이다."""
    lines = [
        f"  {item.name}: {item.status} (관계 점수 {_format_gap(item.gap)}, "
        f"사건 {item.count}건)"
        for item in proposed.statuses
    ]
    return lines + [
        f"  {name}: {value}" for name, value in proposed.values.items()
    ]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_SHOWN_COUNT = 20
_REFUSALS = {
    Refusal.MADE_UP: "지어낸 자료로 잰 것이라 승인할 수 없다.",
    Refusal.OLD_CRITERIA: "그 뒤에 재는 기준이 바뀌었다. 다시 재야 한다.",
    Refusal.NOT_LAST: "더 나중의 제안이 있다.",
}


def _describe_kinds(
    kinds: Sequence[KindCandidate], count: int | None
) -> list[str]:
    lines = [f"[새 종류] {len(kinds)}개. *는 이제 골라야 하는 것이다."]
    for kind in kinds[:count]:
        mark = "*" if kind.is_due else " "
        lines.append(f"{mark} {kind.name} ({kind.count}건): {kind.meaning}")
        if kind.reason is not None:
            lines.append(f"    있던 종류가 맞지 않는 까닭: {kind.reason}")
    return lines + _describe_rest(len(kinds), count)


def _describe_rest(total: int, count: int | None) -> list[str]:
    if count is None or total <= count:
        return []
    return [f"  … {total - count}개 더 있다. list --all로 모두 본다."]


def _describe_items(
    items: Sequence[OpenItem], count: int | None
) -> list[str]:
    lines = [f"[잇지 못한 것] {len(items)}개. 확인했으면 resolve 번호"]
    for item in items[:count]:
        source = item.source.disclosure or f"기사 {item.source.article}"
        lines.append(
            f"  {item.number}번 {item.item.what} {item.item.text!r}: "
            f"{item.item.reason} ({item.count}번, {source})"
        )
    return lines + _describe_rest(len(items), count)


def _describe_titles(
    titles: Sequence[UnknownTitle], count: int | None
) -> list[str]:
    total = sum(title.count for title in titles)
    lines = [f"[표에 없는 공시 제목] {len(titles)}가지, {total}건"]
    lines += [f"  {title.count}건 {title.title}" for title in titles[:count]]
    return lines + _describe_rest(len(titles), count)


def _describe_relations(rows: Sequence[KindRow]) -> list[str]:
    return ["[관계 종류의 상태]"] + [
        f"  {row.name}: {row.status} (관계 점수 {_format_gap(row.gap)}, "
        f"{find_day(row.starts_at)}부터)"
        for row in rows
    ]


def _format_gap(gap: float | None) -> str:
    return "아직 모름" if gap is None else f"{gap:.1f}점"


def _describe_proposed(proposed: Proposed | None) -> list[str]:
    if proposed is None:
        return ["[제안] 아직 없다. measure로 잰다."]
    day = find_day(proposed.ran_at)
    lines = [f"[제안] {proposed.number}번 ({day})"]
    if not proposed.names:
        return [*lines, "  지금 쓰는 것과 다른 것이 없다."]
    lines += describe_names(proposed)
    if proposed.refusal is not None:
        return [*lines, f"  {_REFUSALS[proposed.refusal]}"]
    return [*lines, f"  승인하려면 approve {proposed.number}"]
