"""1분봉 파일을 읽는 저장소. 손으로 적은 작은 파일로, 끝난 봉만 보이는지와 틀린 파일을 알려 주는지 확인한다."""
from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest

from app.market import rules, universe
from app.market.candle_store import CandleStore, Unreadable, folder_problem

STOCKS = universe.load_bundled()
HYNIX, HANMI = "000660", "042700"
DAY, NEXT, FAR = date(2026, 12, 23), date(2026, 12, 24), date(2026, 12, 28)  # 이어진 세 거래일
LATER = rules.at(date(2027, 3, 2), time(12))  # 파일에 담긴 날이 모두 지난 때


def at(clock: str, day: date = DAY) -> int:
    return rules.at(day, time.fromisoformat(clock))


def bar(clock: str, close: int, *, code: str = HANMI, day: date = DAY, opened: int | None = None, high: int = 0, low: int = 0,
        volume: int = 10, prev: int | None = 100_000) -> dict:
    """1분봉 한 줄. 시가, 고가, 저가를 적지 않으면 종가와 같다."""
    start = datetime.combine(day, time.fromisoformat(clock), rules.KST)
    opened = opened or close
    return {"code": code, "time": start.isoformat(), "bar_close_time": (start + timedelta(minutes=1)).isoformat(),
            "session": rules.part_of_day(start.timestamp()), "open": opened, "high": high or max(opened, close),
            "low": low or min(opened, close), "close": close, "volume": volume, "traded_value": volume * close, "prev_close": prev}


def write(folder: Path, *bars: dict, name: str = "a-candles.jsonl") -> Path:
    (folder / name).write_text("".join(json.dumps(b) + "\n" for b in bars), encoding="utf-8")
    return folder


def store_of(folder: Path, *bars: dict, now: float = LATER) -> CandleStore:
    return CandleStore(write(folder, *bars), STOCKS, now=lambda: now)


def closes(rows) -> list[int]:
    return rows["close"].tolist()


# ---- 끝난 봉만 보이기 ----------------------------------------------------------


@pytest.mark.parametrize("now, seen", [("09:00:59", []), ("09:01:00", [101_000]), ("09:02:59", [101_000, 102_000]),
                                       ("09:03:00", [101_000, 102_000, 103_000])])
def test_a_bar_is_seen_only_when_it_is_over(tmp_path, now, seen):
    bars = [bar("08:58", 99_000), *(bar(f"09:0{n}", 101_000 + n * 1_000) for n in range(3)), bar("15:40", 90_000)]
    store = store_of(tmp_path, *bars, now=at(now))
    start, end = rules.day_start(DAY), rules.day_start(DAY) + 86_400
    assert closes(store.session_bars([HANMI], DAY)) == closes(store.minute_bars(None, start, end)) == seen
    assert closes(store.minute_bars([HANMI], start, end, all_hours=True)) == [99_000, *seen]
    assert store.days() == ([DAY] if seen else [])
    assert store.last_arrival(int(at(now) * 1e6)) == (at("09:00") + 60 * len(seen)) * 1_000_000 * bool(seen)
    assert not store.ended(at(now)) and store.ended(at("15:41"))
    assert store.ended(at(now), all_hours=False) == (len(seen) == 3)  # 정규장의 봉은 9시 2분의 것이 마지막이다


def test_what_the_file_does_not_have_is_empty_and_said(tmp_path):
    store = store_of(tmp_path, bar("09:00", 101_000))
    day = rules.day_start(DAY), rules.day_start(DAY) + 86_400
    assert store.has == type(store.has)(trades=False, book=False, index=False, news=False, filings=False)
    assert len(store.trades([HANMI], *day)) == 0 and store.last_prices([HANMI], *day) == {}
    assert store.book_asof(HANMI, day[1] * 1_000_000) is None and store.books_latest([HANMI], 0) == []
    assert store.news(day[1]) == store.disclosures(None, day[1]) == store.dart_details(HANMI, "company") == []
    assert store.symbols == [HANMI] and store.traded(HANMI, [DAY]) and not store.traded(HYNIX, [DAY])


# ---- 날과 전일 종가 -------------------------------------------------------------


def test_the_file_of_the_day_says_the_base_price(tmp_path):
    """권리락처럼 전날 종가와 기준가가 다른 날이 있으므로, 그날 파일에 적힌 값이 전날의 종가보다 앞선다."""
    write(tmp_path, bar("09:00", 101_000), bar("15:30", 104_000), bar("15:30", 700_000, code=HYNIX, prev=690_000))
    write(tmp_path, bar("09:00", 52_000, day=NEXT, prev=52_000), bar("15:30", 53_000, day=NEXT, prev=52_000), name="b-candles.jsonl")
    store = CandleStore(tmp_path, STOCKS, now=lambda: LATER)
    assert store.days() == [DAY, NEXT] and [f.bars for f in store.files] == [3, 2]
    assert store.prev_closes(DAY) == {HANMI: 100_000, HYNIX: 690_000}
    assert store.prev_closes(NEXT) == {HANMI: 52_000, HYNIX: 700_000}  # 그날 파일에 없는 종목은 전날의 종가
    assert store.prev_closes(FAR) == {HANMI: 53_000}
    assert store.last_price_before(NEXT, HANMI) == 104_000 and store.last_price_before(DAY, HANMI) is None
    assert store.price_limits(DAY, HANMI) == rules.price_limits(100_000) and store.price_limits(DAY, "005930") is None


def test_a_day_without_a_base_price_is_read_and_the_next_day_uses_its_close(tmp_path):
    """시세 팀의 candles.py 는 앞의 날이 저장되지 않은 첫날의 prev_close 를 null 로 적는다. 모르는 채로 두고, 다음 날은 종가를 쓴다."""
    write(tmp_path, bar("09:00", 101_000, prev=None), bar("15:30", 104_000, prev=None), bar("15:30", 700_000, code=HYNIX, prev=690_000))
    write(tmp_path, bar("09:00", 105_000, day=NEXT, prev=None), name="b-candles.jsonl")
    store = CandleStore(tmp_path, STOCKS, now=lambda: LATER)
    assert store.prev_closes(DAY) == {HYNIX: 690_000} and store.price_limits(DAY, HANMI) is None
    assert store.prev_closes(NEXT) == {HANMI: 104_000, HYNIX: 700_000}


def test_a_close_that_came_late_is_the_close_of_the_day(tmp_path):
    """종가 단일가에 VI 가 걸리면 종가가 15:32에 찍힌다. candles.py 는 15:40 앞까지를 regular 로 적는다."""
    late = bar("15:32", 105_000, volume=7) | {"session": "regular"}
    store = store_of(tmp_path, bar("15:19", 103_000), late, bar("15:40", 106_000))
    assert closes(store.session_bars([HANMI], DAY)) == [103_000, 105_000] and store.collected_until(DAY) is None
    assert store.prev_closes(NEXT) == {HANMI: 105_000}
    both = store_of(tmp_path, late, bar("15:30", 102_000, high=104_500, low=101_500, opened=104_000))
    [row] = both.session_bars([HANMI], DAY)
    assert row["t"] == at("15:30") and row["volume"] == 17 and row["value"] == 17 * 102_000 + 7 * 3_000
    assert [int(row[k]) for k in ("open", "high", "low", "close")] == [104_000, 105_000, 101_500, 105_000]


def test_a_day_that_stops_early_has_no_closing_price(tmp_path):
    store = store_of(tmp_path, *(bar(f"{9 + n // 60:02}:{n % 60:02}", 101_000) for n in range(75)))
    assert store.prev_closes(NEXT) == {}
    assert store.collected_until(DAY) == at("10:15") * 1_000_000 and store.whole_minutes(DAY) == 75


def test_a_day_with_a_hole_is_whole_only_up_to_the_hole(tmp_path):
    clocks = [f"{9 + n // 60:02}:{n % 60:02}" for n in (*range(61), *range(120, 380), 390)]
    assert store_of(tmp_path, *(bar(clock, 101_000) for clock in clocks)).whole_minutes(DAY) == 61


def test_the_base_price_of_a_coming_day_is_not_told_early(tmp_path):
    """시계를 앞날로 되돌려 켰으면, 뒷날의 파일에 적힌 전일 종가도 아직 모르는 값이다."""
    write(tmp_path, bar("09:00", 101_000), bar("15:30", 104_000))
    write(tmp_path, bar("09:00", 105_000, day=NEXT, prev=104_000), name="b-candles.jsonl")
    assert CandleStore(tmp_path, STOCKS, now=lambda: at("11:00")).prev_closes(NEXT) == {}
    assert CandleStore(tmp_path, STOCKS, now=lambda: at("16:00")).prev_closes(NEXT) == {HANMI: 104_000}  # 종가가 정해졌다


def test_the_name_says_which_days_are_in_the_files(tmp_path):
    one = store_of(tmp_path, bar("09:00", 101_000))
    assert one.label == f"{tmp_path.name} · 12월 23일 1분봉"
    write(tmp_path, bar("09:00", 105_000, day=NEXT, prev=101_000), name="b-candles.jsonl")
    assert CandleStore(tmp_path, STOCKS).label == f"{tmp_path.name} · 12월 23일~24일 1분봉"
    write(tmp_path, bar("10:00", 80_000, day=date(2026, 11, 30)), name="c-candles.jsonl")
    assert CandleStore(tmp_path, STOCKS).label == f"{tmp_path.name} · 11월 30일~12월 24일 1분봉"


def test_coverage_counts_bars_and_names_the_gaps(tmp_path):
    bars = [bar("08:00", 99_000), bar("09:00", 101_000), bar("09:01", 101_000), bar("09:05", 102_000), bar("15:30", 102_000),
            bar("15:40", 102_000, volume=7)]
    [row] = store_of(tmp_path, *bars).coverage(DAY)
    assert (row["symbol"], row["pre"], row["regular"], row["after"]) == (HANMI, 1, 4, 1)
    assert row["gaps"] == [[at("08:01"), at("09:00")], [at("09:02"), at("09:05")], [at("09:06"), at("15:30")], [at("15:31"), at("15:40")]]
    assert (row["first"], row["last"], row["volume"]) == (at("08:00"), at("15:40"), 57)
    assert store_of(tmp_path, *bars, now=at("09:01")).coverage(DAY)[0]["regular"] == 1


# ---- 틀린 파일 ----------------------------------------------------------------


GOOD = bar("09:00", 101_000)


@pytest.mark.parametrize("line, told", [
    ("{", "JSON 이 아닙니다"),
    ("[]", "없는 항목이 있습니다"),
    (json.dumps({k: v for k, v in GOOD.items() if k != "volume"}), "volume"),
    (json.dumps(GOOD | {"code": "42700"}), "여섯 글자"),
    (json.dumps(GOOD | {"close": 101_000.5}), "close 값은 정수여야"),
    (json.dumps(GOOD | {"close": True}), "close 값은 정수여야"),
    (json.dumps(GOOD | {"volume": -1}), "volume 값은 정수여야"),
    (json.dumps(GOOD | {"prev_close": 0}), "가격은 1원 이상"),
    (json.dumps(GOOD | {"high": 10**9}), "high 값이 너무 큽니다"),
    (json.dumps(GOOD | {"volume": 2**63}), "volume 값이 너무 큽니다"),
    (json.dumps(GOOD | {"close": None}), "close 값은 정수여야"),
    (json.dumps(bar("09:01", 101_000, prev=None)), "전일 종가(prev_close)가 앞의 줄과 다릅니다"),
    (json.dumps(bar("15:35", 101_000)), "시각으로는 regular"),
    (json.dumps(GOOD | {"high": 100_900}), "고가와 저가가"),
    (json.dumps(GOOD | {"session": "pre"}), "시각으로는 regular"),
    (json.dumps(GOOD | {"time": "2026-12-23T09:00:00"}), "시간대가 없습니다"),
    (json.dumps(GOOD | {"time": "아침"}), "time 를 읽을 수 없습니다"),
    (json.dumps(GOOD | {"bar_close_time": "2026-12-23T09:05:00+09:00"}), "1분봉이 아닙니다"),
    (json.dumps(GOOD), "같은 봉이 또 있습니다"),
    (json.dumps(bar("09:01", 101_000, prev=99_000)), "전일 종가(prev_close)가 앞의 줄과 다릅니다"),
])
def test_a_wrong_line_is_named_before_the_server_starts(tmp_path, line, told):
    """조용히 건너뛰면 차트와 백테스트가 틀린 채로 나온다. 어느 파일의 몇 번째 줄인지 말하고 켜지 않는다."""
    file = write(tmp_path, GOOD) / "a-candles.jsonl"
    assert folder_problem(tmp_path) is None
    file.write_text(f"{json.dumps(GOOD)}\n\n{line}\n", encoding="utf-8")
    problem = folder_problem(tmp_path)
    assert told in problem and "a-candles.jsonl 3번째 줄" in problem
    with pytest.raises(Unreadable):
        CandleStore(tmp_path, STOCKS)


def test_a_file_saved_on_windows_is_read_the_same(tmp_path):
    """메모장처럼 파일의 맨 앞에 표시(BOM)를 붙이고 줄을 CRLF 로 끝내는 프로그램이 있다."""
    lines = [json.dumps(bar(f"10:0{n}", 80_000 + n)) for n in range(3)]
    (tmp_path / "a-candles.jsonl").write_bytes(b"\xef\xbb\xbf" + "\r\n".join(lines).encode())
    store = CandleStore(tmp_path, STOCKS, now=lambda: LATER)
    assert closes(store.minute_bars([HANMI], 0, LATER)) == [80_000, 80_001, 80_002]


def test_a_file_in_another_encoding_says_how_to_save_it(tmp_path):
    (tmp_path / "a-candles.jsonl").write_bytes("한글".encode("cp949"))
    assert "UTF-8 로 저장해 주세요" in folder_problem(tmp_path)


def test_files_that_are_not_read_are_named(tmp_path, caplog):
    """이름을 조금 다르게 지은 파일은 읽지 않는다. 그날이 왜 화면에 없는지 켠 창에서 알 수 있어야 한다."""
    for name in ("20261224.jsonl", "b-candles.json", "읽어 주세요.md", ".DS_Store"):
        (tmp_path / name).write_text("")
    assert folder_problem(write(tmp_path, GOOD)) is None
    assert [r.message for r in caplog.records] == ["이름이 *candles*.jsonl 꼴이 아니라서 읽지 않은 파일: 20261224.jsonl, b-candles.json"]


@pytest.mark.parametrize("wrong, told", [
    ({"prev_close": 50_000}, "a-candles.jsonl 1번째 줄: 042700 의 가격이 전일 종가(prev_close) 50,000원의 가격제한폭을 벗어났습니다"),
    ({"traded_value": 5}, "a-candles.jsonl 1번째 줄: 042700 의 거래대금(traded_value) 5원이 가격과 거래량(10주)에 맞지 않습니다"),
])
def test_a_value_that_looks_wrong_is_read_but_named(tmp_path, caplog, wrong, told):
    """상장일처럼 맞을 때도 있어서 막지는 않는다. 같은 까닭은 종목과 날마다 한 번만 적는다."""
    store = store_of(tmp_path, GOOD | wrong, bar("09:01", 101_000) | wrong)
    assert len(store.session_bars([HANMI], DAY)) == 2
    assert len(caplog.records) == 1 and caplog.records[0].message.startswith(told)


@pytest.mark.parametrize("odd, told", [
    (bar("08:10", 101_000, day=NEXT), "2026-12-24: 정규장(09:00~15:30) 봉이 하나도 없습니다"),
    (bar("16:10", 101_000, day=NEXT), "2026-12-24: 정규장(09:00~15:30) 봉이 하나도 없습니다"),
    (bar("10:00", 101_000, day=date(2026, 12, 25)), "2026-12-25: 장이 열리지 않는 날입니다"),
])
@pytest.mark.parametrize("others", [[], [bar("10:00", 101_000)]])
def test_a_day_without_a_regular_session_is_said(tmp_path, caplog, odd, told, others):
    """장이 열리기 전에 만든 파일일 수도 있어서 켜기는 한다. 다른 날이 멀쩡해도 그날이 왜 없는지 알린다."""
    assert store_of(tmp_path, odd, *others).days() == [DAY][: len(others)]
    assert [r.message.partition(". ")[0] for r in caplog.records] == [told]


def test_a_folder_without_files_says_what_to_do(tmp_path):
    for folder in (tmp_path, tmp_path / "없는 폴더"):
        problem = folder_problem(folder)
        assert str(folder) in problem and "CLICKHOUSE_HOST" in problem


def test_files_without_a_known_stock_do_not_start_the_server(tmp_path):
    for bars in ([], [bar("09:00", 5_000, code="999999", prev=5_000)]):
        assert "아는 종목이 하나도 없습니다" in folder_problem(write(tmp_path, *bars))


def test_a_stock_nobody_knows_is_left_out(tmp_path, caplog):
    store = store_of(tmp_path, GOOD, bar("09:00", 5_000, code="999999", prev=5_000))
    assert store.symbols == [HANMI] and "999999" in caplog.text
    with pytest.raises(Unreadable, match="아는 종목이 하나도"):
        store_of(tmp_path, bar("09:00", 5_000, code="999999", prev=5_000))
