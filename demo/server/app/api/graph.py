"""지식 그래프: 한 종목을 둘러싼 관계와, 두 종목이 함께 움직인 기록."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from ..graph.service import MAX_PCT
from ..services import Services, services

router = APIRouter()

MAX_MINUTES = 180
EARLIEST = 946_684_800  # 2000년. 이보다 앞선 시각은 잘못 보낸 값이다


def _check_stocks(svc: Services, *symbols: str) -> None:
    for symbol in symbols:
        if symbol not in svc.universe:
            raise HTTPException(404, f"{symbol} 종목이 없어요. 종목코드를 확인해 주세요.")


@router.get("/graph/{symbol}")
def graph(symbol: str, at: int | None = None, svc: Services = Depends(services)) -> dict[str, Any]:
    _check_stocks(svc, symbol)
    if at is not None and at < EARLIEST:
        raise HTTPException(422, "보려는 시각이 올바르지 않아요.")
    return svc.graph.graph(symbol, at)


@router.get("/graph/{leader}/history/{follower}")
def history(leader: str, follower: str, leader_pct: float = 3.0, follow_pct: float = 1.0, within_min: int = 30,
            svc: Services = Depends(services)) -> dict[str, Any]:
    _check_stocks(svc, leader, follower)
    if leader == follower:
        raise HTTPException(422, "서로 다른 두 종목을 골라 주세요.")
    if not (0 < leader_pct <= MAX_PCT and 0 < follow_pct <= MAX_PCT):
        raise HTTPException(422, f"오른 폭은 0보다 크고 {MAX_PCT:.0f}% 이하로 정해 주세요.")
    if not 1 <= within_min <= MAX_MINUTES:
        raise HTTPException(422, f"지켜볼 시간은 1분에서 {MAX_MINUTES}분 사이로 정해 주세요.")
    return svc.graph.history(leader, follower, leader_pct, follow_pct, within_min)
