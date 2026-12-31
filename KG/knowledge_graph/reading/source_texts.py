"""AI에게 보여 줄 글을 만든다. 근거 문장은 이 글에 그대로 있어야 한다."""

from dataclasses import replace

from knowledge_graph.readings import (
    READ_BODY,
    READ_DISCLOSURE,
    READ_SUMMARY,
    READ_TITLE,
)
from knowledge_graph.source_rows import Article, Disclosure


def cut_article(article: Article, read_from: str) -> Article:
    """그때 읽은 글까지만 남긴다.

    다시 지을 때, 그때는 아직 오지 않은 본문을 보고 답하지 않게 한다.
    """
    if read_from == READ_BODY:
        return article
    summary = article.summary if read_from == READ_SUMMARY else None
    return replace(article, body=None, summary=summary)


def cut_disclosure(disclosure: Disclosure, read_from: str) -> Disclosure:
    """제목만 떴을 때 읽은 것이면 표를 뺀다."""
    is_table_read = read_from == READ_DISCLOSURE
    return disclosure if is_table_read else replace(disclosure, fields=None)


def find_article_text(article: Article, read_from: str) -> str | None:
    """제목 말고 읽을 글. 제목만 읽을 때는 None."""
    texts = {
        READ_BODY: article.body,
        READ_SUMMARY: article.summary,
        READ_TITLE: None,
    }
    return texts[read_from]


def format_article(article: Article) -> str:
    """제목과, 있으면 본문이나 요약."""
    text = article.body or article.summary
    return article.title if text is None else f"{article.title}\n{text}"


def format_disclosure(disclosure: Disclosure) -> str:
    """제목과, 표의 항목과 값을 한 줄에 하나씩."""
    lines = [f"{name}: {value}" for name, value in disclosure.fields or ()]
    return "\n".join([disclosure.title, *lines])
