"""저장한 전략과 차트 공유."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..alchemy import chart_only, compile
from ..services import Services, services
from ..strategies import Changed, declared_name, examples, free_name, renamed
from .values import Id, Source, Word

router = APIRouter()

TEMPLATE = """strategy "새 전략"

on bar_close(1m) {

}
"""


class StrategyIn(BaseModel):
    name: Word | None = None
    source: Source | None = None


class StrategyEdit(StrategyIn):
    base: Source | None = None  # 고치기 시작한 코드


class GalleryIn(BaseModel):
    title: Word = Field(min_length=1)
    description: str = Field("", max_length=500)
    source: Source = Field(min_length=1)


def _out(svc: Services, row: dict[str, Any]) -> dict[str, Any]:
    """types.ts 의 Strategy. 저장한 뒤에 관계나 거래 헌법이 바뀌었을 수 있어서 볼 때마다 다시 검사한다."""
    source = row["source"]
    result = compile(source, svc.compile_env(svc.check_symbol))
    run, runs_on = svc.trading.running(row["id"]) or (None, "")
    return row | {
        "chart_only": result.program is not None and not result.program.trade_symbols,
        "ok": result.ok,
        "errors": sum(d.is_error for d in result.diagnostics),
        # 검사할 때 넣은 종목이 코드에도 적혀 있을 수 있어서, 종목 없이 다시 본다
        "needs_stock": svc.check_symbol in result.symbols and result.ok and not compile(source, svc.compile_env()).ok,
        "run": run,
        "run_outdated": run is not None and renamed(runs_on, "") != renamed(source, ""),
        "last_backtest": svc.trading.last_backtest(row["id"]),
    }


def _row(svc: Services, strategy_id: int) -> dict[str, Any]:
    if row := svc.strategies.get(strategy_id):
        return row
    raise HTTPException(404, "없는 전략이에요. 이미 지웠을 수 있어요.")


@router.get("/strategies")
def strategies(svc: Services = Depends(services)) -> list[dict[str, Any]]:
    return [_out(svc, row) for row in svc.strategies.all()]


@router.post("/strategies")
def create(body: StrategyIn, svc: Services = Depends(services)) -> dict[str, Any]:
    """이름과 코드를 둘 다 주면 코드에 적힌 이름도 그 이름으로 고친다. 이미 있는 이름이면 번호를 붙인다."""
    source = TEMPLATE if body.source is None else body.source
    wanted = (body.name or "").strip() or declared_name(source) or "새 전략"
    name = free_name(wanted, {row["name"] for row in svc.strategies.all()})
    return _out(svc, svc.strategies.create(name, renamed(source, name)))


@router.get("/strategies/examples")
def strategy_examples() -> list[dict[str, str]]:
    return examples()


@router.get("/strategies/{strategy_id}")
def strategy(strategy_id: Id, svc: Services = Depends(services)) -> dict[str, Any]:
    return _out(svc, _row(svc, strategy_id))


@router.put("/strategies/{strategy_id}")
def update(strategy_id: Id, body: StrategyEdit, svc: Services = Depends(services)) -> dict[str, Any]:
    try:
        row = svc.strategies.update(strategy_id, name=(body.name or "").strip(), source=body.source, base=body.base)
    except Changed as e:
        raise HTTPException(409, "그사이 다른 곳에서 이 전략의 코드가 바뀌어서 저장하지 않았어요. 바뀐 코드를 확인해 주세요.") from e
    return _out(svc, row or _row(svc, strategy_id))


@router.delete("/strategies/{strategy_id}", status_code=204)
def delete(strategy_id: Id, svc: Services = Depends(services)) -> None:
    _row(svc, strategy_id)
    if svc.trading.running(strategy_id) is not None:
        raise HTTPException(409, "켜 둔 전략은 지울 수 없어요. 먼저 꺼 주세요.")
    svc.strategies.delete(strategy_id)


@router.get("/gallery")
def gallery(svc: Services = Depends(services)) -> list[dict[str, Any]]:
    return svc.strategies.gallery()


@router.post("/gallery")
def publish(body: GalleryIn, svc: Services = Depends(services)) -> dict[str, Any]:
    """매매 규칙과, 가진 종목이나 산 가격을 보는 그림을 빼고 올린다. 화면이 미리 뺐더라도 서버가 다시 뺀다.

    전략 이름에도 규칙이 적혀 있을 수 있어서 코드의 이름은 제목으로 바꾸고, 뺀 문장은 몇 개인지만 남긴다.
    """
    env = svc.compile_env(svc.check_symbol)
    source, removed = chart_only(body.source, env)
    result = compile(source, env)
    if not result.program:
        raise HTTPException(422, "코드에 오류가 있어서 공유할 수 없어요. 오류를 먼저 고쳐 주세요.")
    if not result.program.plots:
        raise HTTPException(422, "차트에 그리는 코드가 없어서 공유할 것이 없어요.")
    title = body.title.strip()
    return svc.strategies.publish(title, "나", body.description.strip(), renamed(source, title), len(removed))


@router.delete("/gallery/{item_id}", status_code=204)
def take_down(item_id: Id, svc: Services = Depends(services)) -> None:
    if not svc.strategies.take_down(item_id):
        raise HTTPException(404, "이미 내린 차트예요.")
