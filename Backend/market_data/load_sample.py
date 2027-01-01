"""지어낸 시세, 뉴스, 공시를 시험용 데이터베이스에 넣는다. 실제 시세가 아니다.

    python -m market_data.load_sample            지난 기록 전부. 이미 들어 있으면 아무것도 하지 않는다
    python -m market_data.load_sample --days 20  1분봉은 마지막 20거래일만(빨리 켜 볼 때). 그 앞은 일봉만 넣는다
    python -m market_data.load_sample --today    시험 날을 처음부터 다시 시작한다. 그날의 줄과 큐만 지우고 다시 넣는다
    python -m market_data.load_sample --force    이 데이터베이스의 시험 자료를 비우고 다시 넣는다

MARKET_SOURCE=sample이고 ClickHouse와 Redis가 이 컴퓨터에 있을 때만 돈다. 이 프로그램이 만들지 않은 줄이 있는 데이터베이스는
진짜 시세일 수 있어 손대지 않는다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from itertools import groupby

import numpy as np
import redis

from market_data import bar_files, bar_tables, db, sample_market, schema
from market_data import config as configuration
from market_data import sample_rows as rows
from market_data.config import Config
from market_data.minute_bars import make_bars
from market_data.sample_market import SampleMarket
from shared import clock, market_calendar, settings

VERSION = 1  # 넣는 내용을 바꾸면 올린다. 그러면 다음에 돌릴 때 다시 넣는다

HISTORY_TABLES = ("ticks_trade", "ticks_orderbook", "market_events", "market_index", "ls_news", "news_articles", "news_mentions", "news_press", "dart_disclosures",
                  "dart_corps", "dart_supply_contracts", "candles_minute", "candles_minute_days", "candles_day", "share_changes", "stock_info", "tick_gaps", "market_state")  # fmt: skip

EVENT_COLUMNS = ("symbol", "ts", "recv_ts", "source", "key_id", "venue", "kind", "state", "price", "raw")


@dataclass(frozen=True)
class Plan:
    """무엇을 얼마나 넣을지."""

    minute_days: tuple[date, ...]
    tick_days: frozenset[date]  # 체결을 그대로 넣는 날. 하루 70만 건이라 마지막 며칠만 넣는다
    book_days: frozenset[date]  # 호가를 1분에 하나씩 넣는 날
    workers: int = 4


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m market_data.load_sample", description="지어낸 시험 자료를 넣는다")
    parser.add_argument("--days", type=int, default=0, help="1분봉을 넣을 마지막 거래일 수. 0이면 2026년 전부")
    parser.add_argument("--today", action="store_true", help="시험 날을 처음부터 다시 시작한다")
    parser.add_argument("--force", action="store_true", help="비우고 다시 넣는다")
    parser.add_argument("--tick-days", type=int, default=3, help="체결을 그대로 넣는 마지막 거래일 수")
    parser.add_argument("--book-days", type=int, default=20, help="호가를 넣는 마지막 거래일 수")
    parser.add_argument("--workers", type=int, default=4)
    options = parser.parse_args(arguments)

    config = configuration.load()
    schema.apply(config)  # 시험용이 아니면 여기서 멈춘다
    market = SampleMarket()
    if options.today:
        load_today(config, market)
        return
    plan = make_plan(market, options.days, options.tick_days, options.book_days, options.workers)
    if not options.force and is_loaded(config, plan):
        print(f"{config.clickhouse_db}: already loaded. use --force to load again")
        return
    load_history(config, market, plan)


def make_plan(market: SampleMarket, days: int = 0, tick_days: int = 3, book_days: int = 20, workers: int = 4) -> Plan:
    history = market_calendar.trading_days(market.first_day, market.last_full_day)
    minute_days = tuple(history[-days:] if days else history)
    return Plan(minute_days, frozenset(minute_days[-tick_days:] if tick_days else ()), frozenset(minute_days[-book_days:] if book_days else ()), workers)


# --- 지난 기록 ---


def load_history(config: Config, market: SampleMarket, plan: Plan) -> None:
    schema.refuse_unless_test(config)
    started = time.monotonic()
    client = db.connect(config)
    for table in HISTORY_TABLES:  # market_state가 마지막이라, 도중에 꺼져도 시험용이라는 표시가 남는다
        client.command(f"TRUNCATE TABLE {table}")
    schema.mark(client, config.clickhouse_db)
    shutil.rmtree(config.bars, ignore_errors=True)

    load_companies(client, market)
    load_news(client, market)
    load_disclosures(client, market)
    print(f"companies, news, disclosures: {time.monotonic() - started:.1f}s")

    months = [tuple(days) for _, days in groupby(plan.minute_days, key=lambda day: (day.year, day.month))]
    jobs = [(config, market.seed, days, plan.tick_days, plan.book_days) for days in months]
    if plan.workers > 1 and len(jobs) > 1:
        with ProcessPoolExecutor(plan.workers) as pool:
            daily = list(pool.map(_load_month, *zip(*jobs, strict=True)))
    else:
        daily = [_load_month(*job) for job in jobs]
    print(f"minute bars of {len(plan.minute_days)} days: {time.monotonic() - started:.1f}s")

    load_daily(client, market, plan, np.concatenate(daily))
    saved = client.query("SELECT max(toUnixTimestamp(saved)) FROM candles_minute_days").result_rows[0][0]
    bar_files.write_share_changes({}, config.bars)  # 지어낸 회사는 주식을 나눈 적이 없다
    bar_files.mark_days(plan.minute_days, config.bars, saved)
    schema.mark(client, config.clickhouse_db, _fingerprint(plan))
    print(f"{config.clickhouse_db}: loaded {plan.minute_days[0]} ~ {plan.minute_days[-1]} in {time.monotonic() - started:.1f}s")


def is_loaded(config: Config, plan: Plan) -> bool:
    found = db.connect(config).query("SELECT value FROM market_state FINAL WHERE name = {name:String}", parameters={"name": schema.SAMPLE_MARK}).result_rows
    on_disk = set(bar_files.ready_days(plan.minute_days[0], plan.minute_days[-1], config.bars))
    return bool(found) and found[0][0] == _fingerprint(plan) and on_disk >= set(plan.minute_days)


def _fingerprint(plan: Plan) -> str:
    companies = hashlib.sha256(settings.SAMPLE_COMPANIES.read_bytes()).hexdigest()[:16]
    return json.dumps({"version": VERSION, "seed": sample_market.SEED, "companies": companies, "minute_days": len(plan.minute_days),
                       "tick_days": len(plan.tick_days), "book_days": len(plan.book_days)})  # fmt: skip


@lru_cache(maxsize=1)
def _market(seed: int) -> SampleMarket:
    return SampleMarket(seed)


def _load_month(config: Config, seed: int, days: tuple[date, ...], tick_days: frozenset[date], book_days: frozenset[date]) -> np.ndarray:
    """한 달의 1분봉, 체결, 호가, 지수를 넣고 일봉을 돌려준다. 프로세스 여럿이 달을 나눠 맡는다."""
    market = _market(seed)
    client = db.connect(config)
    bars: dict[str, list[np.ndarray]] = {code: [] for code in market.codes}
    daily, books, events = [], [], []
    indices: dict[str, list[np.ndarray]] = {name: [] for name in market.markets}
    for day in days:
        totals = _MinuteTotals(market, day)
        times = rows.day_times(day)
        for company in market.companies:
            ticks = market.ticks(company.code, day)
            minutes = make_bars(ticks.ts, ticks.price, ticks.volume, ticks.cum_volume, ticks.prev_close)
            bars[company.code].append(minutes)
            daily.append(bar_tables.daily_row(company.code, day, minutes))
            totals.add(company.market, minutes)
            if day in tick_days:
                db.insert_rows(client, "ticks_trade", rows.TICK_COLUMNS, rows.tick_rows(ticks))
            if day in book_days:
                books.append(rows.book_rows(company.code, market.books(ticks, times)))
        for name in market.markets:
            moments = clock.at(day, 9) + np.arange(391) * 60.0  # 09:00부터 15:30까지 1분마다
            indices[name].append(rows.index_day_rows(market, name, day, moments, *totals.until(name, moments)))
        events += vi_events(market, day)
        if day in tick_days:
            print(f"  ticks of {day} loaded", flush=True)
    bar_tables.insert_minutes(client, bars)
    if books:
        db.insert_rows(client, "ticks_orderbook", rows.BOOK_COLUMNS, np.concatenate(books))
    for parts in indices.values():
        db.insert_rows(client, "market_index", rows.INDEX_COLUMNS, np.concatenate(parts))
    if events:
        client.insert("market_events", events, column_names=EVENT_COLUMNS)
    bar_files.write_bars({code: np.concatenate(parts) for code, parts in bars.items()}, days[0], days[-1], config.bars)
    counts = [[day, sum(len(parts[i]) for parts in bars.values())] for i, day in enumerate(days)]
    client.insert("candles_minute_days", counts, column_names=["day", "bars"])
    return np.concatenate(daily)


class _MinuteTotals:
    """지수와 함께 적는 시장 전체의 누적 거래량과 거래대금. 넣은 종목만 더한 값이다."""

    def __init__(self, market: SampleMarket, day: date) -> None:
        self.start = clock.at(day, 8)
        self.volume = {name: np.zeros(721, dtype=np.int64) for name in market.markets}
        self.value = {name: np.zeros(721, dtype=np.int64) for name in market.markets}

    def add(self, name: str, bars: np.ndarray) -> None:
        minute = (bars["bar_close_time"] - self.start) // 60
        self.volume[name][minute] += bars["volume"]
        self.value[name][minute] += bars["traded_value"]

    def until(self, name: str, moments: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        minute = ((moments - self.start) // 60).astype(np.int64)
        return np.cumsum(self.volume[name])[minute], np.cumsum(self.value[name])[minute] // 1_000_000


def vi_events(market: SampleMarket, day: date, until: float | None = None) -> list[list[object]]:
    """변동성 완화 장치가 걸리고 풀린 기록."""
    found = []
    for code, minute, price in market.halts(day):
        for state, at in (("static", minute), ("off", minute + 2)):
            seconds = clock.at(day, 8) + at * 60
            if until is None or seconds <= until:
                moment = clock.to_kst(seconds)
                found.append([code, moment, moment, "LS", rows.KEY, "KRX", "vi", state, price, ""])
    return found


def load_daily(client: db.Client, market: SampleMarket, plan: Plan, minute_days: np.ndarray) -> None:
    """1분봉이 없는 옛날의 일봉과 지수를 만들고, 1분봉에서 나온 일봉과 이어 붙인다."""
    first = plan.minute_days[0]
    old = market.daily_bars(first)
    parts = []
    for i, code in enumerate(market.codes):
        part = np.zeros(len(old["day"]), bar_tables.DAILY)
        part["code"] = code.encode()
        part["day"] = [db.day_number(day) for day in old["day"]]
        for name in ("open", "high", "low", "close", "volume", "traded_value"):
            part[name] = old[name][:, i]
        recent = minute_days[minute_days["code"] == code.encode()]
        part = np.concatenate([part, recent[np.argsort(recent["day"])]])
        part["prev_close"] = np.append(-1, part["close"][:-1])
        parts.append(part)
    bar_tables.insert_days(client, np.concatenate(parts))

    index = market.index_daily_bars(first)
    closing = np.array([clock.at(day, 15, 30) for day in index["day"]], dtype=float)
    nothing = np.zeros(len(closing), dtype=np.int64)
    for k, name in enumerate(market.markets):
        column = {key: index[key][:, k] for key in ("open", "high", "low", "close", "previous")}
        body = rows.index_rows(name, closing, column["close"], column["previous"], column["open"], column["high"], column["low"], nothing, nothing)
        db.insert_rows(client, "market_index", rows.INDEX_COLUMNS, body)


# --- 회사, 뉴스, 공시 ---


def load_companies(client: db.Client, market: SampleMarket) -> None:
    columns = ["code", "name", "market", "sector", "summary", "founded", "ceo", "homepage", "listed_shares"]
    table = [[c.code, c.name, c.market, c.sector, c.summary, date.fromisoformat(c.founded) if c.founded else None, c.ceo, c.homepage, c.listed_shares] for c in market.companies]
    client.insert("stock_info", table, column_names=columns)
    now = clock.now_kst()
    corps = [[_corp_code(c.code), c.name, "", c.code, market.first_day, now] for c in market.companies]
    client.insert("dart_corps", corps, column_names=["corp_code", "corp_name", "corp_eng_name", "stock_code", "modify_date", "updated"])


def load_news(client: db.Client, market: SampleMarket) -> None:
    hosts: dict[str, str] = {}
    articles, mentions = [], []
    for item in market.data["news"]:
        host = hosts.setdefault(item["press"], f"press{len(hosts) + 1}.example.com")
        at, link = datetime.fromisoformat(item["at"]), f"https://example.com/news/{item['id']}"
        articles.append([at, link, f"https://{host}/{item['id']}", item["title"], item["summary"], market.companies[market.position[item["codes"][0]]].name, "sample", at])
        for code in item["codes"]:
            name = market.companies[market.position[code]].name
            mentions.append([code, at, link, name, int(name in item["title"]), at])
    client.insert("news_articles", articles, column_names=["pub_ts", "link", "originallink", "title", "description", "query", "source", "recv_ts"])
    client.insert("news_mentions", mentions, column_names=["symbol", "pub_ts", "link", "name", "in_title", "recv_ts"])
    client.insert("news_press", [[host, press] for press, host in hosts.items()], column_names=["host", "name"])


def load_disclosures(client: db.Client, market: SampleMarket) -> None:
    """계약 하나가 공시 하나다. 정정과 해지도 따로 올라온다. 접수번호는 실제 번호와 겹치지 않게 뒤 여섯 자리를 9로 시작한다."""
    found = []
    for contract in market.data["contracts"]:
        found.append((contract["disclosed_at"], "단일판매ㆍ공급계약체결", "signed", contract, contract["amount"], contract["ends_on"], None))
        if contract["corrected"]:
            fixed = contract["corrected"]
            found.append((fixed["at"], "[기재정정]단일판매ㆍ공급계약체결", "signed", contract, fixed["amount"], fixed["ends_on"], contract["disclosed_at"]))
        if contract["terminated_at"]:
            found.append((contract["terminated_at"], "단일판매ㆍ공급계약해지", "cancelled", contract, contract["amount"], contract["ends_on"], None))
    disclosures, contracts = [], []
    for number, (at, title, kind, contract, amount, ends_on, origin) in enumerate(sorted(found, key=lambda item: item[0]), start=1):
        moment = datetime.fromisoformat(at)
        seller = market.companies[market.position[contract["seller"]]]
        receipt = f"{moment:%Y%m%d}{900_000 + number}"
        disclosures.append([moment.date(), receipt, number, _corp_code(seller.code), seller.name, seller.code, "Y" if seller.market == "KOSPI" else "K", title, seller.name, "", 1, moment])
        contracts.append([moment.date(), receipt, _corp_code(seller.code), seller.name, seller.code, title, kind, "ok", "", contract["buyer_text"], contract["product"], "", amount,
                          date.fromisoformat(contract["starts_on"]), date.fromisoformat(ends_on), moment.date() if kind == "signed" else None,
                          moment.date() if kind == "cancelled" else None, datetime.fromisoformat(origin).date() if origin else None, "[]", moment])  # fmt: skip
    client.insert("dart_disclosures", disclosures, column_names=["rcept_dt", "rcept_no", "seq", "corp_code", "corp_name", "stock_code", "corp_cls", "report_nm", "flr_nm", "rm", "live", "recv_ts"])
    client.insert("dart_supply_contracts", contracts, column_names=["rcept_dt", "rcept_no", "corp_code", "corp_name", "stock_code", "report_nm", "kind", "status", "subsidiary", "counterparty", "item",
                                                                    "detail", "amount", "start_dt", "end_dt", "signed_dt", "cancelled_dt", "origin_dt", "fields", "recv_ts"])  # fmt: skip


def _corp_code(code: str) -> str:
    return f"99{code}"


# --- 시험 날 ---


def load_today(config: Config, market: SampleMarket, until: float | None = None) -> float:
    """시험 날의 줄과 큐를 지우고, 08:00부터 지금(시험 날이 아니면 시작 시각)까지 다시 넣는다. 넣은 마지막 때를 돌려준다."""
    schema.refuse_unless_test(config)
    day = market.live_day
    if until is None:
        until = clock.now() if clock.at(day, 8) <= clock.now() < clock.at(day, 20) else market.live_starts_at
    client = db.connect(config)
    clear_from(config, client, day)

    totals = _MinuteTotals(market, day)
    ticks_loaded = 0
    moments = np.arange(clock.at(day, 8), until - rows.LATENCY, 10.0)  # 호가와 지수는 10초마다
    moments = moments[(moments < clock.at(day, 8, 50)) | (moments >= clock.at(day, 9))]
    for company in market.companies:
        ticks = market.ticks(company.code, day)
        body = rows.tick_rows(ticks, until)
        ticks_loaded += len(body)
        db.insert_rows(client, "ticks_trade", rows.TICK_COLUMNS, body)
        db.insert_rows(client, "ticks_orderbook", rows.BOOK_COLUMNS, rows.book_rows(company.code, market.books(ticks, moments)))
        bars = make_bars(ticks.ts, ticks.price, ticks.volume, ticks.cum_volume, ticks.prev_close)
        totals.add(company.market, bars[bars["bar_close_time"] <= until])
    regular = moments[(moments >= clock.at(day, 9)) & (moments <= clock.at(day, 15, 30))]
    for name in market.markets:
        db.insert_rows(client, "market_index", rows.INDEX_COLUMNS, rows.index_day_rows(market, name, day, regular, *totals.until(name, regular)))
    events = vi_events(market, day, until)
    if events:
        client.insert("market_events", events, column_names=EVENT_COLUMNS)
    print(f"{config.clickhouse_db}: {day} cleared and loaded until {clock.to_kst(until):%H:%M:%S}, {ticks_loaded:,} ticks")
    return until


def clear_from(config: Config, client: db.Client, day: date) -> None:
    """시험 날부터의 줄과 큐를 지운다. 뒷날의 줄은 시험을 켜 둔 채 날이 넘어갔을 때만 생긴다."""
    schema.refuse_unless_test(config)
    begin = clock.day_start(day)
    wait = "SETTINGS lightweight_deletes_sync = 2"
    for table in ("ticks_trade", "ticks_orderbook", "market_events", "market_index"):
        client.command(f"DELETE FROM {table} WHERE ts >= toDateTime64({begin}, 3) {wait}")
    client.command(f"DELETE FROM candles_minute WHERE time >= toDateTime({begin}) {wait}")
    for table in ("candles_minute_days", "candles_day", "tick_gaps"):
        client.command(f"DELETE FROM {table} WHERE day >= {{day:Date}} {wait}", parameters={"day": day})
    client.command(f"DELETE FROM market_state WHERE name != {{name:String}} {wait}", parameters={"name": schema.SAMPLE_MARK})
    bar_files.forget_days(market_calendar.trading_days(day, day + timedelta(days=40)), config.bars)
    shutil.rmtree(config.spool, ignore_errors=True)  # Redis가 멈췄을 때 파일에 적어 둔 체결
    with redis.Redis.from_url(config.redis_url) as queue:
        queue.delete(config.trade_stream, config.fill_stream, config.focus_key)


if __name__ == "__main__":
    sys.exit(main())
