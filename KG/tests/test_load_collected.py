"""수집기가 모아 둔 공시를 넣는 것 (검증 1, 4, 6). 자료는 모두 지어낸 것이다."""

import json
from datetime import date, time
from pathlib import Path
from typing import Any

import pytest
from kit import CONTRACT_TITLE, CORRECTION_TITLE, MovableClock
from psycopg import Connection

from knowledge_graph.errors import GraphError
from knowledge_graph.load_collected import load_collected
from knowledge_graph.load_sample import load_sample
from knowledge_graph.load_times import ListedTimes, load_times
from knowledge_graph.moments import (
    convert_moment,
    find_day_start,
    parse_moment,
)
from knowledge_graph.prices.daily_prices import FixedPrices
from knowledge_graph.rebuild import rebuild
from knowledge_graph.source_rows import Article, Disclosure, ThemeMember
from knowledge_graph.sources.collected_folder import read_collected_folder
from knowledge_graph.sources.sample_source import read_sample
from knowledge_graph.sources.source_store import (
    save_articles,
    save_disclosures,
    save_theme_members,
)
from knowledge_graph.storage.database import connect_database

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

TAKEN_AT = parse_moment("2026-06-10T18:00:00+09:00")
LISTED_AT = parse_moment("2026-06-05T10:00:30+09:00")
RECEIVED_AT = parse_moment("2026-06-05T10:01:00+09:00")


def test_rows_of_collector_become_source_rows(tmp_path: Path) -> None:
    data = read_collected_folder(_write_folder(tmp_path))
    assert [item.market for item in data.companies] == [
        "KOSDAQ",
        "KOSPI",
        None,
    ]
    assert data.unlisted_names == ("Gasang Trading", "가상상사")
    assert data.taken_at == TAKEN_AT
    first, correction, live, unread = data.disclosures
    assert convert_moment(first.published_at).time() == time(14, 33)
    assert first.is_time_known and not first.is_live
    assert first.link.endswith("rcpNo=20260601000001")
    assert correction.published_at == find_day_start(date(2026, 6, 3))
    assert not correction.is_time_known
    assert correction.fields is not None
    assert correction.fields[0] == ("정정관련 공시서류제출일", "2026-06-01")
    assert live.is_live and live.is_time_known
    assert (live.published_at, live.received_at) == (LISTED_AT, RECEIVED_AT)
    assert unread.fields is None


def test_missing_file_is_told(tmp_path: Path) -> None:
    folder = _write_folder(tmp_path)
    (folder / "disclosure_times.tsv").unlink()
    with pytest.raises(GraphError, match="disclosure_times"):
        read_collected_folder(folder)


def test_v6_collected_contracts_become_relations(
    empty_url: str, clock: MovableClock, tmp_path: Path
) -> None:
    """정정은 같은 관계의 새 줄이고, 두 번 넣어도 늘지 않는다."""
    clock.set(TAKEN_AT)
    data = read_collected_folder(_write_folder(tmp_path))
    names = tmp_path / "var" / "unlisted_names.txt"
    with connect_database(empty_url) as connection:
        assert load_collected(connection, data, FixedPrices(), names) == 4
        before = _read_relations(connection)
        assert load_collected(connection, data, FixedPrices(), names) == 0
        assert _read_relations(connection) == before
        coverage = connection.execute(
            "SELECT source, starts_at, ends_at, complete FROM 지식.coverage "
            "WHERE data = '공시' ORDER BY seq"
        ).fetchall()
    assert [row[:2] for row in before] == [
        ("990010", date(2027, 6, 1)),
        ("990010", date(2028, 1, 1)),
        ("990030", date(2027, 6, 1)),
    ]
    # 나온 시각을 알면 1분 뒤, 날짜만 알면 다음 날 0시에 안 것이다
    assert str(before[0][2]) == "2026-06-01 14:34:00"
    assert str(before[1][2]) == "2026-06-04 00:00:00"
    assert coverage[-1][2] == convert_moment(TAKEN_AT)
    assert all(row[0] == "dart" and not row[3] for row in coverage)
    assert names.read_text(encoding="utf-8").splitlines()[1] == "가상상사"


def test_v1_evening_contract_is_known_from_its_accepted_day(
    empty_url: str, clock: MovableClock, tmp_path: Path
) -> None:
    """금요일 저녁에 나왔고 접수일은 월요일이다. 두 번 넣어도 같다."""
    clock.set(TAKEN_AT)
    data = read_collected_folder(_write_folder(tmp_path))
    evening = parse_moment("2026-05-29T18:52:00+09:00")
    listed = ListedTimes(
        days=frozenset({date(2026, 5, 29), date(2026, 6, 1)}),
        moments={"20260601000001": evening},
    )
    names = tmp_path / "unlisted_names.txt"
    with connect_database(empty_url) as connection:
        load_collected(connection, data, FixedPrices(), names)
        for _ in range(2):
            load_times(connection, listed, is_check=False)
            rebuild(connection, FixedPrices())
            first = _read_relations(connection)[0]
            assert str(first[2]) == "2026-06-01 00:01:00"
            published_at = connection.execute(
                "SELECT published_at FROM 원본.disclosures WHERE id = %s",
                ["20260601000001"],
            ).fetchone()
            assert published_at == (convert_moment(evening),)


def test_real_rows_of_other_collectors_do_not_stop_it(
    empty_url: str, clock: MovableClock, tmp_path: Path
) -> None:
    """수집기가 기사, 테마, 다른 공시를 먼저 넣었어도 공급 관계는 같다."""
    clock.set(TAKEN_AT)
    data = read_collected_folder(_write_folder(tmp_path))
    names = tmp_path / "unlisted_names.txt"
    with connect_database(empty_url) as connection:
        load_collected(connection, data, FixedPrices(), names)
        before = _read_relations(connection)
        _save_other_rows(connection)
        assert load_collected(connection, data, FixedPrices(), names) == 0
        assert _read_relations(connection) == before


def test_collected_is_never_mixed_with_sample(
    empty_url: str, clock: MovableClock, tmp_path: Path
) -> None:
    clock.set(TAKEN_AT)
    data = read_collected_folder(_write_folder(tmp_path))
    names = tmp_path / "unlisted_names.txt"
    with connect_database(empty_url) as connection:
        load_sample(connection, read_sample(), FixedPrices())
        with pytest.raises(GraphError, match="sample"):
            load_collected(connection, data, FixedPrices(), names)
    assert not names.exists()


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_TABLE = (
    ("1. 판매ㆍ공급계약 구분", "기타"),
    ("- 체결계약명", "가상 부품 공급"),
    ("계약금액 총액(원)", "2,000,000,000"),
    ("최근 매출액(원)", "100,000,000,000"),
    ("3. 계약상대", "가상전자(주)"),
    ("시작일", "2026-06-01"),
    ("종료일", "2027-05-31"),
    ("7. 계약(수주)일", "2026-06-01"),
)


def _write_folder(path: Path) -> Path:
    folder = path / "collected"
    folder.mkdir()
    companies = [
        _create_company("가상소재", "990010", "K"),
        _create_company("가상전자", "990020", "Y"),
        _create_company("가상항공", "990030", "E"),
        _create_company("가상상사", "", "", "Gasang Trading"),
    ]
    contracts = [
        _create_contract("20260601000001", "2026-06-01"),
        _create_contract(
            "20260603000001",
            "2026-06-03",
            report_nm=CORRECTION_TITLE,
            origin_dt="2026-06-01",
            fields=_change_table("종료일", "2027-12-31"),
        ),
        _create_contract(
            "20260605000001",
            "2026-06-05",
            stock_code="990030",
            live=1,
            listed_at=LISTED_AT,
            received_at=RECEIVED_AT,
        ),
        _create_contract("20260608000001", "2026-06-08", fields="[]"),
        _create_contract("20260609000001", "2026-06-09", stock_code=""),
    ]
    _write_lines(folder / "companies.jsonl", companies)
    _write_lines(folder / "contracts.jsonl", contracts)
    times = "20260601000001\t14:33\n"
    (folder / "disclosure_times.tsv").write_text(times, encoding="utf-8")
    (folder / "taken_at.txt").write_text(f"{TAKEN_AT}\n", encoding="utf-8")
    return folder


def _save_other_rows(connection: Connection) -> None:
    article = Article(
        source="naver",
        source_id="https://example.com/1",
        published_at=RECEIVED_AT,
        received_at=RECEIVED_AT,
        title="가상소재, 새 공장 짓는다",
        summary=None,
        press=None,
        link=None,
        codes=(),
        is_live=False,
    )
    member = ThemeMember(
        day=date(2026, 6, 5),
        theme_code="T1",
        theme_name="가상 테마",
        stock="990010",
        source="ls",
        received_at=RECEIVED_AT,
    )
    report = Disclosure(
        id="20260605000009",
        source="dart",
        company_code="990010",
        title="임원ㆍ주요주주특정증권등소유상황보고서",
        published_at=LISTED_AT,
        received_at=RECEIVED_AT,
        fields=None,
        link="https://example.com/2",
        is_live=False,
    )
    save_articles(connection, [article])
    save_theme_members(connection, [member])
    save_disclosures(connection, [report])


def _create_company(
    name: str, code: str, market: str, name_en: str = ""
) -> dict[str, Any]:
    return {
        "corp_name": name,
        "corp_eng_name": name_en,
        "stock_code": code,
        "corp_cls": market,
    }


def _create_contract(number: str, day: str, **changes: Any) -> dict[str, Any]:
    row = {
        "rcept_no": number,
        "rcept_dt": day,
        "stock_code": "990010",
        "report_nm": CONTRACT_TITLE,
        "fields": json.dumps(_TABLE, ensure_ascii=False),
        "origin_dt": None,
        "received_at": str(TAKEN_AT),
        "live": 0,
        "listed_at": 0,
    }
    return {**row, **changes}


def _change_table(name: str, value: str) -> str:
    return json.dumps(list({**dict(_TABLE), name: value}.items()))


def _write_lines(path: Path, rows: list[dict[str, Any]]) -> None:
    lines = [json.dumps(row, ensure_ascii=False) for row in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _read_relations(connection: Connection) -> list[tuple]:
    """회사와 회사를 이은 것만. 테마는 회사로 가는 선이 아니다."""
    return connection.execute(
        "SELECT c.code, (r.ends_at AT TIME ZONE 'Asia/Seoul')::date, "
        "r.known_at AT TIME ZONE 'Asia/Seoul' FROM 지식.relations r "
        "JOIN 지식.companies c ON c.id = r.from_company_id "
        "WHERE r.to_company_id IS NOT NULL ORDER BY r.seq"
    ).fetchall()
