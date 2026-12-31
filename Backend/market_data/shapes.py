"""바깥으로 나가는 모양. 화면이 받는 JSON의 칸 이름은 이 파일에만 있다.

모양은 docs/interfaces.md 3장과 Frontend/requirements.md 8.2를 따른다. 시각은 Unix 초, 비율은 %,
없음은 `[]`, 모름은 `null`이다.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

import numpy as np

from market_data.bar_files import SESSIONS
from market_data.history import Article, Company, YearRange
from market_data.intervals import UNKNOWN
from market_data.live_market import StockDay, Trade
from market_data.prices import change_pct, price_limits
from market_data.tick import SIDES

BAR_COLUMNS = ["t", "open", "high", "low", "close", "volume", "value", "session", "prev_close"]
TICK_COLUMNS = ["code", "t", "price", "volume", "cum_volume", "side", "exchange"]
QUOTE_COLUMNS = ["code", "price", "change_pct", "volume", "value", "t"]


def dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def error(code: str, message: str) -> dict[str, Any]:
    return {"error": {"code": code, "message": message}}


# --- 장 상태 ---


def market_state(*, t: float, day: str, is_today: bool, session: str, holiday: str | None, next_open_t: int | None, last_tick_t: int | None, source: str) -> dict[str, Any]:
    return {"t": int(t), "day": day, "is_today": is_today, "session": session, "holiday": holiday, "next_open_t": next_open_t, "last_tick_t": last_tick_t, "source": source}


# --- 봉과 틱 ---


def bars(code: str, interval: str, rows: np.ndarray, more: bool, cum_volume: int) -> dict[str, Any]:
    """cum_volume은 마지막 봉이 오늘의 누적 거래량을 얼마까지 반영했는지다. 오늘 체결이 들어 있지 않으면 0이다."""
    return {"code": code, "interval": interval, "columns": BAR_COLUMNS, "rows": bar_rows(rows), "more": more, "cum_volume": cum_volume}


def bar_rows(rows: np.ndarray) -> list[list[Any]]:
    """rows의 칸 순서가 BAR_COLUMNS와 같고 마지막 칸(cum_volume)만 뺀다."""
    is_index = rows.dtype["close"].kind == "f"
    return [_bar_row(row, is_index) for row in rows.tolist()]


def _bar_row(row: tuple[Any, ...], is_index: bool) -> list[Any]:
    t, opened, high, low, close, volume, value, session, prev_close, _ = row
    if is_index:
        opened, high, low, close, prev_close = (round(price, 2) for price in (opened, high, low, close, prev_close))
    return [t, opened, high, low, close, _known(volume), _known(value), None if session == UNKNOWN else SESSIONS[session], None if prev_close == UNKNOWN else prev_close]


def _known(value: int) -> int | None:
    return None if value == UNKNOWN else value


def ticks(rows: Iterable[Trade], more: bool | None = None) -> dict[str, Any]:
    answer: dict[str, Any] = {"columns": TICK_COLUMNS, "rows": [list(row) for row in rows]}
    if more is not None:
        answer["more"] = more
    return answer


def stored_trades(code: str, rows: np.ndarray) -> list[Trade]:
    return [Trade(code, t, price, volume, cum, SIDES[side], "NXT" if nxt else "KRX") for t, price, volume, cum, side, nxt in rows.tolist()]


# --- 호가 ---


def orderbook(code: str, book: tuple[Any, ...] | None) -> dict[str, Any]:
    if book is None:
        return {"code": code, "t": None, "asks": None, "bids": None, "total_ask": None, "total_bid": None}
    _, t, ask_prices, ask_volumes, bid_prices, bid_volumes, total_ask, total_bid = book
    return {"code": code, "t": int(t), "asks": _levels(ask_prices, ask_volumes), "bids": _levels(bid_prices, bid_volumes), "total_ask": int(total_ask), "total_bid": int(total_bid)}


def _levels(prices: Sequence[int], volumes: Sequence[int]) -> list[list[int]]:
    """가격이 0인 칸은 그 단계의 호가가 없는 것이라 뺀다(상한가, 하한가 근처)."""
    return [[int(price), int(volume)] for price, volume in zip(prices, volumes, strict=True) if price > 0]


# --- 종목 ---


def stock(company: Company, day: StockDay | None) -> dict[str, Any]:
    price = day.price if day else None
    prev_close = day.prev_close if day else None
    return {
        "code": company.code, "name": company.name, "market": company.market,
        "price": price, "prev_close": prev_close, "change_pct": change_pct(price, prev_close),
        "volume": day.cum_volume if day else 0, "value": day.value if day else 0, "t": day.last_t if day else None,
    }  # fmt: skip


def stock_detail(company: Company, day: StockDay | None, year: YearRange | None, themes: list[dict[str, str]] | None) -> dict[str, Any]:
    rows = day.bar_rows() if day else np.zeros(0)
    traded = len(rows) > 0
    opened, high, low = (int(rows["open"][0]), int(rows["high"].max()), int(rows["low"].min())) if traded else (None, None, None)
    limits = price_limits(day.prev_close) if day and day.prev_close else (None, None)
    price = day.price if day else None
    return {
        **stock(company, day),
        "open": opened, "high": high, "low": low, "upper_limit": limits[0], "lower_limit": limits[1],
        "prev_volume": year.prev_volume if year else None,
        "high_52w": max((value for value in (high, year.high if year else None) if value), default=None),
        "low_52w": min((value for value in (low, year.low if year else None) if value), default=None),
        "market_cap": price * company.listed_shares if price and company.listed_shares else None,
        "listed_shares": company.listed_shares,
        "company": {"sector": company.sector, "summary": company.summary, "founded": company.founded, "ceo": company.ceo, "homepage": company.homepage},
        "themes": themes,
    }  # fmt: skip


def quote_row(day: StockDay) -> list[Any]:
    return [day.code, day.price, change_pct(day.price, day.prev_close), day.cum_volume, day.value, day.last_t]


# --- 순위, 테마, 지수 ---


def ranking(t: int | None, by: str, total: int, rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"t": t, "by": by, "total": total, "rows": rows}


def ranking_row(rank: int, stock_shape: dict[str, Any], spark: list[int], surge_pct: float | None, volume_ratio: float | None, today: dict[str, Any] | None) -> dict[str, Any]:
    return {**stock_shape, "rank": rank, "spark": spark, "surge_pct": surge_pct, "volume_ratio": volume_ratio, "today": today}


def day_mark(articles: list[Article] | None) -> dict[str, Any]:
    """그날 함께 있던 뉴스와 공시. 가장 늦은 것 하나의 제목을 함께 준다."""
    if not articles:
        return {"count": 0}
    latest = articles[0]
    return {"count": len(articles), "title": latest.title, "link": latest.link, "t": latest.t}


def theme(theme_id: str, name: str, codes: list[str], pcts: list[float | None], value: int) -> dict[str, Any]:
    known = [pct for pct in pcts if pct is not None]
    return {
        "id": theme_id, "name": name, "change_pct": round(sum(known) / len(known), 2) if known else None,
        "up": sum(pct > 0 for pct in known), "down": sum(pct < 0 for pct in known), "flat": sum(pct == 0 for pct in known),
        "value": value, "codes": codes,
    }  # fmt: skip


def index(name: str, value: float, change: float, t: int) -> dict[str, Any]:
    """지수의 등락률은 LS가 준 값 대신 지수와 전일 대비로 계산한다(수집기-README)."""
    before = value - change
    return {"name": name, "value": round(value, 2), "change_pct": round(change / before * 100, 2) if before else None, "t": t}


def index_detail(shape: dict[str, Any], change: float, counts: Mapping[str, int], value_traded: int, spark: list[list[float]]) -> dict[str, Any]:
    return {**shape, "change": round(change, 2), **counts, "value_traded": value_traded, "spark": spark}


# --- 체결 통계와 거래 현황 ---


def trade_stats(day: StockDay | None, code: str, date_text: str) -> dict[str, Any]:
    by_price = sorted(day.by_price.items(), reverse=True) if day else []
    by_minute = sorted(day.by_minute.items()) if day else []
    return {
        "code": code, "day": date_text, "cum_volume": day.cum_volume if day else 0,
        "by_price": {"columns": ["price", "buy", "sell", "unknown"], "rows": [[price, buy, sell, unknown] for price, (unknown, buy, sell) in by_price]},
        "by_minute": {"columns": ["t", "buy", "sell"], "rows": [[start + 60, buy, sell] for start, (_, buy, sell) in by_minute]},
    }  # fmt: skip


def flow(code: str, date_text: str, by_minute: Mapping[int, Sequence[int]] | None) -> dict[str, Any]:
    """외국인·기관·개인의 수급은 받는 곳이 없어 늘 null이다. 체결을 저장하지 않은 날은 매수·매도도 모른다."""
    answer: dict[str, Any] = {"code": code, "day": date_text, "investors": None, "sides": None, "by_half_hour": None}
    if by_minute is None:
        return answer
    halves: dict[int, list[int]] = {}
    totals = [0, 0, 0]
    for start, amounts in sorted(by_minute.items()):
        half = halves.setdefault(start // 1800 * 1800 + 1800, [0, 0])
        half[0] += amounts[1]
        half[1] += amounts[2]
        totals = [total + amount for total, amount in zip(totals, amounts, strict=True)]
    answer["sides"] = {"buy": totals[1], "sell": totals[2], "unknown": totals[0]}
    answer["by_half_hour"] = {"columns": ["t", "buy", "sell"], "rows": [[t, buy, sell] for t, (buy, sell) in halves.items()]}
    return answer


# --- 뉴스와 공시 ---


def news(items: list[Article] | None, more: bool, known_from: int | None) -> dict[str, Any]:
    rows = None if items is None else [{"t": item.t, "title": item.title, "press": item.press, "link": item.link} for item in items]
    return {"items": rows, "more": more, "known_from": known_from}


def disclosures(items: list[Article] | None, more: bool, known_from: int | None) -> dict[str, Any]:
    rows = None if items is None else [{"t": item.t, "title": item.title, "link": item.link} for item in items]
    return {"items": rows, "more": more, "known_from": known_from}


# --- 받은 시세의 양 ---


def data_status(*, day: str, t: int, live: bool, totals: dict[str, Any], by_minute: list[list[int]], gaps: list[dict[str, Any]] | None, symbols: list[list[Any]]) -> dict[str, Any]:
    return {
        "day": day, "t": t, "live": live, "totals": totals,
        "by_minute": {"columns": ["t", "ticks", "orderbooks"], "rows": by_minute},
        "gaps": gaps,
        "symbols": {"columns": ["code", "name", "ticks", "first_t", "last_t", "cum_volume", "bar_volume", "state"], "rows": symbols},
    }  # fmt: skip


# --- /ws/market. 종목마다 글을 한 번만 만들어 보는 사람 모두에게 같은 것을 보낸다 ---


def trade_text(rows: Iterable[Trade]) -> str:
    """틱 여러 줄을 쉼표로 이은 글. 바깥 괄호는 아래에서 붙인다."""
    return ",".join(dump(row) for row in rows)


_TICK_HEAD = f'"columns":{dump(TICK_COLUMNS)},"rows":['


def ticks_message(kind: str, texts: Iterable[str]) -> str:
    """kind는 ticks나 fill."""
    return f'{{"type":"{kind}",{_TICK_HEAD}{",".join(texts)}]}}'


def snapshot_message(code: str, cum_volume: int, rows: Iterable[Trade]) -> str:
    return f'{{"type":"snapshot","code":"{code}","cum_volume":{cum_volume},{_TICK_HEAD}{trade_text(rows)}]}}'


def bars_message(code: str, rows: np.ndarray, gaps: list[int]) -> str:
    """gaps는 아직 빠진 체결이 있는 봉의 시각이다. 채워지면 그 봉을 다시 보낸다."""
    return dump({
        "type": "bars", "code": code, "interval": "1m", "columns": BAR_COLUMNS, "rows": bar_rows(rows), "gaps": gaps,
        "cum_volume": int(rows["cum_volume"][-1]),
    })  # fmt: skip


def quotes_message(texts: Iterable[str]) -> str:
    return f'{{"type":"quotes","columns":{dump(QUOTE_COLUMNS)},"rows":[{",".join(texts)}]}}'


def orderbook_message(shape: dict[str, Any]) -> str:
    return dump({"type": "orderbook", **shape})


def indices_message(shapes: list[dict[str, Any]]) -> str:
    return dump({"type": "indices", "indices": shapes})


def state_message(kind: str, state: dict[str, Any]) -> str:
    """kind는 hello나 market."""
    return dump({"type": kind, "state": state})


def alive_message(t: float) -> str:
    return f'{{"type":"alive","t":{int(t)}}}'


def error_message(message: str) -> str:
    return dump({"type": "error", "message": message})
