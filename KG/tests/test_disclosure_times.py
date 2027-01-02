"""공시가 나온 시각을 받고 넣는 것 (검증 1). 목록은 본뜬 모양으로 지어냈다."""

from datetime import date, time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from kit import CONTRACT_TITLE, BuildKit

from knowledge_graph.errors import CollectorError, GraphError
from knowledge_graph.fetch_times import fetch_times
from knowledge_graph.load_times import (
    ListedTimes,
    TimeCounts,
    load_times,
    read_times_folder,
)
from knowledge_graph.moments import (
    DAY,
    SECOND,
    convert_datetime,
    find_day_start,
    parse_moment,
)
from knowledge_graph.sources.dart_times import read_listed_times

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

THURSDAY = date(2026, 6, 4)
FRIDAY = date(2026, 6, 5)
MONDAY = date(2026, 6, 8)
FRIDAY_START = find_day_start(FRIDAY)
MINUTE = 60 * SECOND


class MadeList:
    """DART처럼 답한다. 적어 둔 날이 아니면 쉬는 날이다."""

    def __init__(self, pages: dict[tuple[str, date], list[str]]) -> None:
        self.asked_days: set[str] = set()
        self._pages = {
            (market, f"{day:%Y.%m.%d}"): texts
            for (market, day), texts in pages.items()
        }

    def read_page(self, url: str) -> str:
        address = urlsplit(url)
        query = parse_qs(address.query)
        market, day = address.path.rsplit("/")[-1], query["selectDate"][0]
        self.asked_days.add(day)
        pages = self._pages.get((market, day))
        if pages is None:
            return '<td class="no_data">검색된 자료가 없습니다.</td>'
        return pages[int(query["currentPage"][0]) - 1]


def test_v1_every_page_of_both_markets_is_read() -> None:
    pages = {
        ("mainY.do", FRIDAY): [
            _create_page("1/2", 3, ("18:14", "01"), ("15:31", "02")),
            _create_page("2/2", 3, ("07:30", "03")),
        ],
        ("mainK.do", FRIDAY): [_create_page("1/1", 1, ("09:00", "04"))],
    }
    assert read_listed_times(MadeList(pages).read_page, FRIDAY) == {
        _create_id("01"): time(18, 14),
        _create_id("02"): time(15, 31),
        _create_id("03"): time(7, 30),
        _create_id("04"): time(9, 0),
    }


def test_list_with_missing_rows_is_refused() -> None:
    """목록은 세 건이라는데 두 건만 읽혔으면 덜 받은 것이다."""
    page = _create_page("1/1", 3, ("18:14", "01"), ("15:31", "02"))
    made = MadeList({("mainY.do", FRIDAY): [page]})
    with pytest.raises(CollectorError, match="expected 3"):
        read_listed_times(made.read_page, FRIDAY)


def test_stopped_fetch_goes_on_from_the_missing_day(tmp_path: Path) -> None:
    """막히면 멈추고, 다시 켜면 받은 날은 묻지 않는다. 주말도 묻지 않는다."""
    blocked = ["<html>잠시 후 다시 이용해 주세요</html>"]
    page = _create_page("1/1", 1, ("09:00", "08"))
    pages = {("mainY.do", MONDAY): [page], ("mainY.do", FRIDAY): blocked}
    with pytest.raises(CollectorError, match="another page"):
        fetch_times(MadeList(pages).read_page, tmp_path, THURSDAY, MONDAY)
    assert [path.name for path in tmp_path.iterdir()] == ["2026-06-08.tsv"]

    opened = MadeList({("mainY.do", MONDAY): [page]})
    assert fetch_times(opened.read_page, tmp_path, THURSDAY, MONDAY) == 2
    assert opened.asked_days == {"2026.06.04", "2026.06.05"}
    assert read_times_folder(tmp_path) == ListedTimes(
        days=frozenset({THURSDAY, FRIDAY, MONDAY}),
        moments={_create_id("08"): parse_moment("2026-06-08T09:00:00+09:00")},
    )


def test_v1_listed_time_replaces_what_was_known(kit: BuildKit) -> None:
    listed = parse_moment("2026-06-05T14:33:00+09:00")
    only_day = _receive(kit, FRIDAY_START, False)
    other_minute = _receive(kit, listed - MINUTE, True)
    same_minute = _receive(kit, listed, True)
    unused = _receive(kit, FRIDAY_START, False, "주주총회소집공고")
    found = (only_day, other_minute, same_minute)
    times = ListedTimes(
        frozenset({FRIDAY}), dict.fromkeys((*found, unused), listed)
    )
    counts = TimeCounts(
        found=3, missing=0, unasked=0, compared=2, different=1
    )
    before = _read_times(kit)

    assert load_times(kit.connection, times, is_check=True) == counts
    assert _read_times(kit) == before

    assert load_times(kit.connection, times, is_check=False) == counts
    after = _read_times(kit)
    assert [after[key] for key in found] == [(listed, True)] * 3
    assert after[unused] == before[unused]

    load_times(kit.connection, times, is_check=False)
    assert _read_times(kit) == after


def test_v1_unlisted_disclosure_keeps_what_was_known(kit: BuildKit) -> None:
    """다른 곳에서 받은 시각도, 우리가 바로 받은 때도 그대로 둔다."""
    moment = parse_moment("2026-06-05T14:33:00+09:00")
    unlisted = _receive(kit, moment, True)
    live = kit.receive_disclosure(CONTRACT_TITLE, published_at=moment).id
    only_day = _receive(kit, FRIDAY_START, False)
    unasked = _receive(kit, moment - DAY, True)
    counts = load_times(
        kit.connection, ListedTimes(frozenset({FRIDAY}), {}), is_check=False
    )
    assert (counts.found, counts.missing, counts.unasked) == (0, 3, 1)
    assert _read_times(kit) == {
        unlisted: (moment, True),
        live: (moment, True),
        only_day: (FRIDAY_START, False),
        unasked: (moment - DAY, True),
    }


def test_v1_day_of_list_may_differ_from_received_day(kit: BuildKit) -> None:
    """18시가 지나 낸 것은 전날에, 첨부를 더한 것은 더한 날에 적혀 있다."""
    evening = parse_moment("2026-06-04T18:52:00+09:00")
    attached = parse_moment("2026-06-08T11:21:00+09:00")
    late = _receive(kit, FRIDAY_START, False)
    title = f"[첨부추가]{CONTRACT_TITLE}"
    changed = _receive(kit, FRIDAY_START, False, title)
    known = parse_moment("2026-06-05T14:10:00+09:00")
    changed_known = _receive(kit, known, True, title)
    times = ListedTimes(
        frozenset({THURSDAY, FRIDAY, MONDAY}),
        {late: evening, changed: attached, changed_known: attached},
    )
    for _ in range(2):
        counts = load_times(kit.connection, times, is_check=False)
        assert (counts.found, counts.missing) == (1, 2)
        assert _read_times(kit) == {
            late: (evening, True),
            changed: (FRIDAY_START, False),
            changed_known: (known, True),
        }


def test_broken_or_empty_folder_is_told(tmp_path: Path) -> None:
    with pytest.raises(GraphError, match="got none"):
        read_times_folder(tmp_path)
    (tmp_path / "2026-06-05.tsv").write_text("20260605000001", "utf-8")
    with pytest.raises(GraphError, match="2026-06-05"):
        read_times_folder(tmp_path)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _create_id(number: str) -> str:
    return f"202606050000{number}"


def _create_page(place: str, total: int, *rows: tuple[str, str]) -> str:
    lines = "".join(
        f"""
        <tr>
            <td>
                {written}
            </td>
            <td class="tL"><a href="#none">가상소재</a></td>
            <td class="tL"><a href="/dsaf001/main.do?rcpNo={_create_id(number)}"
                id="r_{_create_id(number)}">가상 공시</a></td>
            <td>2026.06.05</td>
        </tr>"""
        for written, number in rows
    )
    return (
        "<table><thead><tr><th>시간</th></tr></thead>"
        f"<tbody>{lines}</tbody></table>"
        f'<div class="pageInfo">[{place}] [총 {total}건]</div>'
    )


def _receive(
    kit: BuildKit,
    published_at: int,
    is_time_known: bool,
    title: str = CONTRACT_TITLE,
) -> str:
    return kit.receive_disclosure(
        title,
        published_at=published_at,
        is_live=False,
        is_time_known=is_time_known,
    ).id


def _read_times(kit: BuildKit) -> dict[str, tuple[int, bool]]:
    rows = kit.fetch_rows(
        "SELECT id, published_at, time_known FROM 원본.disclosures"
    )
    return {
        disclosure_id: (convert_datetime(published_at), is_time_known)
        for disclosure_id, published_at, is_time_known in rows
    }
