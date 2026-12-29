from datetime import date

import pytest
from fastapi.testclient import TestClient

import ranking
from live import Live
from replay import create_app

DAY = "2026-12-29"


def trade(code, market, price, volume, traded_value):
    return {"code": code, "name": code, "market": market, "price": price, "volume": volume,
            "traded_value": traded_value, "time": f"{DAY}T10:00:0{code[-1]}+09:00"}


TRADES = [
    trade("000001", "KOSPI", 110, 5, 500),
    trade("000002", "KOSDAQ", 90, 9, 900),
    trade("000003", "KOSPI", 105, 7, 700),
    trade("000004", "KOSDAQ", 100, 1, 100),  # 전일과 같다
    trade("000005", "KOSPI", 100, 3, 300),  # 전일 종가를 모른다
]


@pytest.fixture
def reads(monkeypatch):
    """28일은 쉬는 날이고, 000003은 바로 앞 거래일(27일)에 거래가 없던 가짜 서버."""
    asked = []

    def query(sql, codes, **parameters):
        asked.append((sql, codes, parameters.get("param_day")))
        if sql is ranking.LAST_DAY_QUERY:
            return iter([{"day": DAY}])
        if sql is ranking.MARKET_QUERY:
            return iter([dict(row) for row in TRADES])
        if sql is ranking.REGULAR_CLOSE_QUERY:
            closed = parameters["param_day"] == "2026-12-28"
            return iter([] if closed else [{"code": code, "close": 100} for code in ("000001", "000002", "000004")])
        assert sql is ranking.OLDER_CLOSE_QUERY
        return iter([{"code": "000003", "close": 100}])

    monkeypatch.setattr(ranking, "query", query)
    monkeypatch.setattr(ranking, "snapshot", ranking.MarketSnapshot())
    return asked


@pytest.fixture
def client(reads):
    nothing = lambda *_: []  # noqa: E731
    with TestClient(create_app(nothing, Live(nothing, nothing, nothing, nothing), key="right")) as client:
        yield client


@pytest.mark.parametrize("asked, codes", [
    ("", ["000002", "000003", "000001", "000005", "000004"]),
    ("&sort=volume&count=2", ["000002", "000003"]),
    ("&sort=up", ["000001", "000003"]),
    ("&sort=down", ["000002"]),
    ("&market=KOSPI", ["000003", "000001", "000005"])])
def test_orders(client, asked, codes):
    answer = client.get(f"/ranking?key=right{asked}").json()
    assert [row["code"] for row in answer["rows"]] == codes
    assert [row["rank"] for row in answer["rows"]] == list(range(1, len(codes) + 1))
    assert answer["time"] == f"{DAY}T10:00:05+09:00"


def test_change_uses_the_last_day_with_trades(client, reads):
    rows = {row["code"]: row for row in client.get("/ranking?key=right").json()["rows"]}
    assert {code: (row["prev_close"], row["change_pct"]) for code, row in rows.items()} == {
        "000001": (100, 10.0), "000002": (100, -10.0), "000003": (100, 5.0), "000004": (100, 0.0), "000005": (None, None)}
    assert [day for sql, _, day in reads if sql is ranking.REGULAR_CLOSE_QUERY] == ["2026-12-28", "2026-12-27"]
    assert [codes for sql, codes, _ in reads if sql is ranking.OLDER_CLOSE_QUERY] == [["000003", "000005"]]


def test_reads_again_only_when_old(client, reads):
    for _ in range(3):
        client.get("/ranking?key=right")
    assert sum(sql is ranking.MARKET_QUERY for sql, _, _ in reads) == 1
    ranking.snapshot._read_at -= ranking.REFRESH_SECONDS
    client.get("/ranking?key=right")
    assert sum(sql is ranking.MARKET_QUERY for sql, _, _ in reads) == 2
    assert sum(sql is ranking.OLDER_CLOSE_QUERY for sql, _, _ in reads) == 1  # 전일 종가는 하루에 한 번만 찾는다


def test_prev_closes_change_with_the_day(reads):
    closes = ranking.PrevCloses()
    closes.find(date(2026, 12, 29), ["000001"])
    closes.find(date(2026, 12, 30), ["000001"])
    assert [day for _, _, day in reads] == ["2026-12-28", "2026-12-27", "2026-12-29"]


@pytest.mark.parametrize("path, status", [
    ("/ranking", 403), ("/ranking?key=right&sort=x", 422), ("/ranking?key=right&market=NXT", 422), ("/ranking?key=right&count=3001", 422)])
def test_wrong_requests(client, path, status):
    assert client.get(path).status_code == status


def test_database_failure(client, monkeypatch):
    def fail(*_, **__):
        raise RuntimeError("ClickHouse 조회 실패")

    monkeypatch.setattr(ranking, "query", fail)
    assert client.get("/ranking?key=right").status_code == 502
