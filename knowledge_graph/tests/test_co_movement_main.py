from datetime import date, datetime, timedelta

import pytest

from knowledge_graph.co_movement.__main__ import main
from knowledge_graph.co_movement.link_score import LinkParameters
from knowledge_graph.co_movement.monthly_links import create_monthly_links
from knowledge_graph.co_movement.stock_moves import (
    create_returns,
    create_stock_moves,
)
from knowledge_graph.supply.contract_period import KOREA_TIME
from knowledge_graph.supply.relation import (
    Relation,
    RelationStatus,
    RelationType,
)
from knowledge_graph.supply.relation_store import write_relations
from knowledge_graph.tests.price_helpers import create_days

DAYS = create_days(60, date(2024, 11, 1))
JANUARY = next(i for i, day in enumerate(DAYS) if day.year == 2025
                and day.month == 1)
OPTIONS = ("--from", "2025-01-01", "--to", "2025-01-31", "--window", "20")
CODES = ("000660", "042700", "005960", "005930")


def create_relation(number, seller, known_at, **changes):
    values = {
        "relation_id": f"{number}", "relation_type": RelationType.SUPPLY,
        "from_id": seller, "to_id": "000660", "contract_id": f"{number}",
        "status": RelationStatus.ACTIVE, "known_at": known_at,
        "valid_until": date(2026, 1, 1), "evidence": "근거",
        "source_url": "https://dart.fss.or.kr",
    }
    return Relation(**(values | changes))


def create_closes():
    """042700은 000660과 같이, 005960은 반대로 움직인다."""
    closes = {code: [100_000] for code in CODES}
    for i in range(1, len(DAYS)):
        change = 0.05 if i % 2 else -0.04
        steps = (change, change * 0.8, -change, 0.001 * (i % 3))
        for code, step in zip(CODES, steps):
            closes[code].append(round(closes[code][-1] * (1 + step)))
    return closes


def create_moves(closes):
    returns = {
        code: create_returns(dict(zip(DAYS, row)), DAYS)
        for code, row in closes.items()
    }
    return create_stock_moves(returns, dict.fromkeys(CODES, "KOSDAQ"))


KNOWN = datetime(2024, 11, 1, tzinfo=KOREA_TIME)
RELATIONS = [
    create_relation(1, "042700", KNOWN), create_relation(2, "005960", KNOWN)
]


def find_months(relations=RELATIONS, closes=None):
    return create_monthly_links(
        relations, create_moves(closes or create_closes()), DAYS,
        date(2025, 1, 1), LinkParameters(20, 0.3),
    )


def find_sellers(month):
    return [link.seller for link in month.links]


def test_v27_later_prices_do_not_change_links():
    closes = create_closes()
    for row in closes.values():
        row[JANUARY:] = [row[JANUARY - 1]] * (len(DAYS) - JANUARY)
    assert find_months(closes=closes)[0].links == find_months()[0].links


@pytest.mark.parametrize("late, expected", [
    (timedelta(0), ["005960", "042700"]),
    (timedelta(seconds=1), ["042700"]),
])
def test_v27_uses_relations_known_at_month_start(late, expected):
    start = datetime.combine(DAYS[JANUARY], datetime.min.time(), KOREA_TIME)
    relations = [
        RELATIONS[0], create_relation(2, "005960", start + late)
    ]
    assert find_sellers(find_months(relations)[0]) == expected


def test_v29_months_add_up_and_split_by_calendar():
    months = find_months()
    assert [month.started_on.month for month in months] == [1]
    result = months[0].result
    days = len(DAYS) - JANUARY
    risen = sum(i % 2 for i in range(JANUARY, len(DAYS)))
    assert 0 < risen < days
    assert (result.linked.hits, result.linked.total) == (risen, risen)
    assert (result.unlinked.hits, result.unlinked.total) == (0, risen)


@pytest.fixture
def directory(tmp_path):
    prices = tmp_path / "prices"
    prices.mkdir()
    closes = create_closes()

    def write(name, lines):
        text = "".join(f"{line}\n" for line in lines)
        (prices / name).write_text(text, encoding="utf-8")

    write("index_daily.tsv", (f"KOSPI\t{day:%Y%m%d}\t100" for day in DAYS))
    write("markets.tsv", (f"{code}\tKOSDAQ" for code in sorted(CODES)))
    write("daily.tsv", (
        f"{code}\t{day:%Y%m%d}\t{close}\t100\t1000"
        for code in sorted(CODES) for day, close in zip(DAYS, closes[code])
    ))
    write("krx_daily.tsv", ())
    write("minute_close.tsv", ())
    write_relations(tmp_path / "relations.jsonl", RELATIONS)
    return tmp_path


def test_v30_report_has_counts_and_limits(directory, capsys):
    assert main([str(directory), *OPTIONS]) == 0
    report = capsys.readouterr().out
    assert "최근 20거래일, 점수 0.3 이상" in report
    assert "2025-01  선 있음 " in report
    assert "번 중" in report and "합계" in report
    assert "보고 나서 산 결과가 아니다" in report
    for word in ("때문에", "예상", "추천"):
        assert word not in report


def test_v29_does_not_read_after_last_day(directory, capsys):
    main([str(directory), *OPTIONS])
    before = capsys.readouterr().out
    path = directory / "prices" / "index_daily.tsv"
    with path.open("a", encoding="utf-8") as file:
        file.write("KOSPI\t20250203\t100\n")
    main([str(directory), *OPTIONS])
    assert capsys.readouterr().out == before


def test_v30_no_trading_day_is_an_error(directory, capsys):
    options = ("--from", "2030-01-01", "--to", "2030-02-01")
    assert main([str(directory), *options]) == 1
    assert "expected trading days" in capsys.readouterr().err
