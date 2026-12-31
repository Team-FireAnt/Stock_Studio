"""`지식.companies`에 있는 상장사. 다시 지을 때 그대로 옮긴다."""

from psycopg import Connection

from knowledge_graph.source_rows import ListedCompany


def read_listed_companies(connection: Connection) -> list[ListedCompany]:
    """해외 회사는 종목코드가 없어서 들어 있지 않다."""
    rows = connection.execute(
        "SELECT code, name, name_en, market FROM 지식.companies "
        "WHERE code IS NOT NULL ORDER BY id"
    ).fetchall()
    return [ListedCompany(*row) for row in rows]
