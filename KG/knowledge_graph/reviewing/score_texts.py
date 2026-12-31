"""정답지를 맞혀 본 결과를 터미널에 보여 줄 글로 바꾼다."""

from collections import Counter
from collections.abc import Sequence

from knowledge_graph.reviewing.sheet_scores import (
    ArticleScore,
    BundleScore,
    HitCount,
    count_streak,
)
from knowledge_graph.reviewing.text_table import format_table

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def describe_scores(
    scores: Sequence[BundleScore], waiting: Sequence[int], pass_rate: float
) -> list[str]:
    """따로 빼 둔 기사는 몇 개인지만 보여 준다. 규칙을 고칠 때 보지 않게."""
    articles = [item for score in scores for item in score.articles]
    shown = [item for item in articles if not item.article.is_held_back]
    rows = [("묶음", "처음 봤을 때", "지금", "지금, 따로 뺀 것")]
    rows += [_create_row(score) for score in scores]
    return [
        *format_table(rows),
        *[f"묶음 {number}번: 아직 사람이 고치지 않았다" for number in waiting],
        *_describe_missing(articles),
        "",
        *_describe_wrong(shown),
        "",
        *_describe_broken(articles),
        "",
        _describe_streak(scores, pass_rate),
    ]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 명세 5.7의 [시작]. 파라미터의 표(명세 13절)에는 없는 숫자다.
_RULE_COUNT = 3
_STREAK_COUNT = 3


def _create_row(score: BundleScore) -> tuple[str, ...]:
    counts = (score.first, score.current, score.held_back)
    return (f"{score.number}번", *map(_format_count, counts))


def _format_count(count: HitCount | None) -> str:
    if count is None:
        return "모름"
    return f"{count.hits}/{count.count} ({count.rate:.0%})"


def _describe_missing(articles: Sequence[ArticleScore]) -> list[str]:
    count = sum(item.problems is None for item in articles)
    if not count:
        return []
    return [
        f"기사 {count}개는 지금의 규칙으로 읽은 답이 없다. --ask를 붙이면 "
        "Claude에게 묻는다. 물은 만큼 돈이 든다."
    ]


def _describe_wrong(articles: Sequence[ArticleScore]) -> list[str]:
    wrong = [item for item in articles if item.problems]
    counts = Counter(text for item in wrong for text in item.problems or ())
    lines = [f"[지금 틀린 것] {len(wrong)}개. 따로 뺀 것은 넣지 않았다."]
    lines += [_format_article(item) for item in wrong]
    repeated = [
        f"  {count}번 {text}"
        for text, count in counts.most_common()
        if count >= _RULE_COUNT
    ]
    if not repeated:
        return lines
    title = f"[같은 문제가 {_RULE_COUNT}번 이상 나온 것] 규칙을 고칠 것이다."
    return [*lines, "", title, *repeated]


def _format_article(item: ArticleScore) -> str:
    problems = ", ".join(item.problems or ())
    return f"  기사 {item.article.article} {item.article.title!r}: {problems}"


def _describe_broken(articles: Sequence[ArticleScore]) -> list[str]:
    broken = [item for item in articles if item.is_broken]
    if not broken:
        return ["[맞던 것이 틀려진 것] 없다."]
    shown = [item for item in broken if not item.article.is_held_back]
    lines = [
        f"[맞던 것이 틀려진 것] {len(broken)}개. 방금 고친 규칙을 되돌린다."
    ]
    lines += [_format_article(item) for item in shown]
    if len(shown) < len(broken):
        lines.append(f"  따로 뺀 것 가운데 {len(broken) - len(shown)}개")
    return lines


def _describe_streak(scores: Sequence[BundleScore], pass_rate: float) -> str:
    count = count_streak(scores, pass_rate)
    found = f"처음 본 묶음을 {pass_rate:.0%} 이상 맞힌 것이 {count}번 이어졌다."
    if count < _STREAK_COUNT:
        return f"{found} {_STREAK_COUNT}번이 되면 자동으로 돌려도 된다."
    return f"{found} 이제 자동으로 돌려도 된다. 켜는 것은 사람이 한다."
