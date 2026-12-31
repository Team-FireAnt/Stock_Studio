"""쓰면서 읽을 수 있는 작업대 (검증 10, 14).

DB에 넣은 줄을 바로 다시 읽어 메모리의 그래프에 더한다.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from psycopg import Connection

from knowledge_graph.building.knowledge import Knowledge
from knowledge_graph.clock import now
from knowledge_graph.errors import GraphError
from knowledge_graph.overseas import OVERSEAS_FILE
from knowledge_graph.storage.change_writer import ChangeBatch, ChangeWriter
from knowledge_graph.storage.graph_rows import read_own_rows

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class Workspace(Knowledge):
    """`지식`에 쓰는 프로그램에 하나만 있다."""

    def __init__(
        self,
        connection: Connection,
        at: int,
        overseas_file: Path = OVERSEAS_FILE,
    ) -> None:
        # 읽기 전에 쓰는 자리부터 잡는다. 읽은 뒤에 남이 쓰면 안 된다.
        self._writer = ChangeWriter(connection)
        super().__init__(connection, at, overseas_file)

    @contextmanager
    def open_batch(self, known_at: int) -> Iterator[ChangeBatch]:
        """한 묶음. 실패하면 메모리도 DB의 모습으로 되돌린다."""
        self.view.advance(known_at)
        is_saved = False
        try:
            with self._writer.open_batch(saved_at=now()) as batch:
                yield batch
                self.sync(known_at)
            is_saved = True
        finally:
            if not is_saved:
                self.reload(self.view.at)

    def sync(self, known_at: int) -> None:
        """지금까지 넣은 줄을 메모리에 더한다. 여러 번 불러도 된다."""
        rows = read_own_rows(self.connection, self.graph.last_change)
        added = self.graph.apply(rows)
        self.view.accept(added, known_at)
        self.add_new_names()

    def find_company_number(self, code: str) -> int | None:
        place = self.graph.companies.find_by_code(code)
        return None if place is None else self.graph.companies[place].number

    def find_event_kind(self, name: str) -> int:
        return _check_kind(self.graph.event_kinds.find_number(name), name)

    def find_relation_kind(self, name: str) -> int:
        return _check_kind(self.graph.relation_kinds.find_number(name), name)

    def close(self) -> None:
        self._writer.close()


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _check_kind(number: int | None, name: str) -> int:
    if number is None:
        raise GraphError(f"kinds: expected {name!r} to exist but it does not")
    return number
