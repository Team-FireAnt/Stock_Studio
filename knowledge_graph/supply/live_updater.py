"""새 공시를 찾아 그 공시만 처리하고 저장한다. (검증 31~35)

정정과 해지가 어느 계약 것인지 찾으려면 옛 공시가 필요하다. 그래서 켤 때
모두 한 번 처리해 메모리에 기억하고, 그 결과는 저장하지 않는다.
"""

from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta
from typing import Protocol

import psycopg

from knowledge_graph.supply.company_lookup import (
    Company,
    create_company_index,
)
from knowledge_graph.supply.contract_period import KOREA_TIME
from knowledge_graph.supply.disclosure import Disclosure
from knowledge_graph.supply.disclosure_batch import process_disclosures
from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.input_files import DisclosureFile
from knowledge_graph.supply.postgres_store import (
    append_results,
    lock_graph,
    read_graph_info,
    read_saved_times,
)
from knowledge_graph.supply.relation_builder import RelationBuilder

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class DisclosureSource(Protocol):
    def read_companies(self) -> list[Company]: ...

    def read_disclosures(self, since: date) -> DisclosureFile: ...


class LiveUpdater:
    """connection은 autocommit이어야 한다.

    에러가 나면 메모리와 DB가 다를 수 있다. 버리고 새로 만든다.
    """

    def __init__(
        self,
        connection: psycopg.Connection,
        source: DisclosureSource,
        aliases: Mapping[str, str],
    ) -> None:
        self._connection = connection
        self._source = source
        self._started_on = _get_now().date()
        with connection.transaction():
            lock_graph(connection)
            self._graph_info = read_graph_info(connection)
            self._known_ids = set(read_saved_times(connection))
        if self._graph_info is None:
            raise SupplyError("expected a saved graph: run extract first")
        self._failures: set[str] = set()
        self._builder = RelationBuilder(
            create_company_index(source.read_companies(), aliases),
            data_start=self._graph_info[0],
        )
        self._remember_old_disclosures()

    def poll(self) -> bool:
        """새 공시를 저장한다. False면 더 쓰지 말고 새로 만들어야 한다.

        extract가 통째로 바꿨거나, 날이 바뀌어 회사 목록을 다시 읽을 때다.
        """
        if _get_now().date() != self._started_on:
            return False
        file = self._source.read_disclosures(self._started_on - _RECENT_DAYS)
        self._report_failures(file.failures)
        new = [
            item for item in file.disclosures
            if item.disclosure_id not in self._known_ids
        ]
        with self._connection.transaction():
            if new:
                lock_graph(self._connection)
            if read_graph_info(self._connection) != self._graph_info:
                return False
            if new:
                self._save(new)
        return True

    def _remember_old_disclosures(self) -> None:
        file = self._source.read_disclosures(self._graph_info[0])
        old = [
            item for item in file.disclosures
            if item.disclosure_id in self._known_ids
        ]
        process_disclosures(self._builder, old)
        print(f"옛 공시 {len(old)}건을 기억함", flush=True)

    def _save(self, new: list[Disclosure]) -> None:
        # 잠금을 기다린 뒤에 시각을 정한다. 저장되기 전부터 알면 안 된다.
        saved_at = _get_now()
        unique = {item.disclosure_id: item for item in new}
        results = process_disclosures(
            self._builder, unique.values(), dict.fromkeys(unique, saved_at)
        )
        append_results(self._connection, results, saved_at)
        self._known_ids.update(unique)
        for item, result in results:
            print(
                f"{saved_at:%H:%M:%S} {item.disclosure_id}"
                f" {item.seller_name}: 관계 {len(result.relations)}줄",
                flush=True,
            )

    def _report_failures(self, failures: Iterable[str]) -> None:
        # 못 읽는 줄은 물을 때마다 다시 온다. 한 번만 적는다.
        for text in failures:
            reason = text.partition(": ")[2]
            if reason not in self._failures:
                self._failures.add(reason)
                print(f"error: {text}", flush=True)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 원문이 늦게 생기면 수집기가 이틀 넘게 다시 받아 본다. 연휴까지 넉넉히 본다.
_RECENT_DAYS = timedelta(days=7)


def _get_now() -> datetime:
    return datetime.now(KOREA_TIME)
