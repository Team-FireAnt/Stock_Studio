"""시세 서버(interfaces 3장)에 묻는다."""

from __future__ import annotations

import time
from collections.abc import Iterable
from dataclasses import dataclass, fields
from typing import Any
from urllib.parse import quote as url_quote

import httpx

from app.errors import Refused
from app.matching import Level, Orderbook

_NAME_SECONDS = 3_600  # 종목 이름은 거의 바뀌지 않는다
_CODES_AT_ONCE = 200
_CONNECTIONS = 8  # httpx는 요청마다 열린 연결을 모두 살핀다. 100개를 열면 오히려 느려져서, 나머지는 줄을 세운다


@dataclass(frozen=True)
class Quote:
    """종목의 지금 값. 모르는 값은 None이다."""

    code: str
    name: str
    market: str | None
    price: int | None
    prev_close: int | None
    volume: int | None  # 그날 누적 거래량
    t: int | None


@dataclass(frozen=True)
class Bar:
    t: int  # 봉이 끝난 시각
    open: float
    high: float
    low: float
    close: float
    volume: int
    value: int
    prev_close: float | None


class MarketUnavailable(Refused):
    def __init__(self) -> None:
        super().__init__(503, "no_market", "지금 시세를 받지 못하고 있으니 잠시 뒤에 다시 해 주세요.")


class MarketClient:
    def __init__(self, base_url: str, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=httpx.Timeout(5.0, connect=1.0), limits=httpx.Limits(max_connections=_CONNECTIONS), transport=transport
        )
        self._names: dict[str, tuple[float, str, str | None]] = {}

    async def close(self) -> None:
        await self._http.aclose()

    async def quotes(self, codes: Iterable[str]) -> dict[str, Quote]:
        """아는 종목만 담아 준다. 없는 코드는 빠진다."""
        wanted = sorted(set(codes))
        found: dict[str, Quote] = {}
        for start in range(0, len(wanted), _CODES_AT_ONCE):
            answer = await self._get("/api/stocks", codes=",".join(wanted[start : start + _CODES_AT_ONCE]))
            for row in answer["stocks"]:
                quote = Quote(
                    code=row["code"],
                    name=row.get("name") or row["code"],
                    market=row.get("market"),
                    price=row.get("price"),
                    prev_close=row.get("prev_close"),
                    volume=row.get("volume"),
                    t=row.get("t"),
                )
                found[quote.code] = quote
                self._names[quote.code] = (time.monotonic(), quote.name, quote.market)
        return found

    async def names(self, codes: Iterable[str]) -> dict[str, tuple[str, str | None]]:
        """이름과 시장. 시세 서버가 답하지 않아도 아는 만큼 준다. 모르면 코드를 이름으로 쓴다."""
        wanted = set(codes)
        fresh_after = time.monotonic() - _NAME_SECONDS
        old = {code for code in wanted if code not in self._names or self._names[code][0] < fresh_after}
        if old:
            try:
                await self.quotes(old)
            except MarketUnavailable:
                pass
        return {code: self._names[code][1:] if code in self._names else (code, None) for code in wanted}

    async def detail(self, code: str) -> dict[str, Any] | None:
        """종목 상세(interfaces 3장). 없는 종목이면 None."""
        return await self._get(f"/api/stocks/{url_quote(code, safe='')}", missing_ok=True)

    async def orderbook(self, code: str) -> Orderbook | None:
        """지금 호가. 시세 서버가 아직 받지 못했으면 None."""
        answer = await self._get("/api/orderbook", code=code, missing_ok=True)
        if answer is None or answer.get("t") is None or answer.get("asks") is None or answer.get("bids") is None:
            return None
        return Orderbook(
            code=code,
            t=answer["t"],
            asks=tuple(Level(int(price), int(shares)) for price, shares in answer["asks"] if price > 0),
            bids=tuple(Level(int(price), int(shares)) for price, shares in answer["bids"] if price > 0),
        )

    async def last_trade_t(self) -> int | None:
        """시장 전체에서 마지막으로 체결된 때. 시세가 들어오고 있는지 볼 때 쓴다."""
        return (await self._get("/api/market/state"))["last_tick_t"]

    async def bars(self, code: str, interval: str, first_t: int, last_t: int) -> list[Bar]:
        """끝난 시각이 first_t~last_t인 봉. 한 번에 다 오지 않으면 앞쪽을 이어서 받는다."""
        bars: list[Bar] = []
        end = last_t
        while True:
            answer = await self._get("/api/bars", code=code, interval=interval, **{"from": first_t, "to": end})
            page = read_bars(answer)
            bars = page + bars
            if not answer.get("more") or not page or page[0].t <= first_t:
                return bars
            end = page[0].t - 1

    async def bars_before(self, code: str, interval: str, count: int, before: int) -> list[Bar]:
        """before보다 먼저 끝난 마지막 count개. 모자라면 있는 만큼 준다."""
        return read_bars(await self._get("/api/bars", code=code, interval=interval, count=count, before=before))

    async def get(self, path: str, **params: Any) -> Any:
        """따로 정리할 것이 없는 답(공시, 뉴스)을 그대로 받는다."""
        return await self._get(path, **params)

    async def _get(self, path: str, *, missing_ok: bool = False, **params: Any) -> Any:
        try:
            response = await self._http.get(path, params=params)
            if missing_ok and response.status_code == 404:
                return None
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise MarketUnavailable() from error


def read_bars(message: dict[str, Any]) -> list[Bar]:
    """`columns`와 `rows`로 온 봉. HTTP의 답과 WebSocket의 `bars`가 같은 모양이다."""
    index = {name: place for place, name in enumerate(message["columns"])}
    names = [field.name for field in fields(Bar)]
    return [Bar(**{name: row[index[name]] for name in names}) for row in message["rows"]]
