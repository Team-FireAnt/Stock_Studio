"""시세 서버의 HTTP 주소. 모양은 문서의 보기와, 값은 지어낸 하루와 견준다."""

from __future__ import annotations

import asyncio
import os
import re
import time
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import date
from typing import Any

import httpx
import pytest
import pytest_asyncio
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from market_data import server
from market_data.board import SPARK_POINTS
from market_data.config import Config
from market_data.intervals import INTERVALS
from market_data.sample_market import SampleMarket
from shared import clock, market_calendar
from tests.market_data.conftest import DAY, SAMPLE_DAYS
from tests.market_data.documents import CONTRACT, SCREEN, assert_like, example
from tests.market_data.helpers import made_ticks, serving, until

pytestmark = pytest.mark.asyncio(loop_scope="module")

CODE = "990010"
START = clock.at(DAY, 9, 30)
THEMES = [{"id": "T1", "name": "반도체", "codes": ["990010", "990030"]}, {"id": "T2", "name": "유통", "codes": ["990400"]}]
UNKNOWN = frozenset({"homepage", "ceo", "founded", "summary", "sector", "press"})


class Graph:
    """관계 API의 자리에 서는 것."""

    def __init__(self) -> None:
        self.wait = 0.0
        self.status = 200
        self.asked: list[str] = []

    async def members(self, request: Request) -> Response:
        self.asked.append(request.query_params["t"])
        await asyncio.sleep(self.wait)
        return JSONResponse({"themes": THEMES}, self.status)


class Site:
    def __init__(self, http: httpx.AsyncClient, service: server.Service, graph: Graph, config: Config) -> None:
        self.http, self.service, self.graph, self.config = http, service, graph, config

    async def get(self, path: str, status: int = 200, **params: Any) -> Any:
        answer = await self.http.get(path, params=params)
        assert answer.status_code == status, answer.text
        return answer.json()


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def site(_sample: Config) -> AsyncIterator[Site]:
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("CLOCK_OFFSET_SECONDS", str(START - time.time()))
        graph = Graph()
        async with serving(Starlette(routes=[Route("/themes/members", graph.members)])) as graph_address:
            config = replace(_sample, graph_server_url=f"http://{graph_address}", graph_timeout_seconds=0.3, themes_seconds=0.2)
            app = server.create_app(config)
            async with serving(app) as address, httpx.AsyncClient(base_url=f"http://{address}", timeout=10) as http:
                await until(lambda: app.state.service.themes.all is not None and app.state.service.board.marks is not None)
                yield Site(http, app.state.service, graph, config)


def rows(answer: dict[str, Any]) -> list[dict[str, Any]]:
    return [dict(zip(answer["columns"], row, strict=True)) for row in answer["rows"]]


# --- 모양 ---


async def test_shapes_are_the_ones_the_screen_asks_for(site: Site) -> None:
    """Frontend 명세 8.2의 보기와 견준다."""
    assert_like(await site.get("/api/bars", code=CODE, interval="1m", count=5), example(SCREEN, "봉"))
    ticks = await site.get("/api/ticks", code=CODE, count=5)
    assert ticks.pop("more") is True
    assert_like(ticks, example(SCREEN, "틱"))
    assert_like(await site.get("/api/orderbook", code=CODE), example(SCREEN, "호가"))
    stock = example(SCREEN, "종목")
    assert_like((await site.get("/api/stocks", codes=CODE))["stocks"], [stock])
    [kospi, _] = (await site.get("/api/indices"))["indices"]
    index = example(SCREEN, "지수")
    assert_like({name: kospi[name] for name in index}, index)


async def test_shapes_are_the_ones_in_the_contract(site: Site) -> None:
    """docs/interfaces.md 3장의 보기와 견준다."""
    stock = example(SCREEN, "종목")
    assert_like(await site.get("/api/market/state"), example(CONTRACT, "장 상태"))
    assert_like(await site.get(f"/api/stocks/{CODE}"), stock | example(CONTRACT, "종목 상세"), UNKNOWN)
    ranking = example(CONTRACT, "순위")
    ranking["rows"][0] |= stock
    answer = await site.get("/api/ranking", by="value")
    marks = [row.pop("today") for row in answer["rows"]]
    today = ranking["rows"][0].pop("today")
    assert_like(answer, ranking, frozenset({"surge_pct", "volume_ratio"}))
    for mark in marks:
        assert_like(mark, today if mark["count"] else {"count": 0})
    assert_like(await site.get("/api/trade-stats", code=CODE), example(CONTRACT, "체결 통계"))
    assert_like(await site.get("/api/flow", code=CODE), example(CONTRACT, "거래 현황"))
    assert_like(await site.get("/api/data/status"), example(CONTRACT, "받은 시세의 양"))
    assert (await site.get("/api/orderbook", code=CODE, t=clock.at(date(2026, 1, 2), 7))) == {"code": CODE, "t": None, "asks": None, "bids": None, "total_ask": None, "total_bid": None}


async def test_no_news_is_not_claimed_while_a_source_is_missing(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    """공시를 받은 적이 없으면, 뉴스가 없는 종목에 아무 일도 없었다고 하지 않는다. 있던 뉴스는 그대로 보여 준다."""
    marks = site.service.board.marks
    assert marks is not None and marks.complete
    quiet = replace(marks, articles={code: articles for code, articles in marks.articles.items() if code != CODE})
    for complete, expected, limit in ((True, {"count": 0}, 99), (False, None, 98)):  # 같은 물음은 1초 동안 같은 답을 주므로 다르게 묻는다
        monkeypatch.setattr(site.service.board, "marks", replace(quiet, complete=complete))
        rows = {row["code"]: row["today"] for row in (await site.get("/api/ranking", by="value", limit=limit))["rows"]}
        assert rows.pop(CODE) == expected
        assert all(rows[code]["count"] == len(articles) for code, articles in quiet.articles.items() if code in rows)


async def test_every_address_in_the_contract_exists(site: Site) -> None:
    """문서에 적힌 주소를 모두 부른다. 문서에 새 주소가 생기면 여기서 알게 된다."""
    section = CONTRACT.read_text(encoding="utf-8").split("## 3. 시세 서버")[1].split("\n## 4.")[0]
    paths = sorted(set(re.findall(r"`GET (/api/[^?`]+)", section)))
    assert len(paths) >= 15
    for path in paths:
        await site.get(path.replace("{code}", CODE), code=CODE, codes=CODE, q=CODE)


# --- 봉 ---


async def test_bars_come_from_the_trades(site: Site, market: SampleMarket) -> None:
    ticks = market.ticks(CODE, DAY)
    minute = (ticks.time >= clock.at(DAY, 9, 10)) & (ticks.time < clock.at(DAY, 9, 11))
    answer = await site.get("/api/bars", code=CODE, interval="1m", **{"from": clock.at(DAY, 9, 11), "to": clock.at(DAY, 9, 11)})
    [bar] = rows(answer)
    price, volume = ticks.price[minute], ticks.volume[minute]
    assert bar == {
        "t": clock.at(DAY, 9, 11), "open": price[0], "high": price.max(), "low": price.min(), "close": price[-1], "volume": volume.sum(), "value": (price * volume).sum(), "session": "regular", "prev_close": ticks.prev_close,
    }  # fmt: skip
    assert answer["cum_volume"] == ticks.cum_volume[minute][-1]
    assert answer["more"] is False  # 물은 기간을 다 주었다


async def test_the_volume_counted_is_the_one_of_today(site: Site) -> None:
    """화면은 이 뒤의 체결만 봉에 더한다. 오늘 봉이 없는 답은 오늘 체결을 하나도 담지 않았다."""
    for interval in ("1m", "10m", "1d", "1w"):
        answer = await site.get("/api/bars", code=CODE, interval=interval, count=2)
        assert answer["cum_volume"] == site.service.market.stocks[CODE].cum_volume
        older = await site.get("/api/bars", code=CODE, interval=interval, count=2, before=clock.day_start(DAY))
        assert older["rows"] and older["cum_volume"] == 0
    assert (await site.get("/api/bars", code="KOSPI", interval="1d", count=2))["cum_volume"] == 0


async def test_bars_join_yesterday_and_today(site: Site, market: SampleMarket) -> None:
    """어제는 DB에서, 오늘은 메모리에서 온다. 화면에는 이어진 한 줄이다."""
    answer = rows(await site.get("/api/bars", code=CODE, interval="1m", count=900))
    times = [row["t"] for row in answer]
    assert len(times) == 900 and times == sorted(set(times))
    today = [row for row in answer if row["t"] > clock.day_start(DAY)]
    assert today[-1]["t"] == START and len(today) < 100
    assert {row["prev_close"] for row in today} == {market.prev_close(CODE, DAY)}
    before = market_calendar.previous_trading_day(DAY)
    assert answer[-len(today) - 1]["t"] <= clock.at(before, 20)


@pytest.mark.parametrize("interval", INTERVALS)
async def test_older_pages_join_without_overlap(site: Site, interval: str) -> None:
    whole = (await site.get("/api/bars", code=CODE, interval=interval, count=20_000))["rows"]
    size = max(1, min(400, len(whole) // 3))
    pages: list[list[Any]] = []
    before = None
    while len(pages) < 3:
        answer = await site.get("/api/bars", code=CODE, interval=interval, count=size, **({"before": before} if before else {}))
        pages.insert(0, answer["rows"])
        before = answer["rows"][0][0]
    joined = [row for page in pages for row in page]
    assert joined == whole[-len(joined) :]
    assert (await site.get("/api/bars", code=CODE, interval=interval, count=5, before=whole[0][0])) | {"cum_volume": 0} == {
        "code": CODE, "interval": interval, "columns": answer["columns"], "rows": [], "more": False, "cum_volume": 0,
    }  # fmt: skip


async def test_long_bars_end_at_eight_on_the_last_trading_day(site: Site) -> None:
    daily = rows(await site.get("/api/bars", code=CODE, interval="1d", count=2_000))
    assert daily[-1]["t"] == clock.at(DAY, 20) and daily[0]["t"] < clock.at(date(2023, 2, 1), 0)
    assert all(clock.to_kst(row["t"]).hour == 20 for row in daily)
    assert all(row["session"] is None for row in daily)
    assert [row["prev_close"] for row in daily[1:]] == [row["close"] for row in daily[:-1]]
    weekly = rows(await site.get("/api/bars", code=CODE, interval="1w", count=1_000))
    assert weekly[-1]["t"] == clock.at(DAY, 20)  # 이번 주는 수요일이 마지막 거래일이다
    assert sum(row["volume"] for row in weekly) == sum(row["volume"] for row in daily)
    yearly = rows(await site.get("/api/bars", code=CODE, interval="1y"))
    assert [clock.to_kst(row["t"]).date() for row in yearly] == [market_calendar.trading_days(date(year, 12, 1), date(year, 12, 31))[-1] for year in (2023, 2024, 2025, 2026)]
    kospi = rows(await site.get("/api/bars", code="KOSPI", interval="1mo"))
    assert len(kospi) == 48 and kospi[-1]["t"] == clock.at(DAY, 20) and kospi[-1]["volume"] is None


async def test_regular_hours_only(site: Site) -> None:
    whole = rows(await site.get("/api/bars", code=CODE, interval="60m", count=50))
    regular = rows(await site.get("/api/bars", code=CODE, interval="60m", count=50, extended=0))
    assert {row["session"] for row in whole} == {"pre", "regular", "after"} and {row["session"] for row in regular} == {"regular"}
    assert rows(await site.get("/api/bars", code=CODE, interval="1d", count=3, extended=0)) == rows(await site.get("/api/bars", code=CODE, interval="1d", count=3))


async def test_a_long_range_is_cut_at_the_front(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "MAX_BARS", 700)
    answer = await site.get("/api/bars", code=CODE, interval="1m", **{"from": 0, "to": START})
    assert answer["more"] is True and len(answer["rows"]) == 700 and answer["rows"][-1][0] == START


# --- 틱과 호가 ---


async def test_ticks_are_paged_by_cumulative_volume(site: Site, market: SampleMarket) -> None:
    ticks = market.ticks(CODE, DAY)
    truth = made_ticks(ticks, 0, int(ticks.time.searchsorted(START - 0.4, side="right")))
    wanted = [[tick.symbol, tick.ts, tick.price, tick.volume, tick.cum_volume, tick.side, tick.venue] for tick in truth]
    last = await site.get("/api/ticks", code=CODE)
    assert last["rows"] == wanted[-100:] and last["more"] is True
    older = await site.get("/api/ticks", code=CODE, count=250, before_cum=last["rows"][0][4])
    assert older["rows"] == wanted[-350:-100]
    part = await site.get("/api/ticks", code=CODE, from_cum=wanted[10][4], to_cum=wanted[20][4])
    assert part == {"columns": last["columns"], "rows": wanted[11:21], "more": False}
    first = await site.get("/api/ticks", code=CODE, count=50, before_cum=wanted[30][4])
    assert first["rows"] == wanted[:30] and first["more"] is False


async def test_ticks_of_another_day(site: Site, market: SampleMarket) -> None:
    before = market_calendar.previous_trading_day(DAY)
    answer = await site.get("/api/ticks", code=CODE, day=before.isoformat(), count=3)
    assert [row[4] for row in answer["rows"]] == market.ticks(CODE, before).cum_volume[-3:].tolist()


async def test_the_orderbook_at_a_moment(site: Site) -> None:
    now = await site.get("/api/orderbook", code=CODE)
    assert START - 20 <= now["t"] <= START and len(now["asks"]) == len(now["bids"]) == 10
    assert now["asks"][0][0] > now["bids"][0][0] and now["total_ask"] == sum(volume for _, volume in now["asks"])
    moment = clock.at(market_calendar.previous_trading_day(DAY), 11, 0, 30)
    then = await site.get("/api/orderbook", code=CODE, t=moment)
    assert moment - 60 <= then["t"] <= moment and then != now


async def test_an_old_orderbook_is_still_the_last_one(site: Site) -> None:
    """호가는 바뀔 때만 온다. 장이 끝난 뒤나 조용한 종목은 한참 앞의 것이 마지막이다."""
    before = market_calendar.previous_trading_day(DAY)
    last = await site.get("/api/orderbook", code=CODE, t=clock.at(before, 23))
    assert last["t"] < clock.at(before, 23) - 3_600 and len(last["asks"]) == 10
    assert last == await site.get("/api/orderbook", code=CODE, t=last["t"])


# --- 종목, 순위, 테마, 지수 ---


async def test_stock_detail(site: Site, market: SampleMarket) -> None:
    detail = await site.get(f"/api/stocks/{CODE}")
    ticks = market.ticks(CODE, DAY)
    last = int(ticks.time.searchsorted(START - 0.4, side="right")) - 1
    assert (detail["price"], detail["volume"], detail["t"], detail["prev_close"]) == (ticks.price[last], ticks.cum_volume[last], ticks.ts[last], ticks.prev_close)
    assert detail["change_pct"] == round((detail["price"] / detail["prev_close"] - 1) * 100, 2)
    assert (detail["open"], detail["high"], detail["low"]) == (ticks.price[0], ticks.price[: last + 1].max(), ticks.price[: last + 1].min())
    assert detail["lower_limit"] < detail["low"] <= detail["high"] < detail["upper_limit"]
    assert detail["low_52w"] <= detail["low"] and detail["high_52w"] >= detail["high"]
    assert detail["market_cap"] == detail["price"] * detail["listed_shares"]
    assert detail["themes"] == [{"id": "T1", "name": "반도체"}]
    assert (await site.get("/api/stocks/990020"))["themes"] == []  # 없음. 모름(null)과 다르다


async def test_search(site: Site) -> None:
    async def names(query: str) -> list[str]:
        return [stock["name"] for stock in (await site.get("/api/stocks/search", q=query))["stocks"]]

    assert await names("미리내반도체") == ["미리내반도체"]
    assert (await names("미리내"))[0] == "미리내반도체"
    assert (await names("ㅁㄹㄴ"))[0] == "미리내반도체"
    assert await names("990010") == ["미리내반도체"]
    assert len(await names("99")) == 20
    assert await names("없는회사") == await names("") == await names("  ") == []


@pytest.mark.parametrize(("by", "name", "reverse"), [("value", "value", True), ("volume", "volume", True), ("rise", "change_pct", True), ("fall", "change_pct", False), ("volume_surge", "volume_ratio", True)])
async def test_ranking_is_sorted(site: Site, by: str, name: str, reverse: bool) -> None:
    answer = await site.get("/api/ranking", by=by)
    values = [row[name] for row in answer["rows"]]
    assert values and values == sorted(values, reverse=reverse)
    assert [row["rank"] for row in answer["rows"]] == list(range(1, len(values) + 1)) and answer["total"] == len(values)
    if by in ("rise", "fall"):
        assert all((value > 0) == reverse for value in values)
    assert answer["t"] == max(row["t"] for row in answer["rows"])
    assert all(2 <= len(row["spark"]) <= SPARK_POINTS and row["spark"][-1] == row["price"] for row in answer["rows"])


async def test_surge_is_measured_over_five_minutes(site: Site, market: SampleMarket) -> None:
    answer = await site.get("/api/ranking", by="surge")
    sizes = [abs(row["surge_pct"]) for row in answer["rows"]]
    assert sizes == sorted(sizes, reverse=True)
    row = next(row for row in answer["rows"] if row["code"] == CODE)
    ticks = market.ticks(CODE, DAY)
    before = ticks.price[ticks.time < clock.at(DAY, 9, 25)][-1]
    assert row["surge_pct"] == round((row["price"] / before - 1) * 100, 2)


async def test_ranking_is_filtered(site: Site) -> None:
    every = {row["code"]: row for row in (await site.get("/api/ranking"))["rows"]}

    async def codes(**params: Any) -> set[str]:
        return {row["code"] for row in (await site.get("/api/ranking", **params))["rows"]}

    assert await codes(market="KOSDAQ") == {code for code, row in every.items() if row["market"] == "KOSDAQ"}
    assert await codes(change_min=1, change_max=5) == {code for code, row in every.items() if 1 <= row["change_pct"] <= 5}
    assert await codes(price_max=20_000, value_min=1e8) == {code for code, row in every.items() if row["price"] <= 20_000 and row["value"] >= 1e8}
    assert await codes(theme="T1") == {"990010", "990030"}
    assert await codes(theme="T9") == set()
    answer = await site.get("/api/ranking", by="codes", codes="990400,990010,000000", limit=1)
    assert [row["code"] for row in answer["rows"]] == ["990400"] and answer["total"] == 2  # 준 순서대로. 없는 종목은 뺀다


async def test_themes_come_from_the_graph(site: Site) -> None:
    [first, second] = (await site.get("/api/themes"))["themes"]
    assert_like([first, second], [{"id": "T1", "name": "", "change_pct": 1.2, "up": 4, "down": 2, "flat": 0, "value": 0, "codes": ["990010"]}])
    pcts = [stock["change_pct"] for stock in (await site.get("/api/stocks", codes="990010,990030"))["stocks"]]
    assert first["change_pct"] == pytest.approx(sum(pcts) / 2, abs=0.01) and first["up"] + first["down"] + first["flat"] == 2
    assert abs(int(site.graph.asked[-1]) - clock.now()) < 5  # 지금의 관계를 묻는다


@pytest.mark.parametrize("trouble", [{"wait": 5.0}, {"status": 500}])
async def test_prices_do_not_wait_for_the_graph(site: Site, trouble: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """관계 API가 느리거나 고장 나면 테마는 모름(null)이고, 시세는 그대로 나온다."""
    monkeypatch.setattr("market_data.themes.KEEP_SECONDS", 0.3)
    monkeypatch.setattr("market_data.themes.RETRY_SECONDS", 0.1)
    for name, value in trouble.items():
        monkeypatch.setattr(site.graph, name, value)
    await until(lambda: site.service.themes.all is None)
    site.service.answers.clear()
    started = time.monotonic()
    assert (await site.get("/api/themes"))["themes"] is None
    detail = await site.get(f"/api/stocks/{CODE}")
    assert detail["themes"] is None and detail["price"]
    assert (await site.get("/api/ranking", 503, theme="T1"))["error"]["code"] == "themes_unknown"
    assert time.monotonic() - started < 0.3
    monkeypatch.undo()
    await until(lambda: site.service.themes.all is not None)
    site.service.answers.clear()


async def test_indices(site: Site, market: SampleMarket) -> None:
    [kospi, kosdaq] = (await site.get("/api/indices"))["indices"]
    assert (kospi["name"], kosdaq["name"]) == ("KOSPI", "KOSDAQ")
    before = market.index_prev_close("KOSPI", DAY)
    assert kospi["value"] - kospi["change"] == pytest.approx(before, abs=0.011) and kospi["change_pct"] == pytest.approx(kospi["change"] / before * 100, abs=0.011)
    assert kospi["up"] + kospi["down"] + kospi["flat"] + kosdaq["up"] + kosdaq["down"] + kosdaq["flat"] == len(market.codes)
    assert kospi["spark"][-1] == [kospi["t"], kospi["value"]]


# --- 뉴스, 공시 ---


async def test_news_until_now(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    """지금보다 뒤의 소식은 아직 모르는 것이다. 화면에 미리 보이면 안 된다."""
    news = await site.get("/api/news", limit=100)
    assert_like(news["items"], [{"t": 0, "title": "", "press": "", "link": ""}], UNKNOWN)
    times = [item["t"] for item in news["items"]]
    assert times == sorted(times, reverse=True) and times[0] <= START and news["known_from"] <= times[-1]
    monkeypatch.setattr(clock, "now", lambda: times[2] + 0.5)  # 세 번째 기사가 막 나온 때로 돌아간다
    for params in ({}, {"to": times[0]}, {"before": times[0] + 1}):
        assert [item["t"] for item in (await site.get("/api/news", limit=99, **params))["items"]] == times[2:]
        site.service.answers.clear()


async def test_disclosures(site: Site, market: SampleMarket) -> None:
    seller = market.data["contracts"][0]["seller"]
    found = await site.get("/api/disclosures", code=seller)
    assert_like(found["items"], [{"t": 0, "title": "", "link": ""}])
    assert found["items"] and all("공급계약" in item["title"] and item["link"].startswith("https://example.com/") for item in found["items"])


async def test_articles_are_paged(site: Site) -> None:
    whole = (await site.get("/api/news", limit=100))["items"]
    first = await site.get("/api/news", limit=5)
    assert first["items"] == whole[:5] and first["more"] is True
    second = await site.get("/api/news", limit=5, before=first["items"][-1]["t"])
    assert second["items"][0]["t"] < first["items"][-1]["t"]
    ranged = await site.get("/api/news", limit=100, **{"from": whole[9]["t"], "to": whole[3]["t"]})
    assert [item["t"] for item in ranged["items"]] == [item["t"] for item in whole if whole[9]["t"] <= item["t"] <= whole[3]["t"]]


# --- 거래 현황, 받은 시세의 양, 날짜 ---


async def test_trade_stats_and_flow_add_up(site: Site) -> None:
    stats = await site.get("/api/trade-stats", code=CODE)
    assert sum(buy + sell + unknown for _, buy, sell, unknown in stats["by_price"]["rows"]) == stats["cum_volume"]
    flow = await site.get("/api/flow", code=CODE)
    assert flow["investors"] is None  # 받는 곳이 없다. 지어내지 않는다
    assert sum(flow["sides"].values()) == stats["cum_volume"]
    assert [sum(row[i] for row in flow["by_half_hour"]["rows"]) for i in (1, 2)] == [flow["sides"]["buy"], flow["sides"]["sell"]]
    before = market_calendar.previous_trading_day(DAY)
    assert (await site.get("/api/flow", code=CODE, day=before.isoformat()))["sides"]["buy"] > 0
    assert (await site.get("/api/flow", code=CODE, day="2026-12-22"))["sides"] is None  # 체결을 저장하지 않은 날


async def test_data_status(site: Site, market: SampleMarket) -> None:
    today = await site.get("/api/data/status")
    assert today["live"] is True and today["gaps"] == [] and today["totals"]["minute_ready"] is False
    assert today["totals"]["ticks"] == today["totals"]["stored_ticks"] == sum(row[1] for row in today["by_minute"]["rows"])
    assert {row["state"] for row in rows(today["symbols"])} <= {"ok", "quiet"}
    before = await site.get("/api/data/status", day=market_calendar.previous_trading_day(DAY).isoformat())
    assert before["live"] is False and before["totals"]["minute_ready"] is True
    assert all(row["cum_volume"] == row["bar_volume"] and row["state"] == "ok" for row in rows(before["symbols"]))


async def test_days(site: Site) -> None:
    days = (await site.get("/api/market/days"))["days"]
    assert len(days) == SAMPLE_DAYS + 1 and days[-1] == {"day": DAY.isoformat(), "ready": False} and all(day["ready"] for day in days[:-1])
    assert (await site.get("/api/market/days", **{"from": days[1]["day"], "to": days[2]["day"]}))["days"] == days[1:3]
    assert (await site.get("/api/data/days"))["days"] == [day["day"] for day in reversed(days)]


async def test_market_state(site: Site) -> None:
    state = await site.get("/api/market/state")
    assert state | {"t": 0, "last_tick_t": 0} == {"t": 0, "day": "2026-12-30", "is_today": True, "session": "regular", "holiday": None, "next_open_t": None, "last_tick_t": 0, "source": "sample"}
    assert abs(state["t"] - clock.now()) < 2 and START - 5 < state["last_tick_t"] <= START


# --- 잘못된 물음 ---


@pytest.mark.parametrize(
    ("path", "params", "status", "code"),
    [
        ("/api/bars", {"code": "000000", "interval": "1m"}, 404, "not_found"),
        ("/api/bars", {"code": CODE, "interval": "1M"}, 400, "bad_request"),
        ("/api/bars", {"code": CODE, "interval": "1h"}, 400, "bad_request"),
        ("/api/bars", {"code": CODE, "count": 0}, 400, "bad_request"),
        ("/api/bars", {"code": CODE, "count": 20_001}, 400, "bad_request"),
        ("/api/bars", {"code": CODE, "from": "yesterday"}, 400, "bad_request"),
        ("/api/bars", {}, 400, "bad_request"),
        ("/api/ticks", {"code": CODE, "count": "many"}, 400, "bad_request"),
        ("/api/ticks", {"code": CODE, "day": "2026-13-01"}, 400, "bad_request"),
        ("/api/orderbook", {"code": "KOSPI"}, 404, "not_found"),
        ("/api/orderbook", {"code": CODE, "t": "nan"}, 400, "bad_request"),
        ("/api/stocks/000000", {}, 404, "not_found"),
        ("/api/stocks", {"codes": ",".join(f"{i:06d}" for i in range(201))}, 400, "too_many_codes"),
        ("/api/ranking", {"by": "best"}, 400, "bad_request"),
        ("/api/ranking", {"market": "NASDAQ"}, 400, "bad_request"),
        ("/api/news", {"code": "000000"}, 404, "not_found"),
        ("/api/nothing", {}, 404, "not_found"),
    ],
)
async def test_mistakes_are_explained(site: Site, path: str, params: dict[str, Any], status: int, code: str) -> None:
    answer = await site.get(path, status, **params)
    assert answer.keys() == {"error"} and answer["error"]["code"] == code and answer["error"]["message"]


# --- 함께 쓰는 답 ---


async def test_answers_are_shared_and_compressed(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    """끝난 날의 봉은 한 번만 읽는다. 동시에 물어도 하나만 만든다."""
    reads = 0
    read = server._read_bars

    async def count(*arguments: Any) -> Any:
        nonlocal reads
        reads += 1
        return await read(*arguments)

    monkeypatch.setattr(server, "_read_bars", count)
    params = {"code": "990200", "interval": "5m", "before": clock.day_start(DAY), "count": 300}
    answers = await asyncio.gather(*(site.http.get("/api/bars", params=params) for _ in range(20)))
    assert reads == 1 and len({answer.text for answer in answers}) == 1
    assert answers[0].headers["content-encoding"] == "gzip"
    plain = await site.http.get("/api/bars", params=params, headers={"accept-encoding": "identity"})
    assert "content-encoding" not in plain.headers and plain.json() == answers[0].json() and reads == 1
    await site.get("/api/bars", code="990200", interval="1m", count=10)
    await site.get("/api/bars", code="990200", interval="1m", count=10)
    assert reads == 3  # 만들어지는 봉이 든 답은 늘 새로 만든다


async def test_the_database_is_down(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    """지난 시세는 이유와 함께 503, 오늘의 시세는 그대로다."""

    def broken(*_: Any, **__: Any) -> None:
        raise ConnectionRefusedError

    monkeypatch.setattr(site.service.history.client, "raw_query", broken)
    site.service.history._cache.clear()
    assert (await site.get("/api/bars", 503, code="990040", interval="1m"))["error"]["code"] == "unavailable"
    assert (await site.get("/api/stocks", codes=CODE))["stocks"][0]["price"]
    assert (await site.get("/api/ranking", by="value", limit=3))["rows"]


async def test_personal_things_are_not_in_the_answers(site: Site) -> None:
    """서버의 자리나 키가 답에 섞여 나가지 않는다."""
    secrets = [value for name, value in os.environ.items() if name.endswith(("PASSWORD", "SECRET", "_LS_app_key")) and len(value) > 5]
    for path in ("/api/market/state", "/api/data/status", "/api/nothing"):
        text = (await site.http.get(path)).text
        assert not any(secret in text for secret in secrets) and "127.0.0.1" not in text
