"""언어: 컴파일, 낱말 사전, 차트 공유 형태."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..alchemy import chart_only, compile, compile_out, dictionary
from ..services import Services, services
from .values import Source, Word

router = APIRouter()


class CompileIn(BaseModel):
    source: Source
    symbol: Word | None = None  # 차트에 띄운 종목. 종목을 정하지 않은 코드는 이 종목의 봉을 읽는다


class ShareIn(BaseModel):
    source: Source


@router.post("/alchemy/compile")
def compile_source(body: CompileIn, svc: Services = Depends(services)) -> dict[str, Any]:
    return compile_out(compile(body.source, svc.compile_env(body.symbol)), svc.universe)


@router.get("/alchemy/dictionary")
def words() -> list[dict[str, Any]]:
    return dictionary()


@router.post("/alchemy/share-form")
def share_form(body: ShareIn, svc: Services = Depends(services)) -> dict[str, Any]:
    """남에게 보여 줄 코드. 매매 규칙과, 가진 종목이나 산 가격을 보는 그림을 뺀다. 올리기 전에 무엇이 빠지는지 보여 준다."""
    env = svc.compile_env(svc.check_symbol)
    source, removed = chart_only(body.source, env)
    if not compile(source, env).ok:
        raise HTTPException(422, "코드에 오류가 있어서 공유할 수 없어요. 오류를 먼저 고쳐 주세요.")
    return {"source": source, "removed": removed}
