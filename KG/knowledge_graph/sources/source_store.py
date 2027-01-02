"""받은 것을 `원본`에 넣는다 (검증 6).

같은 것을 두 번 받아도 한 줄이다. 넣은 것은 지우지 않는다.
"""

from collections.abc import Sequence

from psycopg import Connection
from psycopg.types.json import Jsonb

from knowledge_graph.moments import convert_moment
from knowledge_graph.source_rows import (
    Article,
    Disclosure,
    FiledDisclosure,
    Holder,
    ThemeMember,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def save_articles(
    connection: Connection, articles: Sequence[Article]
) -> int:
    """새로 들어간 기사 수를 돌려준다. 처음 받은 글을 그대로 둔다."""
    with connection.transaction():
        return sum(_save_article(connection, article) for article in articles)


def save_article_body(
    connection: Connection, article_id: int, body: str, fetched_at: int
) -> None:
    connection.execute(
        "INSERT INTO 원본.article_bodies (article_id, body, fetched_at) "
        "VALUES (%s, %s, %s) ON CONFLICT (article_id) DO NOTHING",
        [article_id, body, convert_moment(fetched_at)],
    )


def save_disclosures(
    connection: Connection, disclosures: Sequence[Disclosure]
) -> int:
    """새로 들어갔거나 비어 있던 표가 채워진 공시 수."""
    with connection.transaction():
        return sum(
            _save_disclosure(connection, disclosure)
            for disclosure in disclosures
        )


def save_filed_times(
    connection: Connection, disclosures: Sequence[FiledDisclosure]
) -> None:
    """나온 시각을 고쳐 적고, 접수일이 나온 날과 다르면 접수일을 남긴다."""
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            "CREATE TEMP TABLE filed_times (id text PRIMARY KEY, day date, "
            "published_at timestamptz, time_known boolean) ON COMMIT DROP"
        )
        with cursor.copy("COPY filed_times FROM STDIN") as copy:
            for item in disclosures:
                moment = convert_moment(item.published_at)
                copy.write_row(
                    (item.id, item.accepted_on, moment, item.is_time_known)
                )
        cursor.execute(
            "UPDATE 원본.disclosures AS old SET "
            "published_at = new.published_at, time_known = new.time_known "
            "FROM filed_times AS new WHERE old.id = new.id"
        )
        cursor.execute(
            "INSERT INTO 원본.accepted_days (disclosure_id, day) "
            "SELECT id, day FROM filed_times "
            "WHERE day <> (published_at AT TIME ZONE 'Asia/Seoul')::date "
            "ON CONFLICT (disclosure_id) DO NOTHING"
        )


def save_holders(connection: Connection, holders: Sequence[Holder]) -> int:
    with connection.transaction():
        return sum(_save_holder(connection, holder) for holder in holders)


def save_theme_members(
    connection: Connection, members: Sequence[ThemeMember]
) -> int:
    with connection.transaction():
        return sum(_save_theme_member(connection, item) for item in members)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _save_article(connection: Connection, article: Article) -> int:
    row = connection.execute(
        "INSERT INTO 원본.articles (source, source_id, published_at, "
        "received_at, title, summary, press, link, language, country, codes, "
        "live) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (source, source_id) DO NOTHING RETURNING id",
        [
            article.source,
            article.source_id,
            convert_moment(article.published_at),
            convert_moment(article.received_at),
            article.title,
            article.summary,
            article.press,
            article.link,
            article.language,
            article.country,
            list(article.codes),
            article.is_live,
        ],
    ).fetchone()
    if row is None:
        return 0
    if article.body is not None:
        save_article_body(
            connection, row[0], article.body, article.received_at
        )
    return 1


def _save_disclosure(connection: Connection, disclosure: Disclosure) -> int:
    """제목만 먼저 받았던 공시는 표가 오면 그 칸만 채운다."""
    fields = disclosure.fields
    cursor = connection.execute(
        "INSERT INTO 원본.disclosures AS old (id, source, company_code, "
        "title, published_at, time_known, received_at, fields, link, live) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (id) DO UPDATE SET fields = excluded.fields "
        "WHERE old.fields IS NULL AND excluded.fields IS NOT NULL",
        [
            disclosure.id,
            disclosure.source,
            disclosure.company_code,
            disclosure.title,
            convert_moment(disclosure.published_at),
            disclosure.is_time_known,
            convert_moment(disclosure.received_at),
            None if fields is None else Jsonb([list(pair) for pair in fields]),
            disclosure.link,
            disclosure.is_live,
        ],
    )
    return cursor.rowcount


def _save_holder(connection: Connection, holder: Holder) -> int:
    cursor = connection.execute(
        "INSERT INTO 원본.holders (disclosure_id, line_no, report, "
        "reporter_code, holder_name, target_name, relation, percent, as_of) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (disclosure_id, line_no) DO NOTHING",
        [
            holder.disclosure_id,
            holder.line_no,
            holder.report,
            holder.reporter_code,
            holder.holder_name,
            holder.target_name,
            holder.relation,
            holder.percent,
            holder.as_of,
        ],
    )
    return cursor.rowcount


def _save_theme_member(connection: Connection, member: ThemeMember) -> int:
    cursor = connection.execute(
        "INSERT INTO 원본.theme_members (day, theme_code, theme_name, stock, "
        "source, received_at) VALUES (%s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (source, day, theme_code, stock) DO NOTHING",
        [
            member.day,
            member.theme_code,
            member.theme_name,
            member.stock,
            member.source,
            convert_moment(member.received_at),
        ],
    )
    return cursor.rowcount
