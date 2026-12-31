"""수집기를 켜고 끄는 것과, 받은 것을 넣는 것 (검증 4, 25)."""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import pytest
from kit import CONTRACT_TITLE, OPENED_AT, SOURCE, BuildKit

from knowledge_graph.clock import now
from knowledge_graph.errors import (
    CollectorError,
    GraphError,
    SourceDisabledError,
)
from knowledge_graph.graph.coverage import DISCLOSURE, NEWS
from knowledge_graph.settings import read_collector_names
from knowledge_graph.source_rows import Article, Disclosure
from knowledge_graph.sources.collector_runner import (
    CollectorGroup,
    CollectorRunner,
)
from knowledge_graph.sources.collectors import Collected, create_collectors

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass
class MadeCollector:
    """차례대로 하나씩 준다. None이면 받지 못한 것이다. 다 주면 빈 것이다."""

    answers: list[Collected | None]
    source: str = SOURCE
    data: tuple[str, ...] = (NEWS, DISCLOSURE)
    pause_seconds: float = 0.01
    wanted: list[Sequence[Article]] = field(default_factory=list)

    def collect(self, wanted: Sequence[Article]) -> Collected:
        self.wanted.append(wanted)
        answer = self.answers.pop(0) if self.answers else Collected()
        if answer is None:
            raise CollectorError("made-up: expected 200 but got 503")
        return answer


def test_collectors_are_off_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("KG_COLLECTORS", raising=False)
    assert create_collectors(read_collector_names()) == []


@pytest.mark.parametrize(
    "name", ["ls_news", "ls_themes", "naver_news", "dart"]
)
def test_collector_can_not_be_turned_on_before_answer(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """약관을 확인하기 전에는 켜 달라고 해도 켜지 않고 까닭을 말한다."""
    monkeypatch.setenv("KG_COLLECTORS", f" {name} ")
    with pytest.raises(SourceDisabledError, match=name):
        create_collectors(read_collector_names())


def test_unknown_collector_name_is_an_error() -> None:
    with pytest.raises(GraphError, match="expected one of"):
        create_collectors(["everything"])


def test_v25_runner_remembers_only_good_times(kit: BuildKit) -> None:
    runner = CollectorRunner(MadeCollector([None, Collected(), None]))
    runner.run_once(kit.connection)
    assert runner.status.last_good_at is None
    kit.clock.skip(60)
    good_at = now()
    runner.run_once(kit.connection)
    first = runner.status.last_good_at
    kit.clock.skip(60)
    runner.run_once(kit.connection)
    assert first is not None and first >= good_at
    assert runner.status.last_good_at == first


def test_runner_saves_and_asks_for_missing_body(kit: BuildKit) -> None:
    """본문이 없는 기사를 다음에 받을 때 달라고 한다."""
    collected = Collected(
        articles=[_create_article()], disclosures=[_create_disclosure()]
    )
    collector = MadeCollector([collected])
    runner = CollectorRunner(collector)
    for _ in range(2):
        runner.run_once(kit.connection)
    [article] = collector.wanted[1]
    assert article.title == "가상소재, 새 공장 짓는다"
    collector.answers.append(Collected(bodies={article.id: "본문이다."}))
    for _ in range(2):
        runner.run_once(kit.connection)
    assert collector.wanted[-1] == []
    assert kit.fetch_value("SELECT count(*) FROM 원본.disclosures") == 1


def test_group_runs_until_closed_and_reports_crash(kit: BuildKit) -> None:
    group = CollectorGroup(kit.url, [MadeCollector([Collected()])])
    _wait_until(lambda: group.find_statuses()[0].last_good_at is not None)
    group.close()
    broken = MadeCollector(["not collected"])  # type: ignore[list-item]
    crashed = CollectorGroup(kit.url, [broken])
    with pytest.raises(AttributeError):
        _wait_until(lambda: crashed.find_statuses() is None)
    crashed.close()


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_WAIT_SECONDS = 5


def _create_article() -> Article:
    return Article(
        source=SOURCE,
        source_id="1",
        published_at=OPENED_AT,
        received_at=OPENED_AT,
        title="가상소재, 새 공장 짓는다",
        summary=None,
        press=None,
        link=None,
        codes=(),
        is_live=True,
    )


def _create_disclosure() -> Disclosure:
    return Disclosure(
        id="made-up-1",
        source=SOURCE,
        company_code="990010",
        title=CONTRACT_TITLE,
        published_at=OPENED_AT,
        received_at=OPENED_AT,
        fields=None,
        link="https://example.com/disclosures/1",
        is_live=True,
    )


def _wait_until(is_done: Callable[[], bool]) -> None:
    """수집기는 다른 스레드에서 돈다."""
    deadline = time.monotonic() + _WAIT_SECONDS
    while not is_done():
        assert time.monotonic() < deadline, "the collector did not answer"
        time.sleep(0.01)
