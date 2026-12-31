"""공급계약이 아닌 공시의 정정이 어느 사건의 것인지 찾는다(명세 4절)."""

from psycopg import Connection

from knowledge_graph.disclosures.disclosure_table import DisclosureTable
from knowledge_graph.disclosures.titles import normalize_title
from knowledge_graph.source_rows import Disclosure


def find_corrected_event(
    connection: Connection, disclosure: Disclosure
) -> tuple[int | None, str | None]:
    """같은 회사가 고치는 날짜에 낸 같은 제목의 공시가 붙은 사건.

    하나로 정해지지 않으면 고르지 않고 까닭을 돌려준다.
    """
    table = DisclosureTable(disclosure.id, disclosure.fields or ())
    days = table.find_days("정정관련 공시서류제출일")
    rows = connection.execute(
        "SELECT DISTINCT s.event_id, d.title FROM 원본.disclosures d "
        "JOIN 지식.event_sources s ON s.disclosure_id = d.id "
        "WHERE d.company_code = %s AND d.id <> %s AND "
        "(d.published_at AT TIME ZONE 'Asia/Seoul')::date = ANY(%s)",
        [disclosure.company_code, disclosure.id, list(days)],
    ).fetchall()
    wanted = normalize_title(disclosure.title)
    events = {
        event for event, title in rows if normalize_title(title) == wanted
    }
    if len(events) != 1:
        return None, f"고치는 공시가 {len(events)}건이라 못 정함"
    return events.pop(), None
