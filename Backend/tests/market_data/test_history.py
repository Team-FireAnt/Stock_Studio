"""저장된 시세를 읽어 오늘과 이을 때: 어느 날부터 있는지, 빼는 체결이 같은지, 날이 바뀌는 사이에 봉이 겹치지 않는지."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from market_data import db, server
from market_data.config import Config
from market_data.history import History
from market_data.live_market import LiveMarket, stock_from_ticks
from market_data.sample_market import SampleMarket
from market_data.trade_store import TradeStore
from shared import clock
from tests.market_data.conftest import DAY
from tests.market_data.helpers import made_ticks, simple_ticks

CODE = "990010"
OLD, FIRST = date(2026, 12, 23), date(2026, 12, 28)


def test_the_first_day_has_cumulative_volumes(config: Config, client: db.Client, set_clock: Callable[..., None]) -> None:
    """누적 거래량을 저장하기 전의 옛 체결로는 봉을 만들 수 없다. 1분봉을 따로 채운 날이 있으면 그날부터다."""
    set_clock(10)
    old = [(CODE, clock.at(OLD, 10) * 1_000 + i, clock.at(OLD, 10) * 1_000_000, "KRX", 100, 1, 0, "LS") for i in range(5)]
    names = ["symbol", "ts", "recv_ts", "venue", "price", "volume", "cum_volume", "source"]
    client.insert("ticks_trade", old, column_names=names, column_type_names=["String", "DateTime64(3)", "DateTime64(6)", "String", "UInt32", "UInt32", "UInt64", "String"])
    history = History(config)
    assert history.first_day() is None and history.known_days(OLD, DAY) == []
    TradeStore(config).store(simple_ticks(CODE, [clock.at(FIRST, 10)]), [])
    history = History(config)
    assert history.first_day() == FIRST and history.known_days(OLD, DAY) == [(FIRST, False)]
    client.insert("candles_minute_days", [(date(2026, 1, 2), 1)], column_names=["day", "bars"])
    assert history.refresh(DAY) and history.first_day() == date(2026, 1, 2)


def test_a_trade_without_a_quantity_is_left_out_everywhere(config: Config, set_clock: Callable[..., None]) -> None:
    """저장하는 쪽과 화면에 보내는 쪽이 같은 체결을 세야, 서버를 다시 켜도 봉이 같다."""
    set_clock(10)
    [good, empty, unknown] = simple_ticks(CODE, [clock.at(DAY, 9, 30)] * 3)
    ticks = [good, empty._replace(volume=0), unknown._replace(cum_volume=0)]
    assert TradeStore(config).store(ticks, []) == 1
    with ThreadPoolExecutor(1) as pool:
        live = LiveMarket(config, History(config), pool)
        for tick in ticks:
            live._apply(tick, clock.now())
    assert live.stocks[CODE].ticks == 1 and live.stocks[CODE].cum_volume == good.cum_volume


def test_bars_are_not_doubled_while_the_day_changes(config: Config, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """어제 것을 메모리에서 베낀 뒤에 거래일이 바뀌면, 같은 봉이 DB에서도 온다."""
    set_clock(8, day=date(2027, 1, 4))
    TradeStore(config).store(made_ticks(market.ticks(CODE, DAY), 0, 3_000), [])
    history = History(config)
    yesterday = stock_from_ticks(CODE, history.day_ticks([CODE], DAY)[CODE], None, 100).bar_rows()
    for interval in ("1m", "1d"):
        bars, _, cum_volume = server._join_bars(history, server._Wanted(CODE, interval, True, 600, None, None, None), yesterday)
        assert len(bars) == len(set(bars["t"].tolist())) == (len(yesterday) if interval == "1m" else 1)
        assert cum_volume == 0  # 오늘 체결이 아직 없다. 어제의 누적을 주면 화면이 오늘 체결을 이미 더한 것으로 안다


def test_an_evening_disclosure_is_known_when_it_was_received(config: Config, client: db.Client, set_clock: Callable[..., None]) -> None:
    """저녁 6시 넘어 낸 공시는 접수일이 다음 영업일로 적힌다. 받은 날의 일이고, 접수일에 또 나오지 않는다."""
    filed, received = date(2026, 12, 31), clock.at(DAY, 18, 26)
    late = clock.at(date(2027, 1, 2), 9)  # 나중에 모은 것은 접수일이 끝날 때 안 것으로 본다
    rows = [
        (filed, "20261231900001", 1, CODE, "주요사항보고서(유상증자결정)", 1, received * 1_000_000),
        (filed, "20261231900002", 2, CODE, "현금ㆍ현물배당결정", 0, late * 1_000_000),
    ]
    names = ["rcept_dt", "rcept_no", "seq", "stock_code", "report_nm", "live", "recv_ts"]
    client.insert("dart_disclosures", rows, column_names=names, column_type_names=["Date", "String", "UInt32", "String", "String", "UInt8", "DateTime64(6)"])
    history = History(config)
    evening = clock.at(DAY, 20)
    assert history.disclosures(CODE, 0, received - 1, 10) == []
    [found] = history.disclosures(CODE, clock.day_start(DAY), evening, 10)
    assert found.t == received and "유상증자" in found.title
    assert history.day_marks(DAY, received - 1).articles == {}
    assert [article.t for article in history.day_marks(DAY, evening).articles[CODE]] == [received]
    assert ["배당" in article.title for article in history.day_marks(filed, clock.at(filed, 23, 59, 59)).articles[CODE]] == [True]
