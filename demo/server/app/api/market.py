"""시장 API: 상태, 지수, 순위, 테마, 검색, 종목, 관심 종목, 수집 품질. 경로와 모양은 docs/api.md 에 있다."""
from __future__ import annotations

from collections.abc import Collection
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from ..market import rules
from ..market.candles import TIMEFRAMES
from ..market.matrix import MARKETS
from ..market.ranking import SORTS, Filters
from ..services import Services, services

router = APIRouter()


def stock_code(symbol: str, svc: Services = Depends(services)) -> str:
    """경로의 종목코드. 아는 종목인지 먼저 확인한다."""
    if symbol not in svc.universe:
        raise HTTPException(404, "없는 종목이에요. 종목코드를 확인해 주세요.")
    return symbol


def moment(at: int | None = None) -> int | None:
    """?at= 으로 받은 시각. 아직 오지 않은 시각은 지금으로 본다."""
    return None if at is None else min(max(at, 0), int(rules.now_kst().timestamp()))


def _one_of(value: str, allowed: Collection[str], what: str) -> str:
    if value not in allowed:
        raise HTTPException(422, f"{what} 값이 잘못됐어요. {', '.join(allowed)} 가운데 하나여야 해요.")
    return value


def _stored(svc: Services, day: date | None) -> date | None:
    if day and day not in svc.store.days():
        raise HTTPException(404, f"{day.month}월 {day.day}일에는 저장된 시세가 없어요.")
    return day


def _between(value: int, low: int, high: int) -> int:
    return max(low, min(value, high))


# ---- 시장 전체 ----------------------------------------------------------------


@router.get("/status")
def status(svc: Services = Depends(services)) -> dict[str, Any]:
    return svc.market.status()


@router.get("/indices")
def indices(svc: Services = Depends(services)) -> dict[str, Any]:
    return svc.market.indices()


@router.get("/ranking")
def ranking(sort: str = "value", market: str | None = None, theme: str | None = None,
            min_change: float | None = None, max_change: float | None = None, min_value: int | None = None,
            min_price: int | None = None, max_price: int | None = None, limit: int = 100,
            svc: Services = Depends(services)) -> dict[str, Any]:
    members = {m.symbol for m in _theme(svc, theme).members} if theme else None
    filters = Filters(market=_one_of(market, MARKETS, "시장") if market else None, members=members, min_change=min_change,
                      max_change=max_change, min_value=min_value, min_price=min_price, max_price=max_price)
    return svc.market.ranking(_one_of(sort, SORTS, "정렬"), filters, _between(limit, 1, 3_000))


@router.get("/themes")
def themes(svc: Services = Depends(services)) -> list[dict[str, Any]]:
    return svc.market.themes()


@router.get("/themes/{name:path}")
def theme(name: str, svc: Services = Depends(services)) -> dict[str, Any]:
    return svc.market.theme(_theme(svc, name))


def _theme(svc: Services, name: str):
    found = svc.market.book.theme_def(name)
    if not found:
        raise HTTPException(404, f"'{name}' 테마는 없어요.")
    return found


@router.get("/search")
def search(q: str = "", svc: Services = Depends(services)) -> list[dict[str, Any]]:
    return svc.market.search(q)


@router.get("/pipeline")
def pipeline(day: date | None = None, svc: Services = Depends(services)) -> dict[str, Any]:
    return svc.market.pipeline(_stored(svc, day))


# ---- 종목 --------------------------------------------------------------------


@router.get("/stocks/{symbol}")
def stock(symbol: str = Depends(stock_code), svc: Services = Depends(services)) -> dict[str, Any]:
    return svc.market.pages.detail(symbol)


@router.get("/stocks/{symbol}/candles")
def candles(symbol: str = Depends(stock_code), tf: str = "1m", count: int = 400,
            before: float | None = Query(None, allow_inf_nan=False), hours: str = "regular",
            svc: Services = Depends(services)) -> dict[str, Any]:
    _one_of(tf, TIMEFRAMES, "봉 길이")
    _one_of(hours, ("regular", "all"), "시간")
    return svc.market.pages.candles(symbol, tf, _between(count, 1, 2_000), before, all_hours=hours == "all")


@router.get("/stocks/{symbol}/trades")
def trades(symbol: str = Depends(stock_code), limit: int = 60, at: int | None = Depends(moment),
           svc: Services = Depends(services)) -> list[dict[str, Any]]:
    return svc.market.pages.trades(symbol, _between(limit, 1, 1_000), at)


@router.get("/stocks/{symbol}/orderbook")
def orderbook(symbol: str = Depends(stock_code), at: int | None = Depends(moment),
              svc: Services = Depends(services)) -> dict[str, Any] | None:
    return svc.market.pages.orderbook(symbol, at)


@router.get("/stocks/{symbol}/snapshot")
def snapshot(symbol: str = Depends(stock_code), at: int | None = Depends(moment),
             svc: Services = Depends(services)) -> dict[str, Any]:
    return svc.market.pages.snapshot(symbol, at)


@router.get("/stocks/{symbol}/flow")
def flow(symbol: str = Depends(stock_code), day: date | None = None,
         svc: Services = Depends(services)) -> dict[str, Any]:
    return svc.market.pages.flow(symbol, _stored(svc, day))


@router.get("/stocks/{symbol}/news")
def news(symbol: str = Depends(stock_code), svc: Services = Depends(services)) -> list[dict[str, Any]]:
    return svc.market.pages.news(symbol)


@router.get("/stocks/{symbol}/disclosures")
def disclosures(symbol: str = Depends(stock_code), svc: Services = Depends(services)) -> list[dict[str, Any]]:
    return svc.market.pages.disclosures(symbol)


@router.get("/stocks/{symbol}/profile")
def profile(symbol: str = Depends(stock_code), svc: Services = Depends(services)) -> dict[str, Any]:
    return svc.market.pages.profile(symbol)


# ---- 관심 종목 ----------------------------------------------------------------


@router.get("/watchlist")
def watchlist(svc: Services = Depends(services)) -> list[dict[str, Any]]:
    return svc.market.watched_quotes()


@router.put("/watchlist/{symbol}", status_code=204)
def watch(symbol: str = Depends(stock_code), svc: Services = Depends(services)) -> None:
    svc.market.watchlist.add(symbol)


@router.delete("/watchlist/{symbol}", status_code=204)
def unwatch(symbol: str = Depends(stock_code), svc: Services = Depends(services)) -> None:
    svc.market.watchlist.remove(symbol)
