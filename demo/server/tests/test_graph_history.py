"""함께 움직인 기록.

규칙은 손으로 정한 체결로 하나씩 확인한다. 진짜 크기의 시세에서는 봉도 store 도 거치지 않고 원본 체결을 하나씩 따라가며 센 것과 견준다.
"""
from datetime import date, datetime, timezone
from itertools import groupby
from statistics import median

import numpy as np
import pytest
from conftest import collector_settings
from test_engine_session import week_database

from app.db import Database
from app.graph.relations import RelationBook
from app.graph.service import GraphService
from app.market import rules, universe
from app.market.matrix import IndexHistory
from app.market.store import Store

STOCKS = universe.load_bundled()
LEADER, FOLLOWER, OTHER = "000660", "036930", "089030"  # 앞은 코스피, 뒤 둘은 코스닥
SPAC = "0004Y0"  # 코스닥에 상장됐지만 보통주가 아니라서 시장 등락률에 넣지 않는다
TODAY = date(2026, 12, 17)
CLOSE = 390  # 9시부터 센 분. 15:30 종가

# 날 → 종목 → (9시부터 센 분, 가격)
STORY = {
    7: {LEADER: [(CLOSE, 100_000)], FOLLOWER: [(CLOSE, 100_000)], OTHER: [(CLOSE, 50_000)]},
    8: {LEADER: [(0, 104_000), (CLOSE, 100_000)],  # 시작하자마자 이미 3% 넘게 올라 있다
        FOLLOWER: [(0, 100_500), (7, 102_000), (20, 102_510), (CLOSE, 100_000)]},
    9: {LEADER: [(10, 102_900), (60, 103_000), (CLOSE, 101_000)],  # 60분에 딱 3%
        # 뒤 종목이 같은 분에 오른 것은 세지 않는다. 그 분의 마지막 가격 101,000원이 기준이다. 91분은 30분이 지난 뒤다
        FOLLOWER: [(59, 100_000), (60, 101_000), (61, 101_900), (90, 101_500), (91, 105_000), (CLOSE, 102_000)]},
    10: {LEADER: [(30, 104_000), (CLOSE, 100_000)], FOLLOWER: [(30, 102_000), (CLOSE, 100_000)]},  # 101,000원에서 2.97%
    11: {LEADER: [(350, 103_000), (CLOSE, 100_000)], FOLLOWER: [(0, 100_000), (CLOSE, 100_000)]},  # 14:50 은 너무 늦다
    14: {LEADER: [(349, 103_000), (CLOSE, 100_000)],  # 14:49 는 15:19 까지 지켜볼 수 있다
         FOLLOWER: [(349, 100_000), (379, 101_000), (CLOSE, 100_000)]},
    15: {LEADER: [(5, 103_500), (CLOSE, 100_000)], FOLLOWER: [(200, 100_000), (CLOSE, 100_000)], OTHER: [(CLOSE, 50_000)],
         SPAC: [(CLOSE, 100_000)]},
    16: {LEADER: [(5, 103_000), (CLOSE, 103_000)],
         FOLLOWER: [(8, 99_000), (12, 100_000), (CLOSE, 100_000)],  # 사건 뒤에야 첫 체결
         OTHER: [(CLOSE, 51_000)], SPAC: [(CLOSE, 200_000)]},
    17: {LEADER: [(20, 106_090)], FOLLOWER: [(20, 100_000), (30, 100_800)]},  # 오늘. 9시 30분까지만 저장됐다
}
COLUMNS = ["symbol", "ts", "recv_ts", "source", "key_id", "venue", "price", "volume", "side", "cum_volume", "raw"]


class Market:
    """시세 서비스 대신 쓴다. 지난 날의 지수는 묻지 않아야 하므로 지금 값만 안다."""

    def __init__(self, day):
        self.day = day

    def index_pct(self, at=None):
        assert at is None
        return {"KOSPI": 0.4, "KOSDAQ": -0.7}


def opened(day: int) -> int:
    return rules.at(date(2026, 12, day), rules.REGULAR_OPEN)


def save(writer, story) -> None:
    rows = []
    for day, trades in story.items():
        for symbol, prices in trades.items():
            for minute, price in prices:
                when = datetime.fromtimestamp(opened(day) + minute * 60 + 5, timezone.utc)
                rows.append([symbol, when, when, "SAMPLE", "t", "KRX", price, 1, "buy", minute + 1, ""])
    writer.insert("ticks_trade", rows, column_names=COLUMNS, database=writer.database)


@pytest.fixture(scope="module")
def saved(scratch_db):
    writer, db = scratch_db
    save(writer, STORY)
    return writer, db


@pytest.fixture
def graph(saved, monkeypatch):
    monkeypatch.setattr(rules, "now_kst", lambda: datetime.combine(TODAY, rules.CLOSING_AUCTION, rules.KST))
    return GraphService(Store(saved[1], STOCKS), Market(TODAY), RelationBook([], []))


def test_each_day_by_hand(graph):
    found = graph.history(LEADER, FOLLOWER)
    assert found["from"] == {"symbol": LEADER, "name": "SK하이닉스", "market": "KOSPI"}
    assert found["rule"] == {"leader_pct": 3.0, "follow_pct": 1.0, "within_min": 30}
    assert found["days"] == 8  # 7일은 전일 종가가 없어 볼 수 없다
    assert (found["events"], found["followed"], found["median_delay_s"]) == (4, 3, 420)

    keys = ("day", "t", "leader_pct", "followed", "delay_s", "best_pct", "leader_close_pct", "follower_close_pct")
    assert [tuple(r[k] for k in keys) for r in found["rows"]] == [
        ("2026-12-16", opened(16) + 5 * 60, 3.0, True, 420, 1.010101, 3.0, 0.0),
        ("2026-12-14", opened(14) + 349 * 60, 3.0, True, 1800, 1.0, 0.0, 0.0),
        ("2026-12-09", opened(9) + 60 * 60, 3.0, False, None, 0.891089, 1.0, 2.0),
        ("2026-12-08", opened(8), 4.0, True, 420, 2.0, 0.0, 0.0),
    ]


def test_days_that_cannot_be_judged_are_told(graph):
    note = graph.history(LEADER, FOLLOWER)["note"]
    for why in ("장 마감이 가까워 끝까지 지켜볼 수 없던 사건 1번", "뒤 종목이 거래되지 않은 사건 1번", "그 뒤 기록이 모자란 사건 1번"):
        assert why in note
    assert "움직였다는 뜻은 아니에요" in note


@pytest.mark.parametrize("rule, delay", [
    ({"follow_pct": 0.5}, 60),  # 0.89% 도 따라 오른 것으로 센다
    ({"within_min": 31}, 31 * 60),  # 91분의 105,000원까지 본다
])
def test_other_rules_give_other_answers(graph, rule, delay):
    [row] = [r for r in graph.history(LEADER, FOLLOWER, **rule)["rows"] if r["day"] == "2026-12-09"]
    assert (row["followed"], row["delay_s"]) == (True, delay)


def test_market_change_is_weighted_by_market_cap(graph):
    """코스닥 두 종목의 시가총액이 하루 사이 얼마나 달라졌는지와 같다."""
    [row] = [r for r in graph.history(LEADER, FOLLOWER)["rows"] if r["day"] == "2026-12-16"]
    ours, other = STOCKS.get(FOLLOWER).shares, STOCKS.get(OTHER).shares
    before, after = ours * 100_000 + other * 50_000, ours * 100_000 + other * 51_000
    assert row["market_pct"] == pytest.approx((after / before - 1) * 100, abs=1e-4)


def test_past_days_are_read_once_and_today_every_time(graph, monkeypatch):
    read, real = [], graph._store.session_bars
    monkeypatch.setattr(graph._store, "session_bars", lambda symbols, day: read.append(day) or real(symbols, day))
    first = graph.history(LEADER, FOLLOWER)
    assert len(read) == len(STORY)
    read.clear()
    assert graph.history(LEADER, FOLLOWER) == first
    assert read == [TODAY]
    read.clear()
    graph.history(LEADER, FOLLOWER, follow_pct=2.0)
    assert len(read) == len(STORY)


def test_many_followers_give_the_same_answers_as_one_by_one(graph, monkeypatch):
    """종목 화면은 관계 있는 종목 여럿과의 기록을 한꺼번에 묻는다. 답은 하나씩 물은 것과 같고, 하루의 봉은 한 번만 읽는다."""
    one_by_one = [GraphService(graph._store, Market(TODAY), RelationBook([], [])).history(LEADER, f) for f in (FOLLOWER, OTHER)]
    read, real = [], graph._store.session_bars
    monkeypatch.setattr(graph._store, "session_bars", lambda symbols, day: read.append(day) or real(symbols, day))
    assert graph.histories(LEADER, [FOLLOWER, OTHER]) == one_by_one
    assert sorted(read) == [date(2026, 12, day) for day in STORY]


def test_today_is_counted_only_after_the_window_has_passed(saved, graph):
    """이 테스트는 오늘의 체결을 더 넣으므로 이 파일의 마지막 순서에 둔다."""
    def today():
        return next((r for r in graph.history(LEADER, FOLLOWER)["rows"] if r["day"] == TODAY.isoformat()), None)

    assert today() is None  # 9시 20분의 사건을 9시 50분까지 지켜봐야 하는데 9시 30분까지만 저장됐다
    save(saved[0], {17: {FOLLOWER: [(45, 101_200)], LEADER: [(51, 106_000)]}})
    row = today()
    assert (row["leader_pct"], row["followed"], row["delay_s"], row["best_pct"]) == (3.0, True, 25 * 60, 1.2)
    assert row["leader_close_pct"] is row["follower_close_pct"] is row["market_pct"] is None  # 아직 장이 끝나지 않았다
    save(saved[0], {17: {LEADER: [(CLOSE, 104_030)], FOLLOWER: [(CLOSE, 99_000)]}})
    row = today()
    assert (row["leader_close_pct"], row["follower_close_pct"], row["market_pct"]) == (1.0, -1.0, -0.7)


# ---- 원본 체결로 따로 센 것과 같은지 ----------------------------------------------------


@pytest.fixture(scope="module")
def week(tmp_path_factory):
    db = Database(collector_settings(week_database(), tmp_path_factory.mktemp("week")))
    yield Store(db, STOCKS)
    db.close()


def by_raw_trades(db, leader, follower, leader_pct, follow_pct, within_min):
    """체결을 시간 순서대로 하나씩 따라가며 센다. (사건 목록, 너무 늦어서 뺀 사건 수)"""
    trades = db.array(
        """SELECT toUInt8(symbol = {a:String}), toUInt32(toUnixTimestamp(ts)), price FROM ticks_trade
           WHERE symbol IN ({a:String}, {b:String}) AND toHour(ts) * 60 + toMinute(ts) BETWEEN 540 AND if(venue = 'KRX', 930, 919)
           ORDER BY ts, cum_volume, recv_ts""",
        np.dtype([("leads", "u1"), ("t", "<u4"), ("price", "<u4")]), {"a": leader, "b": follower}).tolist()
    # 첫날의 전일 종가는 저장된 체결에 없다. 첫 체결의 원본 메시지에 적힌 전일 대비를 쓴다
    prev = {r["leads"]: r["price"] - r["change"] for r in db.rows(
        """SELECT symbol = {a:String} AS leads, price, toInt64(JSONExtractString(raw, 'body', 'change'))
                  * if(JSONExtractString(raw, 'body', 'sign') IN ('1', '2'), 1, -1) AS change
           FROM ticks_trade WHERE symbol IN ({a:String}, {b:String}) AND venue = 'KRX' AND raw != ''
           ORDER BY ts, cum_volume LIMIT 1 BY symbol""", {"a": leader, "b": follower})}
    found, late = [], 0
    for day, of_day in groupby(trades, key=lambda r: (r[1] + 9 * 3600) // 86_400):
        midnight = day * 86_400 - 9 * 3600
        event = base = delay = best = None
        last = {}
        for leads, t, price in of_day:
            minute = t // 60 * 60
            if leads and event is None and (price - prev[1]) * 100 >= leader_pct * prev[1]:
                event = minute
            if not leads and (event is None or minute == event):
                base = price
            elif not leads and minute <= event + within_min * 60:
                gain = (price - base) / base * 100
                best = gain if best is None else max(best, gain)
                if delay is None and gain >= follow_pct:
                    delay = minute - event
            last[leads] = price
            ended = minute
        if event is not None and event + within_min * 60 >= midnight + (15 * 60 + 20) * 60:
            late += 1
        elif event is not None and ended > event + within_min * 60:
            closes = [round((last[k] / prev[k] - 1) * 100, 6) if ended == midnight + (15 * 60 + 30) * 60 else None for k in (1, 0)]
            found.append((event, delay is not None, delay, round(best, 6), *closes))
        prev = last
    return found[::-1], late


@pytest.mark.parametrize("rule", [(3.0, 1.0, 30), (3.0, 3.0, 30), (2.0, 0.5, 5), (3.5, 1.2, 180)])
def test_same_as_following_raw_trades_one_by_one(week, rule):
    history = GraphService(week, Market(week.days()[-1]), RelationBook([], [])).history("000660", "042700", *rule)
    expected, late = by_raw_trades(week.db, "000660", "042700", *rule)
    keys = ("t", "followed", "delay_s", "best_pct", "leader_close_pct", "follower_close_pct")
    assert expected and [tuple(r[k] for k in keys) for r in history["rows"]] == expected
    delays = [e[2] for e in expected if e[1]]
    assert (history["events"], history["followed"], history["median_delay_s"]) == (len(expected), len(delays), median(delays))
    assert history["days"] == len(week.days())
    assert (f"끝까지 지켜볼 수 없던 사건 {late}번" in history["note"]) == (late > 0)


def test_market_change_is_the_same_as_the_index_strategies_see(week, tmp_path):
    history = GraphService(week, Market(week.days()[-1]), RelationBook([], [])).history("000660", "042700")
    row = history["rows"][-1]  # 가장 오래된 날
    index = IndexHistory(week, tmp_path).day(date.fromisoformat(row["day"]))["KOSPI"]
    assert row["market_pct"] == pytest.approx(float(index[-1]) * 100, abs=0.001)
