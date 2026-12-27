"""시장 서비스와 API. 무작위로 만든 체결을 DB 에 넣고, 같은 체결을 파이썬으로 하나씩 더한 값과 견준다.

체결의 일부는 늦게 도착하고, 일부는 두 번 저장되고, 일부는 방향을 모른다.
"""
import json
import random
from datetime import date, datetime, timezone
from types import SimpleNamespace
from typing import NamedTuple

import pytest

from app.graph.relations import RelationBook, ThemeDef, ThemeMember
from app.hub import Hub
from app.market import rules, search, universe
from app.market.matrix import IndexHistory, closing_change
from app.market.ranking import Filters
from app.market.service import MarketService
from app.market.stock_pages import StockPages
from app.market.store import Store
from app.saved import Saved
from conftest import collector_settings

TODAY, BEFORE, EARLIER = date(2026, 12, 22), date(2026, 12, 21), date(2026, 12, 18)
OPEN = rules.at(TODAY, rules.REGULAR_OPEN)
NOW = OPEN + 65 * 60 + 30  # 10:05:30
HYNIX, HANMI, SAMSUNG, NAVER, KAKAO = "000660", "042700", "005930", "035420", "035720"
EQUIPMENT = (HANMI, "240810", "403870", "089030", "000087")  # 마지막 종목은 시세가 없다
RISES = {HYNIX: 5, HANMI: 4, "240810": 3, "403870": 2.6, "089030": 1.5, SAMSUNG: 0.5, NAVER: -3}  # 오늘 움직일 만큼(%)


class Trade(NamedTuple):
    symbol: str
    ts: int
    recv: float
    venue: str
    price: int
    volume: int
    side: str
    cum: int


def when(epoch: float) -> datetime:
    return datetime.fromtimestamp(round(epoch, 6), timezone.utc)


def put(writer, table: str, columns: str, rows: list[list]) -> None:
    writer.insert(table, rows, column_names=columns.split(), database=writer.database)


def insert(writer, trades: list[Trade]) -> None:
    put(writer, "ticks_trade", "symbol ts recv_ts source key_id venue price volume side cum_volume raw",
        [[t.symbol, when(t.ts), when(t.recv), "SAMPLE", "t", t.venue, t.price, t.volume, t.side, t.cum, ""]
         for t in trades])


def insert_book(writer, symbol: str, ts: float, recv: float, ask: int) -> None:
    asks, volumes = [ask + i * 100 for i in range(10)], [i + 1 for i in range(10)]
    bids = [p - 1_000 for p in asks]
    put(writer, "ticks_orderbook", "symbol ts recv_ts source key_id venue ask_prices ask_volumes bid_prices bid_volumes"
        " total_ask_volume total_bid_volume raw",
        [[symbol, when(ts), when(recv), "SAMPLE", "t", "UN", asks, volumes, bids, volumes, 55, 55, ""]])


def make_trades(rnd: random.Random, symbol: str, day: date, base: int, rise: float, last_s: int) -> list[Trade]:
    """08:00(NXT)부터 09:00 의 last_s 초 뒤까지의 체결. base 에서 rise% 만큼 움직인다."""
    out, cum = [], 0
    for s in sorted(rnd.randrange(-3_600, last_s) for _ in range(500)):
        price = round(base * (1 + rise / 100 * max(s, 0) / last_s) * rnd.uniform(0.998, 1.002) / 10) * 10
        volume, late = rnd.randrange(1, 40), rnd.uniform(0.1, 0.9) if rnd.random() < 0.9 else rnd.uniform(3, 60)
        cum += volume
        ts = rules.at(day, rules.REGULAR_OPEN) + s
        venue = "NXT" if s < 0 or rnd.random() < 0.2 else "KRX"
        side = rnd.choices(("buy", "sell", "unknown"), (5, 4, 1))[0]
        out.append(Trade(symbol, ts, ts + late, venue, price, volume, side, cum))
        if rnd.random() < 0.04:
            out.append(out[-1]._replace(recv=ts + late + 7))
    return out


def first_copies(trades: list[Trade]) -> list[Trade]:
    """두 번 저장된 체결은 먼저 도착한 것만, 체결된 순서로."""
    seen: dict[tuple, Trade] = {}
    for t in sorted(trades, key=lambda t: t.recv):
        seen.setdefault((t.symbol, t.venue, t.ts, t.cum, t.price, t.volume, t.side), t)
    return sorted(seen.values(), key=lambda t: (t.ts, t.cum))


class Data:
    """DB 에 넣은 체결과, 그것으로 손수 계산한 답."""

    def __init__(self) -> None:
        rnd = random.Random(20261222)
        self.trades: dict[tuple[str, date], list[Trade]] = {}
        close = {s: rnd.randrange(3_000, 30_000) * 10 for s in (*RISES, KAKAO)}
        for day in (EARLIER, BEFORE, TODAY):
            for symbol in RISES if day == TODAY else close:
                rise, last_s = (RISES[symbol], NOW - OPEN) if day == TODAY else (rnd.uniform(-2, 2), 391 * 60)
                rows = make_trades(rnd, symbol, day, close[symbol], rise, last_s)
                self.trades[symbol, day] = [t for t in rows if t.recv <= NOW]
                close[symbol] = self.regular(symbol, day)[-1].price

    def regular(self, symbol: str, day: date, at: float | None = None) -> list[Trade]:
        """두 거래소의 정규장 체결 가운데 at 까지 도착한 것. NXT 의 정규장은 15:20 에 끝난다."""
        start, minutes = rules.at(day, rules.REGULAR_OPEN), {"KRX": 391, "NXT": 380}
        rows = [t for t in self.trades.get((symbol, day), ()) if start <= t.ts < start + minutes[t.venue] * 60]
        return first_copies([t for t in rows if at is None or t.recv <= at])

    def prev(self, symbol: str, day: date) -> int | None:
        """공식 종가. KRX 의 마지막 체결이다."""
        before = {TODAY: BEFORE, BEFORE: EARLIER}.get(day)
        return [t for t in self.regular(symbol, before) if t.venue == "KRX"][-1].price if before else None

    def quote(self, symbol: str, day: date, at: float | None = None) -> dict:
        rows, prev = self.regular(symbol, day, at), self.prev(symbol, day)
        prices = [t.price for t in rows]
        buy, sell = (sum(t.volume for t in rows if t.side == side) for side in ("buy", "sell"))
        return {"price": prices[-1], "open": prices[0], "high": max(prices), "low": min(prices),
                "volume": sum(t.volume for t in rows), "value": sum(t.price * t.volume for t in rows),
                "prev_close": prev, "change": prices[-1] - prev if prev else None,
                "change_pct": round((prices[-1] / prev - 1) * 100, 6) if prev else None,
                "strength": round(buy / sell * 100, 2), "t": rows[-1].ts}

    def volume_until(self, symbol: str, day: date, minutes: int, at: float | None = None) -> int:
        end = rules.at(day, rules.REGULAR_OPEN) + minutes * 60
        return sum(t.volume for t in self.regular(symbol, day, at) if t.ts < end)

    def ratio(self, symbol: str, minutes: int, at: float | None = None) -> float:
        usual = [self.volume_until(symbol, d, minutes) for d in (EARLIER, BEFORE)]
        return round(self.volume_until(symbol, TODAY, minutes, at) / (sum(usual) / 2), 2)


def insert_articles(writer) -> None:
    articles = [  # (기사 이름, 09:00 부터 나온 분, 받은 분, 제목, {종목: 제목에 이름이 나왔는지})
        ("서비스", 10, 11, "카카오 새 서비스 공개", {KAKAO: 1}),
        ("새 장비", 20, 21, "한미반도체 새 장비 공개", {HANMI: 1}),
        ("업황", 30, 31, "반도체 업황 점검", {HYNIX: 0}),
        ("강세", 50, 62, "SK하이닉스·한미반도체 나란히 강세", {HYNIX: 1, HANMI: 1}),
        ("어제", -1_100, -1_099, "SK하이닉스 어제 기사", {HYNIX: 1}),
    ]
    for key, published, seen, title, stocks in articles:
        link, pub, recv = f"https://n.example/{key}", when(OPEN + published * 60), when(OPEN + seen * 60)
        put(writer, "news_articles", "pub_ts link originallink title description query source recv_ts",
            [[pub, link, f"https://www.press.example/{key}", title, "요약", "q", "naver", recv]])
        put(writer, "news_mentions", "symbol pub_ts link name in_title recv_ts",
            [[s, pub, link, s, in_title, recv] for s, in_title in stocks.items()])


def insert_dart(writer) -> None:
    filings = [  # (접수한 날, 번호, 종목, 제목, 바로 받았는지, 받은 시각)
        (TODAY, 1, HYNIX, "단일판매ㆍ공급계약체결   ", 1, OPEN + 25 * 60 + 30),
        (TODAY, 2, SAMSUNG, "기업설명회(IR)개최", 0, OPEN + 40 * 60),
        (BEFORE, 1, HYNIX, "대량보유상황보고서", 1, OPEN - 19 * 3600),
    ]
    put(writer, "dart_disclosures",
        "rcept_dt rcept_no seq corp_code corp_name stock_code corp_cls report_nm flr_nm rm live recv_ts",
        [[day, f"{day:%Y%m%d}{seq:06}", seq, "C" + s, "시험회사", s, "Y", title, "제출인", "", live, when(t)]
         for day, seq, s, title, live, t in filings])
    put(writer, "dart_corps", "corp_code corp_name corp_eng_name stock_code modify_date updated",
        [["C" + HYNIX, "SK하이닉스", "", HYNIX, TODAY, when(NOW)]])
    sales = {"fs_nm": "연결재무제표", "sj_nm": "손익계산서", "account_nm": "매출액", "thstrm_amount": "1,000",
             "frmtrm_amount": "800", "ord": "1"}
    details = [
        ("company", "", 0, "", {"corp_name": "시험회사", "ceo_nm": "홍길동", "est_dt": "19830210"}),
        ("fnlttSinglAcnt", "20260318000001", 2025, "11011", sales),
        ("alotMatter", "20260318000001", 2025, "11011",
         {"se": "주당 현금배당금(원)", "stock_knd": "보통주", "thstrm": "1,500"}),
    ]
    put(writer, "dart_details", "api corp_code rcept_no bsns_year reprt_code part hash data recv_ts",
        [[api, "C" + HYNIX, no, year, code, "", i, json.dumps(data, ensure_ascii=False), when(NOW)]
         for i, (api, no, year, code, data) in enumerate(details)])


def theme(name: str, *symbols: str) -> ThemeDef:
    return ThemeDef(name, "설명", (), tuple(ThemeMember(s, "", "", "", BEFORE, BEFORE, True) for s in symbols))


BOOK = RelationBook([], [theme("빈 테마", "000087"), theme("플랫폼", NAVER, KAKAO), theme("반도체 장비", *EQUIPMENT)])


@pytest.fixture(scope="module")
def data(scratch_db) -> Data:
    writer, _ = scratch_db
    made = Data()
    insert(writer, [t for rows in made.trades.values() for t in rows])
    insert_articles(writer)
    insert_dart(writer)
    insert_book(writer, HYNIX, OPEN + 600, OPEN + 600.1, 500_000)
    insert_book(writer, HYNIX, OPEN + 700, OPEN + 760, 600_000)  # 1분 늦게 도착한 호가
    return made


@pytest.fixture(scope="module")
def market(data, scratch_db, tmp_path_factory) -> MarketService:
    _, db = scratch_db
    settings, store = collector_settings(db.name, tmp_path_factory.mktemp("market")), Store(db, universe.load_bundled())
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(rules, "now_kst", lambda: rules.kst(NOW))
        made = MarketService(settings, store, Saved(":memory:"), Hub(), BOOK, IndexHistory(store, settings.data_dir))
        # 평소 거래량은 켠 뒤에 계산하므로 그전에는 모르는 값이다
        assert made.volume_ratio(HYNIX) is None and made.ranking()["rows"][0]["volume_ratio"] is None
        made._usual = made._usual_for(made.day)
        yield made


# ---- 시세 --------------------------------------------------------------------


def test_live_quotes_match_the_stored_trades(data, market):
    assert market.day == TODAY
    for symbol in RISES:
        got, want = market.quote(symbol), data.quote(symbol, TODAY)
        buy = sum(t.volume for t in data.regular(symbol, TODAY) if t.side == "buy")
        # 1분봉에는 체결된 초와 매도 수량이 없다. 시각은 분까지, 체결강도는 매수가 아닌 것을 모두 매도로 보고 계산한다
        want |= {"t": want["t"] // 60 * 60}
        assert {k: got[k] for k in want} == want
        assert market.last_price(symbol) == want["price"] and market.change_pct(symbol) == want["change_pct"]


def test_before_the_first_trade_the_price_is_the_previous_close(data, market):
    got = market.quote(KAKAO)  # 어제까지만 거래됐다
    assert got["price"] == got["prev_close"] == data.regular(KAKAO, BEFORE)[-1].price == market.last_price(KAKAO)
    assert got["change"] is got["change_pct"] is got["open"] is got["t"] is got["strength"] is None
    assert got["volume"] == 0 and market.change_pct(KAKAO) is None


def test_stocks_without_data_and_unknown_codes(market):
    empty = market.quote("000087")
    assert empty["name"] == "하이트진로2우B" and empty["price"] is empty["prev_close"] is None and empty["market_cap"] > 0
    assert market.quote("999999") is market.last_price("999999") is None
    assert [market.has_data(s) for s in (HYNIX, KAKAO, "000087", "999999")] == [True, True, False, False]


def test_past_quotes_never_use_trades_that_arrived_later(data, market):
    """체결됐지만 아직 도착하지 않은 것이 있는 순간만 골라서 본다."""
    rnd = random.Random(1)
    trades = [(day, t) for symbol in RISES for day in (BEFORE, TODAY) for t in data.regular(symbol, day)[20:]]
    for day, trade in rnd.sample([(day, t) for day, t in trades if t.recv - t.ts > 3], 60):
        for at in (rnd.randrange(trade.ts, int(trade.recv) + 1), int(trade.recv) + 1):  # 도착하기 전과 도착한 바로 뒤
            want, got = data.quote(trade.symbol, day, at), market.quote(trade.symbol, at)
            assert {k: got[k] for k in want} == want
            assert market.change_pct(trade.symbol, at) == want["change_pct"]


def test_a_moment_before_the_first_trade_shows_the_day_before(data, market):
    before_open = OPEN - 60  # 오늘 08:59 에는 아직 어제 시세다
    assert market.day_at(before_open) == BEFORE
    assert market.quote(HYNIX, before_open)["price"] == data.regular(HYNIX, BEFORE)[-1].price
    opened = market.quote(HYNIX, OPEN)  # 09:00:00 에는 오늘 시세로 넘어왔지만 도착한 체결이 없다
    assert opened["price"] == data.prev(HYNIX, TODAY) and opened["t"] is opened["change_pct"] is None
    long_ago = rules.at(date(2026, 12, 1), rules.REGULAR_OPEN)  # 저장된 첫날보다 앞
    assert market.quote(HYNIX, long_ago)["price"] is market.volume_ratio(HYNIX, long_ago) is None
    assert market.reasons(HYNIX, long_ago) == []


def test_volume_ratio_compares_finished_minutes_with_the_usual(data, market):
    minutes = NOW // 60 - OPEN // 60  # 마지막 체결이 있던 10:05 는 아직 끝나지 않았다
    at = OPEN + 40 * 60 + 13
    for symbol in RISES:
        assert market.volume_ratio(symbol) == data.ratio(symbol, minutes)
        assert market.volume_ratio(symbol, at) == data.ratio(symbol, 40, at)
    assert market.volume_ratio(KAKAO) is None and market.volume_ratio("000087", NOW) is None


def test_index_is_weighted_by_market_value(data, market):
    stocks = universe.load_bundled().by_symbol

    def want(name: str, day: date, minutes: int, on_time: bool) -> float:
        """오늘 체결이 없는 카카오도 어제까지 모으던 종목이라 0% 로 센다."""
        total = weights = 0.0
        for s in (s for s in (*RISES, KAKAO) if stocks[s].market == name):
            rows = [t for t in data.regular(s, day) if t.ts < rules.at(day, rules.REGULAR_OPEN) + minutes * 60]
            rows = [t for t in rows if not on_time or t.recv < (t.ts // 60 + 1) * 60 + 2]
            weight = data.prev(s, day) * stocks[s].shares
            weights, total = weights + weight, total + weight * (rows[-1].price / data.prev(s, day) - 1 if rows else 0)
        return pytest.approx(total / weights * 100, abs=0.00051)

    closed = rules.at(BEFORE, rules.REGULAR_DATA_END) + 2
    for name in ("KOSPI", "KOSDAQ"):
        assert market.index_pct()[name] == want(name, TODAY, 391, on_time=False)
        # 과거의 한 순간은 전략이 보는 값이다: 끝난 봉에, 봉이 끝나고 2초 안에 도착한 체결만 들어 있다
        assert market.index_pct(OPEN + 30 * 60 + 5)[name] == want(name, TODAY, 30, on_time=True)
        assert market.index_pct(closed)[name] == want(name, BEFORE, 391, on_time=True)  # 15:30 종가까지 들어간다
    assert market.index_pct(OPEN + 30) == {"KOSPI": None, "KOSDAQ": None}  # 아직 끝난 봉이 없다
    kospi, kosdaq = market.indices()["items"]
    assert (kospi["up"], kospi["flat"], kospi["down"], kosdaq["up"]) == (3, 0, 1, 3)  # 코스피에서 내린 것은 NAVER 하나다
    assert kospi["line"][-1] == [NOW // 60 * 60, kospi["change_pct"]] and len(kospi["line"]) == 66


def test_the_closing_index_of_a_day_needs_no_minutes(market):
    whole = {m: line[-1] for m, line in market._index.day(BEFORE).items()}
    assert closing_change(market._store, BEFORE) == pytest.approx(whole, abs=0.003)  # 늦게 도착한 체결만큼만 다르다


# ---- 순위와 테마 ----------------------------------------------------------------


def test_ranking_orders_and_filters(data, market):
    quotes = {s: data.quote(s, TODAY) for s in RISES}

    def order(key, among=RISES):
        return sorted(among, key=lambda s: quotes[s][key], reverse=True)

    def got(sort, **filters):
        return [r["symbol"] for r in market.ranking(sort, Filters(**filters))["rows"]]

    assert got("value") == order("value") and got("volume") == order("volume")
    assert got("up") == order("change_pct", RISES.keys() - {NAVER}) and got("down") == [NAVER]
    assert got("volume_surge") == sorted(RISES, key=market.volume_ratio, reverse=True)
    assert got("up", market="KOSDAQ", min_change=2.0) == order("change_pct", ("240810", "403870"))
    assert got("value", max_change=1.0) == order("value", (SAMSUNG, NAVER))
    middle = sorted(q["price"] for q in quotes.values())[3]
    assert got("value", min_price=middle) == order("value", [s for s in RISES if quotes[s]["price"] >= middle])
    assert got("value", max_price=middle) == order("value", [s for s in RISES if quotes[s]["price"] <= middle])
    middle = sorted(q["value"] for q in quotes.values())[3]
    assert got("up", min_value=middle, min_change=0) == order(
        "change_pct", [s for s in RISES if quotes[s]["value"] >= middle and s != NAVER])
    assert got("value", members=EQUIPMENT) == order("value", EQUIPMENT[:4]) and got("value", members=()) == []


def test_ranking_rows_explain_themselves(data, market):
    got = market.ranking("value", limit=3)
    assert (got["day"], got["at"], got["total"], len(got["rows"])) == ("2026-12-22", NOW // 60 * 60, len(RISES), 3)
    rows = {r["symbol"]: r for r in market.ranking()["rows"]}
    assert [r["rank"] for r in market.ranking()["rows"]] == list(range(1, len(RISES) + 1))
    for symbol, row in rows.items():
        minute = NOW // 60 * 60
        now, before = data.regular(symbol, TODAY), [t for t in data.regular(symbol, TODAY) if t.ts < minute - 4 * 60]
        assert row["surge_pct"] == pytest.approx((now[-1].price / before[-1].price - 1) * 100, abs=0.00006)
        assert len(row["spark"]) == 40 and row["spark"][-1] == pytest.approx(row["change_pct"], abs=0.0051)
        assert (row["reason"] is not None) == (abs(row["change_pct"]) >= 2 and symbol != NAVER)
    assert rows[HYNIX]["reason"]["source"] == "disclosure" and rows[HANMI]["reason"]["source"] == "theme"
    assert (rows[HANMI]["themes"], rows[HANMI]["watched"], rows["240810"]["watched"]) == (["반도체 장비"], True, False)
    surge = [abs(rows[s]["surge_pct"]) for s in (r["symbol"] for r in market.ranking("surge")["rows"])]
    assert surge == sorted(surge, reverse=True)


def test_watch_ranking_keeps_the_order_and_shows_quiet_stocks(market):
    market.watchlist.add(KAKAO)
    try:
        rows = market.ranking("watch")["rows"]
        assert [r["symbol"] for r in rows] == [HYNIX, HANMI, SAMSUNG, NAVER, KAKAO]
        assert rows[-1]["price"] and rows[-1]["surge_pct"] is rows[-1]["volume_ratio"] is None
        assert set(rows[-1]["spark"]) == {0.0}
        assert [r["symbol"] for r in market.ranking("watch", Filters(min_change=0))["rows"]] == [HYNIX, HANMI, SAMSUNG]
    finally:
        market.watchlist.remove(KAKAO)


def test_themes_average_their_stocks(data, market):
    got = market.themes()
    assert [(t["name"], t["up"], t["total"]) for t in got] == [("반도체 장비", 4, 4), ("플랫폼", 0, 1), ("빈 테마", 0, 0)]
    changes = [data.quote(s, TODAY)["change_pct"] for s in EQUIPMENT[:4]]
    assert got[0]["change_pct"] == pytest.approx(sum(changes) / 4, abs=0.0001) and got[2]["change_pct"] is None
    members = market.theme(BOOK.theme_def("반도체 장비"))["members"]
    assert [m["change_pct"] for m in members] == [*sorted(changes, reverse=True), None]


# ---- 함께 있던 일 ----------------------------------------------------------------


def test_reasons_are_the_facts_of_that_day(market):
    def facts(symbol):
        return [(r["label"], r["source"], r["text"]) for r in market.reasons(symbol)]

    assert facts(HYNIX) == [("회사 이슈", "disclosure", "단일판매ㆍ공급계약체결 · 09:25 공시"),
                            ("뉴스", "news", "SK하이닉스·한미반도체 나란히 강세")]
    assert facts(HANMI) == [("산업 이슈", "theme", "반도체 장비 테마 4종목 중 4종목이 함께 1% 이상 올랐어요"),
                            ("뉴스", "news", "SK하이닉스·한미반도체 나란히 강세"),
                            ("뉴스", "news", "한미반도체 새 장비 공개")]
    assert market.reasons(HANMI)[1]["link"] == "https://www.press.example/강세"
    assert market.reasons(HYNIX)[0]["link"].endswith("rcpNo=20261222000001")
    assert market.reasons(NAVER) == []


def test_past_reasons_use_only_what_was_known(market):
    assert market.reasons(HYNIX, OPEN + 25 * 60) == []
    assert [r["source"] for r in market.reasons(HYNIX, OPEN + 26 * 60)] == ["disclosure"]
    news = [r["text"] for r in market.reasons(HANMI, OPEN + 55 * 60) if r["source"] == "news"]
    assert news == ["한미반도체 새 장비 공개"]  # 09:50 에 나온 기사는 10:02 에 받았다
    # 나중에 채워 넣은 공시는 나온 시각을 모른다. 지금은 시각 없이 보여 주고, 과거의 한 순간에서는 뺀다
    assert [(r["text"], r["t"]) for r in market.reasons(SAMSUNG)] == [("기업설명회(IR)개최", None)]
    assert market.reasons(SAMSUNG, NOW) == []


def test_reasons_for_many_stocks_need_only_a_few_queries(market, monkeypatch):
    asked = []
    for name in ("rows", "array"):
        real = getattr(market._store.db, name)
        monkeypatch.setattr(market._store.db, name, lambda *a, real=real, **k: asked.append(1) or real(*a, **k))
    market._reasons._kept.clear()
    first = market.ranking()
    assert len(asked) == 3  # 공시 한 번, 기사 한 번, 수집기가 기사와 종목을 이어 두었는지 한 번
    assert market.ranking() == first and len(asked) == 3


def test_news_of_a_quiet_stock_survives_a_busy_one(market, monkeypatch):
    """한 번에 읽는 기사 수가 모자라면 더 오래된 기사까지 이어서 읽는다. 종목마다 최신 기사를 빠뜨리지 않는다."""
    monkeypatch.setattr("app.market.news.BATCH", 2)
    found = market.news.of([HYNIX, HANMI, KAKAO, NAVER], NOW, since=rules.day_start(TODAY))
    both = "SK하이닉스·한미반도체 나란히 강세"
    assert {s: [r["title"] for r in rows] for s, rows in found.items()} == {
        HYNIX: [both], HANMI: [both, "한미반도체 새 장비 공개"], KAKAO: ["카카오 새 서비스 공개"]}


def test_news_is_found_by_the_title_when_the_collector_did_not_link_it(market, scratch_db):
    """수집기의 기본값(NEWS_LINK_STOCKS=0)에서는 news_mentions 가 비어 있다. 이어 두었을 때와 같은 기사가 나와야 한다."""
    writer, _ = scratch_db
    symbols = [HYNIX, HANMI, KAKAO, NAVER, SAMSUNG]

    def everything():
        found = market.news.of(symbols, NOW, each=2)
        return {s: market.pages.news(s) for s in symbols}, {s: [r["link"] for r in rows] for s, rows in found.items()}

    linked = everything()
    kept = writer.query(f"SELECT * FROM {writer.database}.news_mentions")
    writer.command(f"TRUNCATE TABLE {writer.database}.news_mentions")
    try:
        assert everything() == linked
        assert [n["title"] for n in market.pages.news(KAKAO)] == ["카카오 새 서비스 공개"]
        known = market.news.of([HANMI], NOW, seen_by=OPEN + 55 * 60)[HANMI]
        assert [n["title"] for n in known] == ["한미반도체 새 장비 공개"]
    finally:
        writer.insert("news_mentions", kept.result_rows, column_names=kept.column_names, database=writer.database)


def test_a_broken_news_link_does_not_break_the_list(market, scratch_db):
    writer, _ = scratch_db
    link, t = "http://[bad-host/1", when(OPEN)
    put(writer, "news_articles", "link pub_ts originallink title description query recv_ts source",
        [[link, t, link, "카카오 주소가 깨진 기사", "", "q", t, "naver"]])
    put(writer, "news_mentions", "symbol pub_ts link name in_title recv_ts", [[KAKAO, t, link, "카카오", 1, t]])
    try:
        news = market.pages.news(KAKAO)
        assert {n["title"]: n["source"] for n in news} == {"카카오 주소가 깨진 기사": "출처 모름", "카카오 새 서비스 공개": "press.example"}
    finally:
        for table in ("news_articles", "news_mentions"):
            writer.command(f"DELETE FROM {writer.database}.{table} WHERE link = '{link}'")


# ---- 종목 화면 -----------------------------------------------------------------


def bars_of(trades: list[Trade], start_of) -> list[tuple]:
    """체결된 순서로 놓인 체결을, start_of(체결)가 같은 것끼리 묶은 봉."""
    groups: dict[int, list[Trade]] = {}
    for t in trades:
        groups.setdefault(start_of(t), []).append(t)
    out = []
    for start, rows in sorted(groups.items()):
        prices = [t.price for t in rows]
        out.append((start, prices[0], max(prices), min(prices), prices[-1], sum(t.volume for t in rows),
                    sum(t.price * t.volume for t in rows)))
    return out


def every(minutes: int):
    """09:00 부터 minutes 분씩. 장이 바뀌는 08:00, 09:00, 15:40 은 넘지 않는다. 15:20 뒤에 체결된 NXT 것은 15:40 봉이다."""
    def start_of(t: Trade) -> int:
        opened = rules.at(rules.day_of(t.ts), rules.REGULAR_OPEN)
        minute = (t.ts - opened) // 60
        if minute < 0:
            return opened + max(minute // minutes * minutes, -60) * 60
        if minute >= (391 if t.venue == "KRX" else 380):
            return opened + max(max(minute, 400) // minutes * minutes, 400) * 60
        return opened + minute // minutes * minutes * 60
    return start_of


def pages_of(market, tf: str, count: int, **options) -> list[tuple]:
    """차트가 하듯 왼쪽으로 끝까지 이어 읽은 봉."""
    got, before, more = [], None, True
    while more:
        page = market.pages.candles(HYNIX, tf, count, before, **options)
        got, before, more = page["bars"] + got, page["bars"][0][0], page["more"]
        if len(got) == len(page["bars"]):  # 가장 최근 쪽
            assert page["prev_close"] == data_prev(market) and got[-1][4] == market.quote(HYNIX)["price"]
    return got


def data_prev(market) -> int:
    return market.quote(HYNIX)["prev_close"]


@pytest.mark.parametrize("tf, minutes", [("1m", 1), ("5m", 5), ("60m", 60), ("240m", 240), ("1d", 1_440)])
def test_candles_cross_days_and_end_at_the_current_quote(data, market, tf, minutes):
    everything = [t for d in (EARLIER, BEFORE, TODAY) for t in data.regular(HYNIX, d)]
    assert data_prev(market) == data.prev(HYNIX, TODAY)
    got = pages_of(market, tf, 100)
    assert got == bars_of(everything, every(minutes))
    assert sum(b[5] for b in got if b[0] >= OPEN) == market.quote(HYNIX)["volume"]


@pytest.mark.parametrize("tf, minutes", [("1m", 1), ("10m", 10), ("120m", 120)])
def test_a_chart_of_all_hours_adds_bars_without_changing_the_regular_ones(data, market, tf, minutes):
    everything = [t for d in (EARLIER, BEFORE, TODAY) for t in first_copies(data.trades[HYNIX, d])]
    got = pages_of(market, tf, 100, all_hours=True)
    assert got == bars_of(everything, every(minutes))
    assert {rules.part_of_day(b[0]) for b in got} == {"pre", "regular", "after"}
    assert set(pages_of(market, tf, 100)) <= set(got)


def test_the_tick_chart_has_every_trade_of_both_exchanges(data, market):
    everything = [t for d in (EARLIER, BEFORE, TODAY) for t in first_copies(data.trades[HYNIX, d])]
    got = pages_of(market, "tick", 170)
    assert [(int(b[0]), b[4], b[5]) for b in got] == [(t.ts, t.price, t.volume) for t in everything]


def test_weeks_months_and_years_are_made_of_the_daily_bars(data, market):
    """12월 18일은 금요일이고 21일과 22일은 다음 주다."""
    days = {b[0]: b for b in pages_of(market, "1d", 100)}
    assert [str(rules.day_of(t)) for t in days] == [str(d) for d in (EARLIER, BEFORE, TODAY)]

    def joined(*some: date) -> tuple:
        rows = [days[rules.at(d, rules.REGULAR_OPEN)] for d in some]
        return rows[0][1], max(r[2] for r in rows), min(r[3] for r in rows), rows[-1][4], sum(r[5] for r in rows), sum(r[6] for r in rows)

    def of(tf: str, start: date, *some: date) -> tuple:
        return rules.at(start, rules.REGULAR_OPEN), *joined(*some)

    monday, first = date(2026, 12, 14), date(2026, 12, 1)
    week = market.pages.candles(HYNIX, "1w", 100, None)
    assert week["bars"] == [of("1w", monday, EARLIER), of("1w", BEFORE, BEFORE, TODAY)]
    assert week["base"] == of("1w", BEFORE, BEFORE)  # 화면이 여기에 오늘의 실시간 일봉을 더한다
    assert (week["prev_close"], week["more"]) == (None, False)
    assert market.pages.candles(HYNIX, "1w", 1, None)["more"] is True
    assert market.pages.candles(HYNIX, "1w", 5, week["bars"][1][0])["bars"] == week["bars"][:1]
    for tf, start in (("1mo", first), ("1y", date(2026, 1, 1))):
        page = market.pages.candles(HYNIX, tf, 100, None)
        assert page["bars"] == [of(tf, start, EARLIER, BEFORE, TODAY)] and page["base"] == of(tf, start, EARLIER, BEFORE)


def test_older_daily_bars_are_joined_when_the_table_exists(data, scratch_db, market):
    """체결을 모으기 전의 일봉 표가 있으면 일·주·월·년 차트가 그 앞까지 이어진다. 겹치는 날은 체결로 만든 것을 쓴다."""
    writer, db = scratch_db
    writer.command(f"""CREATE TABLE {writer.database}.daily_bars (symbol LowCardinality(String), day Date, open UInt32, high UInt32,
        low UInt32, close UInt32, volume UInt64, value UInt64) ENGINE = MergeTree ORDER BY (symbol, day)""")
    try:
        old = [(date(2025, 12, 30), 90, 95, 85, 91), (date(2026, 11, 30), 100, 120, 80, 110), (date(2026, 12, 17), 110, 130, 100, 105),
               (EARLIER, 1, 1, 1, 1)]
        put(writer, "daily_bars", "symbol day open high low close volume value",
            [[HYNIX, d, *prices, 10, 1_000] for d, *prices in old] + [[SAMSUNG, old[0][0], 1, 1, 1, 1, 1, 1]])
        pages = StockPages(market, Store(db, universe.load_bundled()), market._today, market._past)
        stored = pages_of(market, "1d", 100)
        days = [(rules.at(d, rules.REGULAR_OPEN), *prices, 10, 1_000) for d, *prices in old[:3]]
        assert pages.candles(HYNIX, "1d", 100, None)["bars"] == days + stored
        for count, before, want, more in ((2, None, stored[-2:], True), (4, None, days[2:] + stored, True), (3, stored[0][0], days, False)):
            page = pages.candles(HYNIX, "1d", count, before)
            assert (page["bars"], page["more"]) == (want, more)
        month, year = (pages.candles(HYNIX, tf, 100, None)["bars"] for tf in ("1mo", "1y"))
        assert [str(rules.day_of(b[0])) for b in month] == ["2025-12-01", "2026-11-01", "2026-12-01"]
        assert month[2][1:4] == (110, max(b[2] for b in stored), 100)
        assert [(str(rules.day_of(b[0])), b[5]) for b in year] == [("2025-01-01", 10), ("2026-01-01", 20 + sum(b[5] for b in stored))]
        assert pages.candles(NAVER, "1y", 100, None)["bars"][0][5] == market.pages.candles(NAVER, "1y", 100, None)["bars"][0][5]
    finally:
        writer.command(f"DROP TABLE {writer.database}.daily_bars SYNC")


def test_recent_trades_are_newest_first_and_keep_the_moment(data, market):
    # 9시 전에는 아직 어제 시세를 보여 주는 때라, 어제 체결 뒤에 오늘 NXT 체결이 이어진다
    for at, days in ((None, [TODAY]), (OPEN + 1_800, [TODAY]), (OPEN - 1_000, [BEFORE, TODAY])):
        rows = [t for d in days for t in first_copies(data.trades[HYNIX, d]) if at is None or t.recv <= at]
        got = market.pages.trades(HYNIX, 1_000, at)
        want = [(t.ts, t.price, t.volume, t.side) for t in reversed(rows)]
        assert [tuple(r[k] for k in ("t", "price", "volume", "side")) for r in got] == want
    [last] = market.pages.trades(HYNIX, 1)
    assert last["change_pct"] == round((last["price"] / data.prev(HYNIX, TODAY) - 1) * 100, 6)


def test_order_book_waits_for_arrival(market):
    assert market.pages.orderbook(HYNIX, OPEN + 590) is None
    asks = [market.pages.orderbook(HYNIX, OPEN + s)["asks"][0][0] for s in (610, 750, 770)]
    assert asks == [500_000, 500_000, 600_000]
    live = market.pages.orderbook(HYNIX)  # 10분보다 오래됐어도 그날의 마지막 호가를 보여 준다
    assert live["asks"][0] == [600_000, 1] and "recv" not in live
    assert (live["session"], live["price"]) == ("regular", None)
    assert market.pages.orderbook(NAVER) is None


def test_detail_puts_the_page_together(data, market):
    got = market.pages.detail(HYNIX)
    values = sorted((data.quote(s, TODAY)["value"] for s in RISES), reverse=True)
    prices = [t.price for d in (EARLIER, BEFORE, TODAY) for t in data.regular(HYNIX, d)]
    assert got["value_rank"] == values.index(data.quote(HYNIX, TODAY)["value"]) + 1
    assert got["period"] == {"low": min(prices), "high": max(prices), "days": 3}
    assert (got["lower_limit"], got["upper_limit"]) == rules.price_limits(data.prev(HYNIX, TODAY))
    assert got["off_hours"] is None  # 지금은 정규장이다
    assert got["watched"] and got["has_data"] and got["reasons"] == market.reasons(HYNIX)
    assert [t["name"] for t in market.pages.detail(HANMI)["themes"]] == ["반도체 장비"]
    empty = market.pages.detail("000087")
    assert not empty["has_data"]
    assert empty["period"] is empty["off_hours"] is empty["value_rank"] is empty["upper_limit"] is None


def test_flow_and_daily_rows(data, market):
    got = market.pages.flow(HYNIX)
    assert sum(p["buy"] + p["sell"] for p in got["by_price"]) == got["sides"]["buy"] + got["sides"]["sell"]
    assert got["strength"][-1][1] == data.quote(HYNIX, TODAY)["strength"]
    for row, day in zip(got["daily"], (TODAY, BEFORE, EARLIER)):
        want = data.quote(HYNIX, day)
        assert (row["day"], row["close"], row["high"], row["volume"], row["change_pct"]) == (
            day.isoformat(), want["price"], want["high"], want["volume"], want["change_pct"])


def test_profile_and_documents(market):
    got = market.pages.profile(HYNIX)
    assert [c["value"] for c in got["company"]] == ["시험회사", "홍길동", "1983-02-10"] and got["note"] == ""
    [sales], [dividend] = got["financials"], got["dividends"]
    assert (sales["period"], sales["amount"], dividend["value"]) == ("2025년 사업보고서", 1_000, "1,500")
    assert market.pages.profile(NAVER)["note"] == "기업 정보, 재무제표, 배당 자료는 아직 수집하지 않았어요."
    news = market.pages.news(HYNIX)  # 제목에 이름이 없는 "반도체 업황 점검"은 빠진다
    assert [n["title"] for n in news] == ["SK하이닉스·한미반도체 나란히 강세", "SK하이닉스 어제 기사"]
    assert {n["source"] for n in news} == {"press.example"}
    assert [d["title"] for d in market.pages.disclosures(HYNIX)] == ["단일판매ㆍ공급계약체결", "대량보유상황보고서"]


def test_a_preferred_share_shows_the_papers_of_its_company(market):
    """공시와 기업 정보는 보통주 코드로만 저장되어 있다."""
    preferred = "005935"
    assert market._store.universe.name(preferred) == "삼성전자우"
    assert market.pages.disclosures(preferred) == market.pages.disclosures(SAMSUNG) != []
    assert market.pages.profile(preferred)["of"] == {"symbol": SAMSUNG, "name": "삼성전자", "market": "KOSPI"}
    assert market.pages.profile(SAMSUNG)["of"] is None
    assert [r["source"] for r in market.reasons(preferred)] == ["disclosure"]


def test_a_very_long_search_is_cut(market, monkeypatch):
    calls = []
    real = search._letters
    monkeypatch.setattr(search, "_letters", lambda text: calls.append(len(text)) or real(text))
    assert market.search("하이닉스" + "가" * 100_000) == [] and calls == [50]
    assert market.search("하이닉스")[0]["symbol"] == HYNIX and len(calls) == 2  # 종목마다 다시 풀지 않는다


@pytest.mark.parametrize("said, name", [("카뱅", "카카오뱅크"), ("현차", "현대차"), ("엘엔솔", "LG에너지솔루션"), ("삼전", "삼성전자")])
def test_nicknames_find_the_stock(market, said, name):
    assert market.search(said)[0]["name"] == name


def test_pipeline_counts_duplicates_and_remembers(data, market, monkeypatch):
    rows = [t for s in RISES for t in data.trades[s, TODAY]]
    got = market.pipeline()
    assert got["total"]["trades"] == len(rows)
    assert got["total"]["duplicates"] == len(rows) - sum(len(first_copies(data.trades[s, TODAY])) for s in RISES)
    assert got["worst"][0]["name"] and sum(m["trades"] for m in got["minutes"]) == len(rows)
    monkeypatch.setattr(market._store, "quality_by_symbol", None)  # 다시 읽으려 하면 여기서 걸린다
    assert market.pipeline()["total"] == got["total"]


# ---- API ---------------------------------------------------------------------


@pytest.fixture(scope="module")
def api(market):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.market import router

    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.state.svc = SimpleNamespace(market=market, store=market._store, universe=market._store.universe)
    return TestClient(app)


def test_every_address_answers(api, market):
    pages = ("", f"/candles?tf=5m&count=10&before={OPEN}", "/trades?limit=5", f"/orderbook?at={OPEN}", "/snapshot",
             f"/snapshot?at={OPEN + 900}", "/flow?day=2026-12-18", "/news", "/disclosures", "/profile")
    paths = ["/status", "/indices", "/ranking?sort=up&theme=반도체 장비&min_change=1.5&limit=2", "/themes", "/themes/반도체 장비",
             "/search?q=ㅅㅋㅎㅇㄴㅅ", "/watchlist", "/pipeline?day=2026-12-21"]
    for path in paths + [f"/stocks/{s}{page}" for s in (HYNIX, "000087") for page in pages]:
        got = api.get("/api" + path)
        assert got.status_code == 200, (path, got.text)
    assert api.get("/api/search?q=하이닉스").json() == [
        {"symbol": HYNIX, "name": "SK하이닉스", "market": "KOSPI", "price": market.last_price(HYNIX),
         "change_pct": market.change_pct(HYNIX), "has_data": True}]
    snapshot = api.get(f"/api/stocks/{HYNIX}/snapshot?at={OPEN + 900}").json()
    assert snapshot["quote"] == market.quote(HYNIX, OPEN + 900)
    tomorrow = api.get(f"/api/stocks/{HYNIX}/snapshot?at={NOW + 86_400}").json()  # 아직 오지 않은 시각은 지금으로 본다
    assert tomorrow["at"] == NOW


@pytest.mark.parametrize("path, code, words", [
    ("/stocks/999999", 404, "없는 종목"),
    ("/stocks/999999/candles", 404, "없는 종목"),
    ("/themes/없는것", 404, "없어요"),
    ("/ranking?theme=없는것", 404, "없어요"),
    ("/ranking?sort=best", 422, "정렬"),
    ("/ranking?market=NYSE", 422, "시장"),
    (f"/stocks/{HYNIX}/candles?tf=2m", 422, "봉 길이"),
    (f"/stocks/{HYNIX}/candles?hours=night", 422, "시간"),
    ("/pipeline?day=2026-12-20", 404, "12월 20일"),
    (f"/stocks/{HYNIX}/flow?day=2020-01-01", 404, "1월 1일"),
])
def test_mistakes_get_a_korean_sentence(api, path, code, words):
    got = api.get("/api" + path)
    assert got.status_code == code and words in got.json()["detail"]


def test_watchlist_starts_filled_and_keeps_the_order(api):
    def names():
        return [q["name"] for q in api.get("/api/watchlist").json()]

    first = ["SK하이닉스", "한미반도체", "삼성전자", "NAVER"]
    assert names() == first
    assert api.put(f"/api/watchlist/{KAKAO}").status_code == api.put(f"/api/watchlist/{HYNIX}").status_code == 204
    assert names() == [*first, "카카오"]  # 이미 있는 종목을 다시 담아도 자리가 바뀌지 않는다
    assert api.delete(f"/api/watchlist/{KAKAO}").status_code == 204
    assert api.put("/api/watchlist/999999").status_code == 404
    assert names() == first


def test_an_emptied_watchlist_stays_empty(tmp_path):
    from app.market.watchlist import Watchlist

    saved = Saved(tmp_path / "s.db")
    for symbol in Watchlist(saved).symbols():
        Watchlist(saved).remove(symbol)
    assert Watchlist(saved).symbols() == []
