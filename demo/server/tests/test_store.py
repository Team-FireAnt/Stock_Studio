"""조회 계층: 중복, 순서 역전, 지연 도착, 전일 종가. 값은 모두 손으로 정한 체결에서 나온다."""
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone

import numpy as np
import pytest

from app.market import rules, universe
from app.market.store import Store, sym

DAY, BEFORE = date(2026, 12, 22), date(2026, 12, 21)
OPEN = rules.at(DAY, rules.REGULAR_OPEN)
A, B, C = "000660", "042700", "005930"
COLUMNS = ["symbol", "ts", "recv_ts", "source", "key_id", "venue", "price", "volume", "side", "cum_volume", "raw"]


def when(epoch: float) -> datetime:
    return datetime.fromtimestamp(round(epoch, 6), timezone.utc)


def trade(symbol, ts, price, volume, cum, *, late=0.2, side="buy", venue="KRX", raw=""):
    """ts 초에 체결돼 late 초 뒤에 도착한 체결 한 건."""
    return [symbol, when(ts), when(ts + late), "SAMPLE", "t", venue, price, volume, side, cum, raw]


TRADES = [
    # 전날: 마지막 KRX 체결이 100,000원. 더 늦은 NXT 체결은 종가가 아니다
    trade(A, rules.at(BEFORE, rules.REGULAR_OPEN), 99_000, 10, 10),
    trade(A, rules.at(BEFORE, rules.REGULAR_CLOSE), 100_000, 10, 20),
    trade(A, rules.at(BEFORE, rules.REGULAR_CLOSE) + 40, 111_000, 1, 1, venue="NXT"),
    # 09:00 봉: 같은 초의 두 체결은 누적 거래량 순서로 본다. 늦게 도착한 쪽이 먼저 체결된 것이다
    trade(A, OPEN + 5, 101_000, 7, 7, late=0.9),
    trade(A, OPEN + 5, 102_000, 3, 10, late=0.1, side="sell"),
    trade(A, OPEN + 30, 100_500, 5, 15),
    trade(A, OPEN + 30, 100_500, 5, 15, late=0.7),  # 같은 체결이 두 번 들어옴
    trade(A, OPEN + 30, 100_500, 5, 20),  # 가격과 수량이 같지만 다른 체결
    trade(A, OPEN + 40, 103_500, 9, 29, venue="NXT"),  # NXT 의 체결도 같은 봉에 들어간다
    trade(A, OPEN + 59, 103_000, 1, 30, late=4.0),  # 봉이 끝나고 3초 뒤에 도착
    # 09:02 봉. 09:01 에는 체결이 없다
    trade(A, OPEN + 125, 104_000, 2, 32),
    # 전날 기록이 없는 종목: 원본 메시지의 전일 대비로 거꾸로 계산한다
    trade(B, OPEN + 1, 50_500, 1, 1, raw='{"body":{"sign":"2","change":"500"}}'),
    trade(C, OPEN + 1, 70_000, 1, 1, raw='{"body":{"sign":"5","change":"1000"}}'),
]


@pytest.fixture(scope="module")
def store(scratch_db):
    writer, db = scratch_db
    writer.insert("ticks_trade", TRADES, column_names=COLUMNS, database=writer.database)
    levels = [[0] * 10 for _ in range(4)]
    books = []
    for ts, late, ask in ((OPEN + 10, 0.1, 101_500), (OPEN + 12, 5.0, 109_000), (OPEN + 14, 0.1, 102_500)):
        asks, asked, bids, bid = ([*row] for row in levels)
        asks[:2], asked[:2], bids[0], bid[0] = [ask, ask + 100], [3, 4], ask - 100, 5
        books.append([A, when(ts), when(ts + late), "SAMPLE", "t", "UN", asks, asked, bids, bid, 7, 5, ""])
    writer.insert("ticks_orderbook", books, database=writer.database, column_names=[
        "symbol", "ts", "recv_ts", "source", "key_id", "venue", "ask_prices", "ask_volumes", "bid_prices", "bid_volumes",
        "total_ask_volume", "total_bid_volume", "raw"])
    return Store(db, universe.load_bundled())


def bars(rows: np.ndarray) -> list[tuple]:
    return [(sym(r["symbol"]), (int(r["t"]) - OPEN) // 60, *(int(r[k]) for k in ("open", "high", "low", "close", "volume", "buy"))) for r in rows]


FIRST = (A, 0, 101_000, 103_500, 100_500, 103_000, 7 + 3 + 5 + 5 + 9 + 1, 7 + 5 + 5 + 9 + 1)
FIRST_FROZEN = (A, 0, 101_000, 103_500, 100_500, 103_500, 7 + 3 + 5 + 5 + 9, 7 + 5 + 5 + 9)
THIRD = (A, 2, 104_000, 104_000, 104_000, 104_000, 2, 2)


def test_bar_drops_duplicates_orders_by_cumulative_volume_and_joins_both_exchanges(store):
    assert bars(store.session_bars([A], DAY)) == [FIRST, THIRD]


def test_frozen_bar_has_only_what_arrived_within_two_seconds(store):
    assert bars(store.session_bars([A], DAY, frozen=True)) == [FIRST_FROZEN, THIRD]


@pytest.mark.parametrize("frozen", [False, True])
def test_whole_market_shortcut_equals_exact_calculation(store, frozen):
    everything = store.session_bars(None, DAY, frozen=frozen)
    assert bars(everything) == bars(store.session_bars([A, B, C], DAY, frozen=frozen))
    assert int(everything["value"][0]) == 7 * 101_000 + 3 * 102_000 + 10 * 100_500 + 9 * 103_500 + (0 if frozen else 103_000)


def test_only_a_long_stretch_of_the_whole_market_may_take_a_minute(store, monkeypatch):
    """전 종목이 모인 날은 하루를 읽는 데 7~11초가 걸린다. 화면이 기다리는 8초에서 끊으면 몇 번을 다시 물어도 읽지 못한다."""
    waits, read = [], store.db.array
    monkeypatch.setattr(store.db, "array", lambda *a: waits.append(store.db._asking() is store.db._slow) or read(*a))

    def patiently(ask) -> set[bool]:
        waits.clear()
        ask()
        return set(waits)

    assert patiently(lambda: store.session_bars(None, DAY)) == {True}
    assert patiently(lambda: store.session_bars([A], DAY)) == {False}
    assert patiently(lambda: store.minute_bars(None, OPEN, OPEN + 600)) == {False}  # 장중에 되풀이해서 읽는 최근 몇 분


def test_bars_of_the_whole_day_keep_the_regular_session_as_it_is(store, more):
    """정규장 밖의 체결은 따로 청할 때만 준다. 정규장 직후의 것은 15:40 봉에, 20:00 에 찍힌 것은 19:59 봉에 들어간다."""
    hours = ((8, 0, "NXT"), (8, 49, "NXT"), (9, 0, "KRX"), (15, 19, "NXT"), (15, 20, "NXT"), (15, 30, "KRX"), (15, 30, "NXT"),
             (15, 40, "NXT"), (15, 59, "KRX"), (16, 0, "KRX"), (19, 59, "NXT"), (20, 0, "KRX"))
    more(*(trade(A, at(MON, h, m) + 7, 100_000 + i, 1, i + 1, venue=venue) for i, (h, m, venue) in enumerate(hours)))
    asked = fresh(store)

    def of(**options):
        rows = asked.minute_bars([A], at(MON, 8), at(MON, 20, 1), **options)
        return {f"{rules.kst(int(r['t'])):%H:%M}": (int(r["open"]) - 100_000, int(r["close"]) - 100_000, int(r["volume"])) for r in rows}

    regular = {"09:00": (2, 2, 1), "15:19": (3, 3, 1), "15:30": (5, 5, 1)}  # 15:20 뒤의 NXT 체결은 종가를 바꾸지 않는다
    assert of() == regular
    assert of(all_hours=True) == regular | {
        "08:00": (0, 0, 1), "08:49": (1, 1, 1), "15:40": (4, 7, 3), "15:59": (8, 8, 1), "16:00": (9, 9, 1), "19:59": (10, 11, 2)}
    assert fresh(store).session_bars([A], MON).tolist() == asked.minute_bars([A], at(MON, 8), at(MON, 20, 1)).tolist()


def test_previous_close(store):
    closes = store.prev_closes(DAY)
    assert (closes[A], closes[B], closes[C]) == (100_000, 50_000, 71_000)


def test_previous_close_of_a_stock_first_traded_after_we_asked(scratch_db, store):
    """장이 열리자마자 물어 둔 답이 하루 종일 굳지 않는다."""
    writer, _ = scratch_db
    late = "035420"
    assert late not in store.prev_closes(DAY)
    row = trade(late, OPEN + 7_200, 200_500, 1, 1, raw='{"body":{"sign":"2","change":"500"}}')
    writer.insert("ticks_trade", [row], column_names=COLUMNS, database=writer.database)
    try:
        assert store.prev_closes(DAY, need=[late, A])[late] == 200_000
        assert store.prev_closes(DAY)[late] == 200_000
    finally:
        writer.command(f"DELETE FROM {writer.database}.ticks_trade WHERE symbol = '{late}'")


def master(day: date, **changed) -> universe.Universe:
    """그날 받은 것으로 되어 있는 종목 마스터. changed 는 종목마다 바꿀 값이다."""
    stocks = [replace(s, **changed.get("s" + s.symbol, {})) for s in universe.load_bundled().by_symbol.values()]
    return universe.Universe(stocks, day)


def test_the_master_of_that_day_gives_the_base_price(store):
    """원본 메시지로 확인한 큰 종목(C)의 기준가가 맞으면 마스터를 믿는다. 어제의 마지막 체결가(A)보다도 먼저다."""
    stocks = master(DAY, s005930={"base_price": 71_000}, s000660={"base_price": 101_000}, s042700={"base_price": 51_000})
    closes = Store(store.db, stocks).prev_closes(DAY)
    assert (closes[C], closes[A], closes[B]) == (71_000, 101_000, 51_000)


@pytest.mark.parametrize("prices", [{"s005930": {"base_price": 70_500}, "s000660": {"base_price": 101_000}}, {}], ids=["another day", "none"])
def test_a_master_with_the_prices_of_another_day_is_not_used(store, prices):
    """날짜는 그날이지만 기준가는 다른 날의 것이거나(아침 일찍 받은 파일) 아예 없는(넣어 둔 universe.json) 마스터가 있다."""
    assert Store(store.db, master(DAY, **prices)).prev_closes(DAY) == {A: 100_000, B: 50_000, C: 71_000}


# ---- 다른 날을 더 넣어 보는 시험 -------------------------------------------------

MON, TUE = date(2026, 11, 9), date(2026, 11, 10)
UP_500 = '{"body":{"sign":"2","change":"500"}}'


def at(day: date, hour: int, minute: int = 0) -> int:
    return rules.at(day, time(hour, minute))


@pytest.fixture
def more(scratch_db):
    """체결을 더 넣는 함수. 시험이 끝나면 넣은 것만 지운다."""
    writer, _ = scratch_db

    @contextmanager
    def added():
        def add(*rows):
            writer.insert("ticks_trade", [[*r[:4], "extra", *r[5:]] for r in rows], column_names=COLUMNS, database=writer.database)
        try:
            yield add
        finally:
            writer.command(f"DELETE FROM {writer.database}.ticks_trade WHERE key_id = 'extra'")

    with added() as add:
        yield add


def fresh(store, stocks=None) -> Store:
    return Store(store.db, stocks or universe.load_bundled())


def test_the_base_price_of_the_exchange_beats_the_last_trade(store, more):
    """10대 1 분할 뒤 첫날. 어제의 마지막 체결가로 재면 90% 가 떨어진 것으로 보인다."""
    more(trade(A, at(MON, 15, 30), 1_000_000, 1, 1), trade(A, at(TUE, 9), 100_500, 1, 1, raw=UP_500))
    assert fresh(store).prev_closes(TUE)[A] == 100_000


def test_a_half_collected_day_gives_no_previous_close(store, more):
    more(trade(A, at(MON, 14), 100_000, 1, 1), trade(A, at(TUE, 9), 101_000, 1, 1))
    assert A not in fresh(store).prev_closes(TUE)
    more(trade(A, at(MON, 15, 30), 99_000, 1, 2))
    assert fresh(store).prev_closes(TUE)[A] == 99_000


def test_an_unknown_previous_close_is_not_read_again_for_every_question(store, more, monkeypatch):
    """어제를 끝까지 모으지 못했으면 오늘의 전일 종가를 하나도 모른다. 물을 때마다 하루치를 다시 읽으면 DB 가 쉴 틈이 없다."""
    more(trade(A, at(MON, 14), 100_000, 1, 1))
    clock = {"now": at(MON, 20)}
    monkeypatch.setattr(rules, "now_kst", lambda: rules.kst(clock["now"]))
    asked, read = fresh(store), []
    monkeypatch.setattr(asked, "last_closes", lambda day: read.append(day) or Store.last_closes(asked, day))
    assert [asked.prev_closes(TUE, need=[A]) for _ in range(3)] == [{}] * 3 and read == [MON]
    clock["now"] = at(TUE, 9)  # 장이 열렸지만 아직 체결이 하나도 없다
    assert asked.prev_closes(TUE) == {}
    more(trade(A, at(TUE, 9) + 1, 101_000, 1, 1, raw=UP_500))
    assert asked.prev_closes(TUE, need=[A]) == {A: 100_500}
    monkeypatch.setattr("app.market.store.UNSETTLED_S", -1)  # 1분이 지났다
    more(trade(B, at(TUE, 9) + 2, 50_500, 1, 1, raw=UP_500))
    assert asked.prev_closes(TUE) == {A: 100_500, B: 50_000}


def test_the_last_stored_price_is_from_the_regular_session_even_days_ago(store, more):
    wednesday = date(2026, 11, 11)
    # 같은 초에서는 누적 거래량이 큰 것이 나중이다. 15:20 뒤의 NXT 체결은 정규장이 아니다
    more(trade(A, at(MON, 10, 45), 100_500, 1, 3, venue="NXT"), trade(A, at(MON, 10, 45), 100_700, 1, 2),
         trade(A, at(MON, 15, 25), 120_000, 1, 8, venue="NXT"), trade(A, at(MON, 16, 30), 99_000, 1, 9),
         trade(B, at(TUE, 9), 50_000, 1, 1), trade(A, at(wednesday, 9), 105_000, 1, 1))
    asked = fresh(store)
    assert asked.last_price_before(wednesday, A) == 100_500
    assert asked.last_price_before(date(2026, 11, 12), A) == 105_000
    assert asked.last_price_before(MON, A) is None


def test_a_missing_day_in_between_gives_no_previous_close(store, more):
    wednesday = date(2026, 11, 11)
    more(trade(A, at(MON, 15, 30), 100_000, 1, 1), trade(A, at(wednesday, 9), 101_000, 1, 1))
    assert A not in fresh(store).prev_closes(wednesday)


def test_previous_closes_asked_before_the_open_are_read_again(store, more, monkeypatch):
    """어제 15:31 에 내일의 전일 종가를 물어 두었다. 그 뒤에 저장된 종가 단일가가 내일 개장 때는 들어 있어야 한다."""
    clock = {"now": at(MON, 15, 31)}
    monkeypatch.setattr(rules, "now_kst", lambda: rules.kst(clock["now"]))
    more(trade(A, at(MON, 15, 30), 100_000, 1, 1))
    asked = fresh(store)
    assert asked.prev_closes(TUE)[A] == 100_000
    more(trade(A, at(MON, 15, 30) + 30, 99_500, 1, 2))
    clock["now"] = at(TUE, 9)
    assert asked.prev_closes(TUE)[A] == 99_500


def test_saved_base_prices_follow_trades_stored_later(store, more, tmp_path):
    more(trade(A, at(MON, 15, 30), 100_000, 1, 1), trade(A, at(TUE, 9), 101_000, 1, 1))

    def closes():
        opened = fresh(store)
        opened.keep_in(tmp_path)
        return opened.prev_closes(TUE)[A]

    assert closes() == 100_000 and (tmp_path / f"base-{TUE}.json").exists() and closes() == 100_000
    more(trade(A, at(MON, 15, 30) + 5, 98_000, 1, 2))
    assert closes() == 98_000


def test_replayed_trades_are_noticed_without_a_restart(store, more):
    more(trade(A, at(MON, 15, 30), 100_000, 1, 1), trade(A, at(TUE, 9), 101_000, 1, 1))
    running = fresh(store)
    running.recheck()
    assert (running.prev_closes(TUE)[A], running.changes(MON)) == (100_000, 0)
    more(trade(A, at(MON, 15, 30) + 5, 98_000, 1, 2))
    running.recheck()
    assert (running.prev_closes(TUE)[A], running.changes(MON), running.changes(TUE)) == (98_000, 1, 0)


def test_days_without_a_market_are_not_shown(store, more):
    saturday, christmas = date(2026, 11, 14), date(2026, 12, 25)
    more(trade(C, at(saturday, 10), 1_000, 1, 1), trade(C, at(christmas, 10), 1_000, 1, 1),
         trade(C, at(MON, 16, 30), 1_000, 1, 1), trade(C, at(TUE, 9), 1_000, 1, 1))  # 월요일에는 장이 끝난 뒤의 체결만 있다
    assert fresh(store).days() == [TUE, BEFORE, DAY]


def test_a_long_code_does_not_break_the_whole_market(store, more):
    more(trade("KR7000660", at(TUE, 9), 1_000, 1, 1), trade(A, at(TUE, 9), 100_000, 1, 1))
    assert {sym(r["symbol"]) for r in fresh(store).session_bars(None, TUE)} == {A}


def test_how_far_a_day_was_collected(store, more):
    every_4 = [trade(A, at(MON, 9) + m * 60, 100, 1, m + 1) for m in range(0, 380, 4)]
    more(*every_4)
    assert fresh(store).whole_minutes(MON) == 390  # 종가 단일가가 없다
    more(trade(A, at(MON, 15, 30), 100, 1, 999))
    assert fresh(store).whole_minutes(MON) == 391
    more(*(trade(A, at(TUE, 9) + m * 60, 100, 1, m + 1) for m in (*range(0, 61), *range(120, 391))))
    assert fresh(store).whole_minutes(TUE) == 61  # 10:01 부터 11:00 까지가 비어 있다


def test_when_the_last_trade_of_an_unfinished_day_arrived(store, more):
    more(trade(A, at(MON, 9), 100, 1, 1), trade(A, at(MON, 10, 45), 100, 1, 2, late=1.5),
         trade(A, at(MON, 16, 30), 100, 1, 3), trade(A, at(MON, 15, 25), 100, 1, 3, venue="NXT"),
         trade(A, at(MON, 9, 30), 100, 1, 9, late=9_000))
    assert fresh(store).collected_until(MON) == at(MON, 10, 45) * 1_000_000 + 1_500_000
    more(trade(A, at(MON, 15, 30), 100, 1, 4))
    assert fresh(store).collected_until(MON) is None  # 종가 단일가까지 모았다
    assert fresh(store).collected_until(TUE) is None  # 저장된 것이 없는 날


def test_price_limits_of_a_day(store, more):
    """30,000원에 첫 거래가 됐고 기준가는 20,000원이다. 보통 날의 상한가 26,000원을 넘었다."""
    more(trade(A, at(TUE, 9), 30_000, 1, 1, raw='{"body":{"sign":"2","change":"10000"}}'),
         trade(B, at(TUE, 9), 20_500, 1, 1, raw=UP_500))
    assert fresh(store).price_limits(TUE, B) == (14_000, 26_000)
    assert fresh(store).price_limits(TUE, A) is None  # 폭이 틀린 것은 알지만 맞는 폭은 모른다
    assert fresh(store, master(date(2026, 11, 11), s000660={"listed": TUE})).price_limits(TUE, A) == (12_000, 80_000)
    assert fresh(store).price_limits(TUE, "035420") is None


def test_delay_percentiles_are_over_all_trades_of_the_minute(store, more):
    """98건은 0.1초, 다른 초에 온 2건은 10초 늦었다. 초마다 구한 중앙값을 평균하면 6.7초가 된다."""
    start = at(TUE, 9)
    more(*(trade(A, start, 100, 1, i + 1, late=0.1) for i in range(98)),
         *(trade(A, start + 10 * i, 100, 1, 98 + i, late=10) for i in (1, 2)))
    [minute] = store.quality_by_minute(TUE)
    assert minute == {"t": start, "trades": 100, "peak_per_s": 98, "delay_p50": 0.1, "delay_p99": 10.0}


def test_what_was_not_known_yet_does_not_use_up_the_limit(scratch_db, store):
    """나중에 받은 것이 더 최신이라도, 그때 알고 있던 것이 밀려나지 않는다."""
    writer, _ = scratch_db
    nine, ten, noon = at(DAY, 9), at(DAY, 10), at(DAY, 12)
    writer.insert("news_articles", [[when(nine), "old", "", "먼저 받은 기사", "", "", "naver", when(nine + 60)],
                                    [when(nine + 600), "new", "", "늦게 받은 기사", "", "", "naver", when(noon)]],
                  database=writer.database,
                  column_names=["pub_ts", "link", "originallink", "title", "description", "query", "source", "recv_ts"])
    writer.insert("dart_disclosures", [[DAY, no, 1, "c", "회사", A, "Y", no, "제출인", "", live, when(seen)]
                                       for no, live, seen in (("1", 1, nine + 60), ("2", 0, noon))],
                  database=writer.database, column_names=["rcept_dt", "rcept_no", "seq", "corp_code", "corp_name", "stock_code",
                                                          "corp_cls", "report_nm", "flr_nm", "rm", "live", "recv_ts"])
    assert [n["title"] for n in store.news(ten, seen_by=ten, limit=1)] == ["먼저 받은 기사"]
    assert [d["title"] for d in store.disclosures([A], ten, seen_by=ten, limit=1)] == ["1"]
    assert [n["title"] for n in store.news(ten, limit=1)] == ["늦게 받은 기사"]


def test_trades_keep_first_arrival_and_respect_arrival_bounds(store):
    rows = store.trades([A], OPEN, OPEN + 60, regular=True)
    assert [int(r["cum"]) for r in rows] == [10, 7, 15, 20, 29, 30]  # 도착한 순서
    assert int(rows[2]["recv"]) == (OPEN + 30) * 1_000_000 + 200_000
    seen = store.trades([A], OPEN, OPEN + 60, regular=True, recv_after=int(rows[0]["recv"]), recv_until=(OPEN + 60) * 1_000_000)
    assert [int(r["cum"]) for r in seen] == [7, 15, 20, 29]
    assert [int(r["cum"]) for r in store.trades([A], OPEN, OPEN + 60, regular=True, newest_first=True, limit=2)] == [30, 29]
    after = rules.at(BEFORE, rules.REGULAR_CLOSE)
    assert [[int(r["price"]) for r in store.trades([A], after, after + 60, regular=some)] for some in (True, False)] == [
        [100_000], [100_000, 111_000]]


def test_order_book_is_the_last_one_known_at_that_moment(store):
    def ask(at):
        book = store.book_asof(A, int((OPEN + at) * 1e6))
        return book and book["asks"]

    assert ask(10) is None
    assert ask(13) == [[101_500, 3], [101_600, 4]]  # 12초 호가는 17초에 도착한다. 빈 칸은 뺀다
    assert ask(15) == [[102_500, 3], [102_600, 4]]
    assert ask(18) == ask(15)  # 17초에 도착한 옛 호가가 14초 호가를 밀어내지 않는다


def test_server_connection_cannot_write(store):
    with pytest.raises(Exception, match="(?i)readonly"):
        store.db.client.command("INSERT INTO ticks_trade (symbol) VALUES ('000000')")


def test_days_are_days_with_regular_session_trades(store):
    assert store.days(refresh=True) == [BEFORE, DAY]
    assert store.previous_day(DAY) == BEFORE and store.previous_day(BEFORE) is None
    assert DAY - BEFORE == timedelta(days=1)
