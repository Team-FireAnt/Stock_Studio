"""화면에서 켠 전략을 장중에 계속 돌리고, 봉이 끝날 때마다 생긴 결과를 HTTP로 준다(이슈 #115).

켜 둘 수 있는 것은 차트 전략 하나와 매매 전략 하나다. 로그인이 없어서 누가 열어도 같은 것이 보인다.
켜 둔 전략과 결과는 메모리에만 있다. 시세 서버를 다시 켜면 모두 사라지므로 화면에서 다시 켜야 한다.
"""

import asyncio
import json
import logging
import re
from contextlib import AsyncExitStack
from datetime import datetime
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from history import SEOUL
from live import Live
from strategy import StrategyError, StrategyRun, follow_live, open_strategy
from strategy_requests import LISTS, AccountRequest, create_failure, give_up_when_late, require_graph_server

logger = logging.getLogger("uvicorn.error")

FINISH_SECONDS = 5
READ_FAILED = "시세를 읽지 못해 전략을 멈췄습니다. 다시 켜 주세요."
BROKEN = "서버 오류로 전략을 멈췄습니다. 서버 로그를 보세요."

Kind = Literal["chart", "trade"]


def find_kind(source: str) -> Kind:
    """화면과 같은 방법이다. 코드에 buy(나 sell(이 있으면 매매 전략으로 본다. 문자열과 주석은 보지 않는다."""
    code = re.sub(r'"[^"\n]*"|//[^\n]*', " ", source)
    return "trade" if re.search(r"\b(buy|sell)\s*\(", code) else "chart"


def merge_results(results: list[dict]) -> dict:
    """봉마다의 결과를 이어 하나로 만든다. 모두 이으면 VM을 한 번에 돌린 결과와 같다(alchemy/spec/stream.md)."""
    merged = create_failure([]) | {"ok": True}
    plots: dict[tuple[str | None, int], dict] = {}  # (종목, 그 종목의 몇 번째 선인지) -> 선
    equity: dict[str, dict] = {}  # 같은 시각이 다시 오면 새 값으로 바꾼다
    for result in results:
        merged |= {name: result[name] for name in ("code", "interval", "return_pct", "trade_count")}
        for index, plot in enumerate(result.get("plots", ())):  # 결과 하나에는 한 종목의 선만 있다
            known = plots.setdefault((plot["code"], index), plot | {"points": []})
            known["points"] += plot["points"]
        for point in result.get("equity", ()):
            equity[point["bar_close_time"]] = point
        for name in set(LISTS) - {"plots", "equity"}:
            merged[name] += result.get(name, ())
    return merged | {"plots": list(plots.values()), "equity": list(equity.values())}


class LiveStrategy:
    """켜 둔 전략 하나."""

    def __init__(self, request: AccountRequest, kind: Kind):
        self.id = uuid4().hex
        self.request = request
        self.kind = kind
        self.started_at = datetime.now(SEOUL).replace(microsecond=0)
        self.state: Literal["on", "off", "error"] = "on"
        self.errors: list[dict] = []
        self._results: list[str] = []  # 봉마다의 결과. 하루에 수천 개가 쌓여서 빈 목록을 빼고 글자로 둔다
        self._vm = AsyncExitStack()
        self._run: StrategyRun
        self._following: asyncio.Task
        self._stopping = asyncio.Lock()

    async def start(self, live: Live) -> None:
        """코드가 틀렸으면 StrategyError가 난다. 켠 뒤에 끝난 봉부터만 사고판다."""
        trade_from = ["--trade-from", str(int(self.started_at.timestamp()))]
        self._run = await self._vm.enter_async_context(open_strategy(
            self.request.source, self.request.codes, self.request.leader, [*self.request.to_options(), *trade_from]))
        self._add(self._run.started)
        self._following = asyncio.create_task(self._follow(live))

    async def stop(self) -> None:
        """체결을 기다리던 주문은 취소된 것으로 남긴다. 결과는 같은 종류의 다른 전략을 켤 때까지 읽을 수 있다."""
        async with self._stopping:
            if self.state != "on":
                return
            self._following.cancel()
            await asyncio.wait({self._following})
            if self.state != "on":  # 끄는 사이에 스스로 멈췄다
                return
            try:
                async with asyncio.timeout(FINISH_SECONDS):
                    for result in await self._run.finish():
                        self._add(result)
            except (StrategyError, TimeoutError) as error:
                logger.warning("전략을 끄면서 남은 결과를 받지 못했습니다: %r", error)
            self._run.pending_orders.clear()
            self.state = "off"
            await self._vm.aclose()

    def describe(self) -> dict:
        return {"id": self.id, "kind": self.kind, "state": self.state, "started_at": self.started_at.isoformat(),
                "errors": self.errors} | self.request.model_dump()

    def read(self, after: int) -> dict:
        """after번째 뒤에 생긴 결과. 다음에는 next를 after에 넣어 물으면 새로 생긴 것만 온다."""
        orders = [{"code": code} | order for code, order in self._run.pending_orders.items()]
        result = merge_results([json.loads(text) for text in self._results[after:]])
        if not self._results[after:]:  # 새 봉이 없어도 수익률과 거래 횟수는 지금 값을 준다
            latest = json.loads(self._results[-1])
            result |= {name: latest[name] for name in ("code", "interval", "return_pct", "trade_count")}
        return {"id": self.id, "state": self.state, "errors": self.errors, "next": len(self._results),
                "pending_orders": orders, "result": result}

    def _add(self, result: dict) -> None:
        kept = {name: value for name, value in result.items() if value != [] and name != "pending_order"}
        self._results.append(json.dumps(kept, ensure_ascii=False, separators=(",", ":")))

    async def _follow(self, live: Live) -> None:
        try:
            async for result in follow_live(self._run, live):
                self._add(result)
        except StrategyError as error:
            await self._break(error.errors)
        except (RuntimeError, OSError):
            logger.exception("켜 둔 전략에 넣을 봉을 읽지 못했습니다")
            await self._break([{"message": READ_FAILED}])
        except Exception:
            logger.exception("켜 둔 전략이 멈췄습니다")
            await self._break([{"message": BROKEN}])

    async def _break(self, errors: list[dict]) -> None:
        self.state, self.errors = "error", create_failure(errors)["errors"]
        self._run.pending_orders.clear()
        await self._vm.aclose()


class LiveStrategies:
    """종류마다 하나씩 켜 둔 전략. 꺼진 것도 같은 종류를 새로 켤 때까지 남아 있다."""

    def __init__(self, live: Live):
        self._live = live
        self._strategies: dict[Kind, LiveStrategy] = {}
        self._starting = asyncio.Lock()  # 두 사람이 동시에 켜도 하나만 켜지게 한다

    async def start(self, request: AccountRequest) -> LiveStrategy:
        kind = find_kind(request.source)
        async with self._starting:
            if (running := self._strategies.get(kind)) and running.state == "on":
                name = "매매" if kind == "trade" else "차트"
                raise HTTPException(409, f"이미 켜져 있는 {name} 전략이 있습니다. 먼저 꺼 주세요.")
            strategy = LiveStrategy(request, kind)
            async with give_up_when_late("전략 켜기가"):
                await strategy.start(self._live)
            self._strategies[kind] = strategy
            return strategy

    def find(self, strategy_id: str) -> LiveStrategy:
        for strategy in self._strategies.values():
            if strategy.id == strategy_id:
                return strategy
        raise HTTPException(404, "없는 전략입니다. 서버가 다시 켜졌거나 다른 전략으로 바뀌었습니다.")

    def list(self) -> list[LiveStrategy]:
        return [*self._strategies.values()]

    async def close(self) -> None:
        for strategy in self.list():
            await strategy.stop()


def _get_strategies(request: Request) -> LiveStrategies:
    return request.app.state.live_strategies


Strategies = Annotated[LiveStrategies, Depends(_get_strategies)]
After = Annotated[int, Query(ge=0)]
router = APIRouter()


@router.post("/strategy/live")
async def turn_on(request: AccountRequest, strategies: Strategies) -> dict:
    await require_graph_server(request)
    try:
        strategy = await strategies.start(request)
    except StrategyError as error:
        return {"ok": False, "id": None, "errors": create_failure(error.errors)["errors"]}
    return {"ok": True, "id": strategy.id, "errors": []}


@router.get("/strategy/live")
async def list_strategies(strategies: Strategies) -> dict:
    return {"strategies": [strategy.describe() for strategy in strategies.list()]}


@router.get("/strategy/live/{strategy_id}")
async def read_results(strategy_id: str, strategies: Strategies, after: After = 0) -> dict:
    return strategies.find(strategy_id).read(after)


@router.delete("/strategy/live/{strategy_id}")
async def turn_off(strategy_id: str, strategies: Strategies, after: After = 0) -> dict:
    strategy = strategies.find(strategy_id)
    await strategy.stop()
    return strategy.read(after)
