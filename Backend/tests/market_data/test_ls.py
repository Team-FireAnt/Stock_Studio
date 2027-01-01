"""LS증권의 말을 우리 모양으로 바꾸기, 등록 나누기, 토큰. 근거는 인프라 명세/지금-규칙.md 1번이다."""

from __future__ import annotations

import json
import time
from dataclasses import replace

import pytest

from market_data import ls
from market_data.config import Config
from market_data.ls import BOOK, INDEX, NEWS, TRADE, Answer, Registration, Row
from market_data.tick import Tick
from shared import clock
from tests.market_data.conftest import DAY

NOW = clock.at(DAY, 9, 30, 1) + 0.25

TRADE_BODY = {
    "shcode": "990010", "chetime": "093000", "exchname": "NXT", "price": "71100", "cvolume": "12", "cgubun": "+", "volume": "1820012", "mdchecnt": "10", "mschecnt": "20",
    "mdvolume": "900000", "msvolume": "920012", "change": "200", "sign": "5", "value": "129000", "open": "71000", "status": "00",
}  # fmt: skip


def message(tr_code: str, tr_key: str, body: dict[str, str] | None, **header: str) -> str:
    return json.dumps({"header": {"tr_cd": tr_code, "tr_key": tr_key, **header}, "body": body})


def test_reads_a_trade() -> None:
    tick = ls.read_message(message(TRADE, "U990010   ", TRADE_BODY), NOW, "key_1")
    assert tick == Tick("990010", clock.at(DAY, 9, 30), int(NOW * 1_000_000), "NXT", 71_100, 12, "buy", 1_820_012, 10, 20, 900_000, 920_012, 129_000, -200, "key_1")


@pytest.mark.parametrize(("letter", "side"), [("+", "buy"), ("-", "sell"), ("", "unknown"), (" ", "unknown")])
def test_side_of_a_trade(letter: str, side: str) -> None:
    tick = ls.read_message(message(TRADE, "U990010   ", {**TRADE_BODY, "cgubun": letter}), NOW, "key_1")
    assert isinstance(tick, Tick) and tick.side == side


@pytest.mark.parametrize(("sign", "change"), [("1", 200), ("2", 200), ("3", 0), ("4", -200), ("5", -200)])
def test_sign_of_the_change(sign: str, change: int) -> None:
    tick = ls.read_message(message(TRADE, "U990010   ", {**TRADE_BODY, "sign": sign}), NOW, "key_1")
    assert isinstance(tick, Tick) and tick.change == change


def test_reads_an_orderbook() -> None:
    body = {"hotime": "093000", "shcode": "990010", "unt_totofferrem": "550", "unt_totbidrem": "660"}
    for i in range(1, 11):
        body |= {f"offerho{i}": str(100 + i), f"bidho{i}": str(100 - i), f"unt_offerrem{i}": str(i), f"unt_bidrem{i}": str(i * 2), f"offerrem{i}": "9999"}
    row = ls.read_message(message(BOOK, "U990010   ", body), NOW, "key_1")
    assert isinstance(row, Row) and row.table == "ticks_orderbook"
    symbol, ts, received, source, key, venue, ask_prices, ask_volumes, bid_prices, bid_volumes, total_ask, total_bid, raw = row.values
    assert (symbol, ts, received, source, key, venue, raw) == ("990010", clock.at(DAY, 9, 30) * 1_000, int(NOW * 1_000_000), "LS", "key_1", "UN", "")
    assert (ask_prices[0], ask_prices[9], bid_prices[0], bid_prices[9]) == (101, 110, 99, 90)
    assert (ask_volumes[1], bid_volumes[1], total_ask, total_bid) == (2, 4, 550, 660)  # KRX와 NXT를 합친 잔량을 쓴다


def test_reads_market_state_and_indices() -> None:
    state = ls.read_message(message("JIF", "0", {"jangubun": "1", "jstatus": "21"}), NOW, "k")
    assert isinstance(state, Row) and state.values[5:8] == ("KOSPI", "market", "21")
    index = ls.read_message(message("IJ_", "001", {"time": "093000", "jisu": "2712.34", "sign": "5", "change": "10.00", "drate": "9.99", "upcode": "001"}), NOW, "k")
    assert isinstance(index, Row) and index.values[8:11] == (2712.34, -10.0, round(-10 / 2722.34 * 100, 2))  # LS의 등락률은 쓰지 않는다
    assert ls.read_message(message("IJ_", "101", {"time": "093000", "jisu": "300.00", "upcode": "101"}), NOW, "k") is None


VI_BODY = {
    "shcode": "000000000", "ref_shcode": "990030", "ex_shcode": "U990030", "exchname": "1X", "krx_vi_gubun": "1", "krx_time": "092901", "krx_vi_trgprice": "12300",
    "krx_svi_recprice": "0", "krx_dvi_recprice": "0", "nxt_vi_gubun": "", "nxt_time": "", "nxt_vi_trgprice": "0", "nxt_svi_recprice": "0", "nxt_dvi_recprice": "0",
}  # fmt: skip


def read_vi(**changes: str) -> list[tuple[object, ...]]:
    """(종목, 시각, 거래소, 종류, 상태, 가격)만 본다."""
    rows = ls.read_message(message("UVI", "0000000000", {**VI_BODY, **changes}), NOW, "k")
    assert isinstance(rows, list) and all(row.table == "market_events" for row in rows)
    return [(row.values[0], row.values[1], *row.values[5:9]) for row in rows]


def test_a_vi_is_one_row_for_each_venue() -> None:
    krx = ("990030", clock.at(DAY, 9, 29, 1) * 1_000, "KRX", "vi")
    assert read_vi() == [(*krx, "static", 12_300)]
    both = read_vi(krx_vi_gubun="0", nxt_vi_gubun="2", nxt_time="092902", nxt_vi_trgprice="12500")
    assert both == [(*krx, "off", 12_300), ("990030", clock.at(DAY, 9, 29, 2) * 1_000, "NXT", "vi", "dynamic", 12_500)]
    assert read_vi(ref_shcode="", krx_vi_gubun="7") == [(*krx, "7", 12_300)]  # 모르는 구분을 해제로 바꾸지 않는다


def test_a_vi_without_a_state_is_reported(caplog: pytest.LogCaptureFixture) -> None:
    assert read_vi(krx_vi_gubun="") == [] and "no state for KRX or NXT" in caplog.text


def test_nxt_market_state() -> None:
    state = ls.read_message(message("JIF", "0", {"jangubun": "6", "jstatus": "21"}), NOW, "k")
    assert isinstance(state, Row) and state.values[5] == "NXT"


def test_registration_result_is_not_a_price() -> None:
    assert ls.read_message(message(TRADE, "U990010   ", None, rsp_cd="00000", rsp_msg="ok"), NOW, "k") == Answer(TRADE, "U990010   ", "00000", "ok")
    assert ls.read_message(message(TRADE, "U990010   ", None), NOW, "k") is None
    assert ls.read_message(message("XYZ", "", {"a": "1"}), NOW, "k") is None


NEWS_BODY = {"date": "20261230", "time": "093000", "id": "17", "realkey": "k1", "title": "[시험] A&amp;B 수주", "code": "000000990010", "bodysize": "10", "categoryid": "01", "codeaccu": "C"}


def test_reads_a_news_title() -> None:
    row = ls.read_message(message(NEWS, "NWS001", NEWS_BODY), NOW, "key_1")
    assert isinstance(row, Row) and row.table == "ls_news"
    assert row.values[:-1] == ("k1", clock.at(DAY, 9, 30) * 1_000, int(NOW * 1_000_000), "LS", "key_1", "17", "[시험] A&B 수주", "000000990010", "01", "C")
    assert json.loads(row.values[-1]) == NEWS_BODY
    assert ls.read_message(message(NEWS, "NWS001", {**NEWS_BODY, "title": " "}), NOW, "k") is None


@pytest.mark.parametrize("day", ["", "20200101", "20261399"])
def test_news_with_a_strange_date_uses_the_received_time(day: str) -> None:
    row = ls.read_message(message(NEWS, "NWS001", {**NEWS_BODY, "date": day}), NOW, "k")
    assert isinstance(row, Row) and row.values[1] == int(NOW * 1_000)


def test_broken_letters_in_a_title_do_not_lose_the_news() -> None:
    text = message(NEWS, "NWS001", {**NEWS_BODY, "title": "가나@다"}).encode().replace(b"@", b"\xb0\n")
    row = ls.read_message(text, NOW, "k")
    assert isinstance(row, Row) and row.values[6].endswith("\n" + json.loads('"\\ub2e4"'))


# --- 등록 나누기 ---


def test_trades_are_registered_before_orderbooks(config: Config) -> None:
    codes = [f"{i:06d}" for i in range(250)]
    plan = ls.allocate(codes, ["a", "b"], config)
    assert ls.add_others(plan, config)
    seen = []
    for sessions in plan.values():
        assert len(sessions) <= config.sessions_per_key
        for session in sessions:
            assert len(session) <= config.registrations_per_session
            stocks = [each.tr_code for each in session if each.tr_code in (TRADE, BOOK)]
            assert stocks == sorted(stocks, key=[TRADE, BOOK].index)
            seen += [each for each in session if each.tr_code == TRADE]
    assert sorted(seen) == sorted(Registration(TRADE, f"U{code}   ") for code in codes)
    with_others = [session for sessions in plan.values() for session in sessions if any(each.tr_code == INDEX for each in session)]
    assert len(with_others) == 1
    assert [each.tr_code for each in with_others[0][-4:]] == ["UVI", "JIF", INDEX, INDEX]  # 지수가 맨 뒤다
    with_news = [session for sessions in plan.values() for session in sessions if any(each.tr_code == NEWS for each in session)]
    assert len(with_news) == 1 and with_news[0] is not with_others[0] and with_news[0][-1] == Registration(NEWS, "NWS001")


def test_news_shares_a_session_when_there_is_only_one(config: Config) -> None:
    plan = ls.allocate(["990010"], ["a"], config)
    assert ls.add_others(plan, config) and plan["a"][0][-1].tr_code == NEWS
    full = ls.allocate([f"{i:06d}" for i in range(300)], ["a"], config)
    assert not ls.add_others(full, config)  # 자리가 없으면 종목만 받는다


def test_too_many_stocks_for_a_key_is_refused(config: Config) -> None:
    ls.allocate([f"{i:06d}" for i in range(300)], ["a"], config)
    with pytest.raises(SystemExit, match="sessions"):
        ls.allocate([f"{i:06d}" for i in range(301)], ["a"], config)


async def test_registrations_are_spread_over_time() -> None:
    pace = ls.Pace(200)
    started = time.monotonic()
    for _ in range(41):
        await pace.wait()
    assert time.monotonic() - started >= 40 / 200


# --- 키와 토큰 ---


def test_sample_mode_never_reads_real_keys(config: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("test_A_LS_app_key", "a-real-key")
    local = replace(config, ls_rest_url="http://127.0.0.1:1", ls_ws_url="ws://127.0.0.1:1/websocket")
    keys = ls.read_keys(local)
    assert [key.app_key for key in keys] == ["test_A", "test_B"]
    assert "a-real-key" not in repr(keys)
    for changes in ({"ls_rest_url": "https://openapi.example.com:8080"}, {"ls_ws_url": "wss://openapi.example.com:9443/websocket"}):
        with pytest.raises(SystemExit, match="refused"):
            ls.read_keys(replace(local, **changes))


def test_live_mode_needs_every_key(config: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("test_A_LS_app_key", "secret-a")
    monkeypatch.setenv("test_A_LS_app_secret", "secret-b")
    with pytest.raises(SystemExit, match="test_B") as stopped:
        ls.read_keys(replace(config, source="live"))
    assert "secret" not in str(stopped.value)


@pytest.mark.parametrize("token", ["", "abc", "a.b.c", "a.e30.c"])
def test_unreadable_token_is_an_error(token: str) -> None:
    with pytest.raises(ls.LsError):
        ls._expiry(token)


def test_position_is_the_minute_and_how_many_to_skip() -> None:
    assert ls.position_at(clock.at(DAY, 9, 5), 40) == "0905000040"
    assert ls.position_at(clock.at(DAY, 15, 30), 9_980) == "1530009980"
