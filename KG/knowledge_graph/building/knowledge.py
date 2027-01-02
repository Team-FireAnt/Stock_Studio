"""DB의 `지식`을 메모리에 올려 두고 읽는다. 쓰지 않는다 (검증 14).

점수를 매길 때 쓰는 그래프가 beyond4j의 것과 같은 길로 만들어진다.
"""

from pathlib import Path

from psycopg import Connection

from knowledge_graph.company_names import (
    CompanyDirectory,
    NamedCompany,
    read_aliases,
    read_unlisted_keys,
)
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.live_view import LiveView
from knowledge_graph.overseas import OVERSEAS_FILE, read_overseas_companies
from knowledge_graph.storage.graph_rows import read_own_rows


class Knowledge:
    """`view`는 한 시각에 살아 있는 것, `directory`는 이름으로 찾는 회사다.

    다른 프로그램이 쓰고 있을 때는 `open_snapshot` 안에서 만든다.
    """

    def __init__(
        self,
        connection: Connection,
        at: int,
        overseas_file: Path = OVERSEAS_FILE,
    ) -> None:
        self.connection = connection
        self._overseas_names = {
            company.name: company.other_names
            for company in read_overseas_companies(overseas_file)
        }
        self._aliases = read_aliases()
        self._unlisted_keys = read_unlisted_keys()
        self.reload(at)

    def reload(self, at: int) -> None:
        """DB에 있는 것으로 메모리를 처음부터 다시 만든다."""
        self.graph = Graph()
        self.graph.load(read_own_rows(self.connection, 0))
        self.view = LiveView(self.graph, at)
        self.directory = CompanyDirectory((), self._unlisted_keys)
        self._named_count = 0
        self.add_new_names()

    def add_new_names(self) -> None:
        """그래프에 새로 들어온 회사도 이름으로 찾게 한다."""
        companies = self.graph.companies.nodes[self._named_count :]
        for company in companies:
            names = (company.name, company.name_en or company.name)
            aliases = (
                *self._overseas_names.get(company.name, ()),
                *self._aliases.get(company.code or "", ()),
            )
            self.directory.add(NamedCompany(company.number, names, aliases))
        self._named_count += len(companies)
