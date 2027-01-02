"""DB를 쓰는 시험이 함께 쓰는 것. 회사와 글은 모두 지어낸 것이다."""

import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Executor, Future
from typing import Any

from pytest import MonkeyPatch
from scripted_reader import ScriptedReader

from knowledge_graph.building.company_builder import save_listed_companies
from knowledge_graph.building.coverage_builder import (
    CoverageStart,
    open_coverage,
)
from knowledge_graph.building.live_builder import LiveBuilder
from knowledge_graph.building.reading_queue import ReadingQueue
from knowledge_graph.building.start_values import save_start_values
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.clock import now
from knowledge_graph.graph.coverage import DISCLOSURE, NEWS, THEME_DATA
from knowledge_graph.graph.graph import Graph
from knowledge_graph.moments import SECOND, parse_moment
from knowledge_graph.parameters import START_VALUES_BEGIN, Parameters
from knowledge_graph.prices.daily_prices import FixedPrices, PriceSource
from knowledge_graph.reading.question_desk import QuestionDesk
from knowledge_graph.source_rows import Article, Disclosure, ListedCompany
from knowledge_graph.sources.collector_runner import SourceStatus
from knowledge_graph.sources.source_store import (
    save_article_body,
    save_articles,
    save_disclosures,
)
from knowledge_graph.storage.database import connect_database

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

SOURCE = "sample"
COMPANIES = (
    ListedCompany("990010", "가상소재", None, "KOSDAQ"),
    ListedCompany("990020", "가상전자", None, "KOSPI"),
    ListedCompany("990030", "가상기계", None, "KOSDAQ"),
    ListedCompany("990040", "가상화학", None, "KOSPI"),
    ListedCompany("990050", "가상항공", None, "KOSPI"),
    ListedCompany("990060", "가상건설", None, "KOSDAQ"),
)
CONTRACT_TITLE = "단일판매ㆍ공급계약체결"
CORRECTION_TITLE = f"[기재정정]{CONTRACT_TITLE}"
TERMINATION_TITLE = "단일판매ㆍ공급계약해지"
# 자료를 받기 시작한 날과, 시험이 시작되는 때. 둘 다 월요일이다.
COVERED_FROM = parse_moment("2026-03-02T00:00:00+09:00")
OPENED_AT = parse_moment("2026-06-01T09:00:00+09:00")


class MovableClock:
    """`now()`를 옮긴다. 옮긴 뒤에도 시간은 흐른다."""

    def __init__(self, monkeypatch: MonkeyPatch) -> None:
        self._monkeypatch = monkeypatch

    def set(self, moment: int) -> None:
        offset = moment / SECOND - time.time()
        self._monkeypatch.setenv("CLOCK_OFFSET_SECONDS", f"{offset:.6f}")

    def skip(self, seconds: float) -> None:
        self.set(now() + round(seconds * SECOND))


class InlineExecutor(Executor):
    """묻자마자 답을 받는다. 시험이 스레드의 순서에 흔들리지 않는다."""

    def submit(
        self, function: Callable[..., Any], /, *arguments: Any, **options: Any
    ) -> Future:
        future: Future = Future()
        future.set_result(function(*arguments, **options))
        return future


class BuildKit:
    """빈 DB에 회사 여섯 곳을 넣고, 받은 것을 실시간처럼 읽는다."""

    def __init__(
        self,
        url: str,
        clock: MovableClock,
        prices: PriceSource = FixedPrices(()),
    ) -> None:
        self.url = url
        self.clock = clock
        self.reader = ScriptedReader()
        self._prices = prices
        self._count = 0
        self.connection = connect_database(url)
        self._answers = connect_database(url)
        self.workspace = Workspace(self.connection, START_VALUES_BEGIN)
        save_start_values(self.workspace)
        save_listed_companies(self.workspace, COMPANIES, START_VALUES_BEGIN)
        self._open_coverage()
        clock.set(OPENED_AT)
        self.builder = self._create_builder()

    @property
    def graph(self) -> Graph:
        return self.workspace.graph

    def close(self) -> None:
        self.workspace.close()
        self._answers.close()
        self.connection.close()

    def restart(self) -> None:
        """프로그램을 껐다 켠 것과 같다."""
        self.workspace.close()
        self.workspace = Workspace(self.connection, now())
        self.builder = self._create_builder()

    def run(self, statuses: Sequence[SourceStatus] = ()) -> None:
        """질문의 답이 다 오고 넣을 것이 없어질 때까지.

        저장한 것을 안 시각은 조금 뒤라서, 그때까지 시계를 옮긴다.
        """
        for _ in range(_ROUND_COUNT):
            self.builder.run_once(statuses)
        self.clock.skip(1)

    def receive_disclosure(
        self,
        title: str,
        fields: Mapping[str, str] | None = None,
        *,
        code: str = COMPANIES[0].code,
        published_at: int | None = None,
        is_live: bool = True,
        is_time_known: bool = True,
    ) -> Disclosure:
        """표가 None이면 제목만 뜬 것이다."""
        self._count += 1
        moment = now()
        disclosure = Disclosure(
            id=f"made-up-{self._count}",
            source=SOURCE,
            company_code=code,
            title=title,
            published_at=moment if published_at is None else published_at,
            received_at=moment,
            fields=None if fields is None else tuple(fields.items()),
            link=f"https://example.com/disclosures/{self._count}",
            is_live=is_live,
            is_time_known=is_time_known,
        )
        save_disclosures(self.connection, [disclosure])
        return disclosure

    def receive_article(
        self,
        title: str,
        body: str | None = None,
        *,
        summary: str | None = None,
        published_at: int | None = None,
        is_live: bool = True,
    ) -> int:
        """기사의 번호를 돌려준다."""
        self._count += 1
        moment = now()
        article = Article(
            source=SOURCE,
            source_id=f"made-up-{self._count}",
            published_at=moment if published_at is None else published_at,
            received_at=moment,
            title=title,
            summary=summary,
            press="가상신문",
            link=f"https://example.com/news/{self._count}",
            codes=(),
            is_live=is_live,
            body=body,
        )
        save_articles(self.connection, [article])
        return self.fetch_value(
            "SELECT id FROM 원본.articles WHERE source_id = %s",
            article.source_id,
        )

    def receive_body(self, article: int, body: str) -> None:
        save_article_body(self.connection, article, body, now())

    def fetch_value(self, query: str, *values: Any) -> Any:
        """한 칸만 읽는다."""
        return self.fetch_rows(query, *values)[0][0]

    def fetch_rows(self, query: str, *values: Any) -> list[tuple]:
        return self.connection.execute(query, values).fetchall()

    def find_place(self, name: str) -> int:
        """메모리에서의 회사의 자리."""
        names = [company.name for company in self.graph.companies.nodes]
        return names.index(name)

    def _open_coverage(self) -> None:
        with self.workspace.open_batch(COVERED_FROM) as batch:
            for data in (NEWS, DISCLOSURE, THEME_DATA):
                start = CoverageStart(data, SOURCE, COVERED_FROM)
                open_coverage(self.workspace, batch, start, COVERED_FROM)

    def _create_builder(self) -> LiveBuilder:
        parameters = Parameters()
        desk = QuestionDesk(
            self._answers, self.reader, parameters.reader_give_up_count
        )
        queue = ReadingQueue(InlineExecutor(), parameters.reader_wait_seconds)
        return LiveBuilder(self.workspace, desk, queue, self._prices)


def create_contract_fields(
    amount: str = "2,000,000,000",
    buyer: str = "가상전자",
    **changes: str,
) -> dict[str, str]:
    """공급계약 공시의 표. 표의 이름은 띄어쓰기까지 진짜 공시와 같다."""
    fields = {
        "판매ㆍ공급계약 내용": "가상 부품 공급",
        "계약금액(원)": amount,
        "최근 매출액(원)": "100,000,000,000",
        "계약상대방": buyer,
        "시작일": "2026-06-01",
        "종료일": "2027-05-31",
        "계약(수주)일자": "2026-06-01",
    }
    return {**fields, **changes}


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 기사 읽기, 같은 일인지 묻기, 넣기, 그 결과로 다시 묻기까지
_ROUND_COUNT = 5
