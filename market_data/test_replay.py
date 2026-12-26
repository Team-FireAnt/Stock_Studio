from datetime import date, datetime, time, timedelta

import pytest
from fastapi.testclient import TestClient

from replay import Playback, create_app

DAY = date(2026, 12, 19)


def candle(minute: str, code: str = "000660") -> dict:
    opened = datetime.fromisoformat(f"{DAY}T{minute}:00+09:00")
    return {"code": code, "time": opened.isoformat(),
            "bar_close_time": (opened + timedelta(minutes=1)).isoformat(), "close": 100}


# 09:02와 09:03은 거래가 없어 봉이 없다
CANDLES = [candle("09:00"), candle("09:01"), candle("09:04"), candle("09:04", "042700"), candle("09:05")]


def minutes(candles: list[dict]) -> list[str]:
    return [item["time"][11:16] for item in candles]


def play_through(step: float) -> list[dict]:
    playback = Playback(DAY, CANDLES, time(9, 0), 60, now=0)
    received, now = [], 0.0
    while not playback.is_finished:
        now += step
        received += playback.take_due(now)
    return received


@pytest.mark.parametrize("step", [0.1, 0.7, 3.0])
def test_every_candle_comes_once_in_order(step):
    assert play_through(step) == CANDLES


def test_candle_comes_only_after_it_closes():
    playback = Playback(DAY, CANDLES, time(9, 0), 1, now=0)
    assert playback.take_due(59.9) == []
    assert minutes(playback.take_due(60)) == ["09:00"]


def test_quiet_minutes_take_the_same_time():
    playback = Playback(DAY, CANDLES, time(9, 0), 60, now=0)
    playback.take_due(2)
    assert playback.seconds_until_next(2) == 3  # 09:02에서 09:05까지 3분, 60배속이면 3초


def test_pause_and_resume_do_not_skip():
    playback = Playback(DAY, CANDLES, time(9, 0), 60, now=0)
    playback.take_due(1)
    playback.pause(1.5)
    assert playback.take_due(1000) == []
    assert playback.seconds_until_next(1000) is None
    playback.resume(1000)
    assert playback.take_due(1000.4) == []
    assert minutes(playback.take_due(1000.5)) == ["09:01"]


def test_speed_change_keeps_the_current_time():
    playback = Playback(DAY, CANDLES, time(9, 0), 1, now=0)
    playback.set_speed(60, now=30)
    assert playback.time_at(30).strftime("%H:%M:%S") == "09:00:30"
    assert playback.seconds_until_next(30) == 0.5


def test_seek_gives_earlier_candles_as_history():
    playback = Playback(DAY, CANDLES, time(9, 2), 1, now=0)
    assert minutes(playback.history()) == ["09:00", "09:01"]
    playback.seek(time(9, 0), now=5)
    assert playback.history() == []
    assert minutes(playback.take_due(65)) == ["09:00"]


def test_clock_stops_at_the_last_candle_and_can_go_back():
    playback = Playback(DAY, CANDLES, time(9, 0), 60, now=0)
    playback.take_due(1000)
    assert playback.is_finished
    assert playback.time_at(1000).strftime("%H:%M") == "09:06"
    playback.seek(time(9, 4), now=1000)
    assert minutes(playback.take_due(1001)) == ["09:04", "09:04"]


@pytest.fixture
def client():
    return TestClient(create_app(lambda day, codes: CANDLES if day == DAY else []))


def test_socket_plays_to_the_end(client):
    with client.websocket_connect("/replay") as socket:
        socket.send_json({"type": "start", "day": str(DAY), "codes": ["000660"], "at": "09:05", "speed": 60})
        assert minutes(socket.receive_json()["candles"]) == ["09:00", "09:01", "09:04", "09:04"]
        assert socket.receive_json() == {
            "type": "state", "time": "2026-12-19T09:05:00+09:00", "playing": True, "speed": 60}
        assert socket.receive_json() == {"type": "candle", "candle": CANDLES[-1]}
        assert socket.receive_json() == {"type": "end"}


def test_viewers_do_not_affect_each_other(client):
    start = {"type": "start", "day": str(DAY), "codes": ["000660"], "at": "09:05", "speed": 60}
    with client.websocket_connect("/replay") as first, client.websocket_connect("/replay") as second:
        for socket in (first, second):
            socket.send_json(start)
            socket.receive_json(), socket.receive_json()
        first.send_json({"type": "pause"})
        assert first.receive_json()["playing"] is False
        assert second.receive_json()["type"] == "candle"


@pytest.mark.parametrize("message", [
    {"type": "pause"},
    {"type": "start", "day": "2026-12-20", "codes": ["000660"]},
    {"type": "start", "day": "2026-12-19", "codes": ["660"]},
    {"type": "start", "day": "2026-12-19", "codes": ["000660"], "speed": 7},
    {"type": "dance"},
])
def test_bad_request_gets_a_reason_and_keeps_the_connection(client, message):
    with client.websocket_connect("/replay") as socket:
        for _ in range(2):
            socket.send_json(message)
            answer = socket.receive_json()
            assert answer["type"] == "error" and answer["message"]


def test_broken_database_gets_a_reason_and_keeps_the_connection():
    def broken(day, codes):
        raise RuntimeError("ClickHouse 조회 실패")

    with TestClient(create_app(broken)).websocket_connect("/replay") as socket:
        for _ in range(2):
            socket.send_json({"type": "start", "day": str(DAY), "codes": ["000660"]})
            assert socket.receive_json()["type"] == "error"
