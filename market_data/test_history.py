from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import history
from live import SEOUL, Live
from replay import create_app

TODAY = datetime(2026, 12, 29, 10, 0, tzinfo=SEOUL)


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return TODAY


def bar(at, close=100):
    return {"code": "000660", "time": at.isoformat(), "open": close - 1, "high": close + 5, "low": close - 5,
            "close": close, "volume": 10, "traded_value": 10 * close}


@pytest.fixture(autouse=True)
def server(monkeypatch):
    """체결이 있는 날마다 09:00, 09:01 봉이 있고, 그 앞은 LS 봉이 넉넉히 있는 가짜 서버."""
    reads = []

    def read_candles(day, minutes, codes):
        reads.append((day, minutes))
        if day != date(2026, 12, 25):
            for minute in (0, 1):
                yield bar(datetime(day.year, day.month, day.day, 9, minute, tzinfo=SEOUL), close=day.day * 10 + minute)

    def query(sql, codes, **parameters):
        reads.append(parameters)
        if sql is history.LS_MINUTE_QUERY:
            until = min(datetime.fromtimestamp(parameters["param_before"], SEOUL), datetime(2026, 12, 24, 20, tzinfo=SEOUL))
            return iter([bar(until - timedelta(minutes=ago)) for ago in range(parameters["param_count"], 0, -1)])
        assert sql is history.LS_DAILY_QUERY
        return iter([{"day": day, "code": "000660", "open": 1, "high": 9, "low": 1, "close": close, "volume": 5, "traded_value": 25}
                     for day, close in (("2026-12-23", 5), ("2026-12-24", 6))])

    monkeypatch.setattr(history, "datetime", Clock)
    monkeypatch.setattr(history, "read_candles", read_candles)
    monkeypatch.setattr(history, "query", query)
    history._read_finished_day.cache_clear()
    return reads


def times(answer):
    return [candle["time"][5:16] for candle in answer["candles"]]


def test_goes_back_over_days_without_trades():
    answer = history.read_past_candles("000660", "1m", TODAY, 5)
    assert times(answer) == ["12-24T19:59", "12-28T09:00", "12-28T09:01", "12-29T09:00", "12-29T09:01"]
    assert answer["more"]


def test_before_is_not_included():
    before = datetime(2026, 12, 28, 9, 1, tzinfo=SEOUL)
    assert times(history.read_past_candles("000660", "1m", before, 2)) == ["12-24T19:59", "12-28T09:00"]


def test_continues_into_ls_candles_without_a_gap_or_overlap():
    answer = history.read_past_candles("000660", "1m", datetime(2026, 12, 28, 9, 1, tzinfo=SEOUL), 3)
    assert times(answer) == ["12-24T19:58", "12-24T19:59", "12-28T09:00"]


def test_finished_days_are_read_once_but_today_every_time(server):
    for _ in range(2):
        history.read_past_candles("000660", "1m", TODAY, 3)
    assert server == [(date(2026, 12, 29), 1), (date(2026, 12, 28), 1), (date(2026, 12, 29), 1)]


def test_daily_candles_continue_with_our_own_until_yesterday():
    answer = history.read_past_candles("000660", "1d", TODAY, 10)
    assert not answer["more"]
    assert times(answer) == ["12-23T00:00", "12-24T00:00", "12-28T00:00"]
    assert answer["candles"][-1] == {
        "code": "000660", "time": "2026-12-28T00:00:00+09:00", "bar_close_time": "2026-12-29T00:00:00+09:00", "session": None,
        "open": 279, "high": 286, "low": 275, "close": 281, "volume": 20, "traded_value": 5610, "prev_close": 6}
    assert [candle["prev_close"] for candle in answer["candles"]] == [None, 5, 6]


@pytest.fixture
def client():
    live = Live(*[lambda *_: []] * 4)
    return TestClient(create_app(lambda *_: [], live, key="right"))


def test_http(client):
    url = "/candles?key=right&code=000660&count=1&before=2026-12-28T09:01:00"
    for zone in ("%2B09:00", "+09:00", ""):  # +를 그대로 쓰거나 시간대를 빼도 알아듣는다
        response = client.get(url + zone, headers={"Origin": "http://localhost:5173"})
        assert times(response.json()) == ["12-28T09:00"]
        assert response.headers["access-control-allow-origin"] == "*"


@pytest.mark.parametrize("path, status", [
    ("/candles?code=000660", 403), ("/stocks?key=wrong&codes=000660", 403), ("/orderbook?code=000660&at=2026-12-28T09:00:00", 403),
    ("/candles?key=right&code=660", 422), ("/candles?key=right&code=000660&interval=2m", 422),
    ("/candles?key=right&code=000660&count=1001", 422), ("/stocks?key=right&codes=000660,x", 422)])
def test_wrong_requests(client, path, status):
    assert client.get(path).status_code == status


def test_database_failure(client, monkeypatch):
    def fail(*_):
        raise RuntimeError("ClickHouse 조회 실패")

    monkeypatch.setattr(history, "read_candles", fail)
    assert client.get("/candles?key=right&code=000660").status_code == 502


def test_indices(monkeypatch):
    rows = [{"name": "KOSPI", "value": 2650.12, "change_pct": 0.42, "time": "2026-12-29T10:00:00+09:00"}]
    monkeypatch.setattr(history, "query", lambda sql, codes: iter(rows))
    nothing = lambda *_: []  # noqa: E731
    client = TestClient(create_app(nothing, Live(nothing, nothing, nothing, nothing), key="열쇠"))
    assert client.get("/indices", params={"key": "열쇠"}).json() == {"indices": rows}
    assert client.get("/indices").status_code == 403
