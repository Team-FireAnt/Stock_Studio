"""컴파일 결과를 화면으로 보낼 JSON 모양으로 바꾼다. 모양은 web/src/api/types.ts 의 CompileOut 이다."""
from __future__ import annotations

from dataclasses import asdict
from typing import Any

from ..contracts import Card, CompileResult, Diagnostic


def compile_out(result: CompileResult, universe: Any) -> dict[str, Any]:
    program = result.program
    return {
        "ok": result.ok,
        "name": result.name,
        "interval": result.interval,
        "diagnostics": [_diagnostic(d) for d in result.diagnostics],
        "checks": [asdict(c) for c in result.checks],
        "cards": [_card(c) for c in result.cards],
        "watches": [asdict(w) for w in program.watches] if program else [],
        "symbols": [_symbol(s, s in result.trade_symbols, universe) for s in result.symbols],
        "listing": result.listing,
    }


def _diagnostic(d: Diagnostic) -> dict[str, Any]:
    return {
        "code": d.code, "severity": "error" if d.is_error else "warning", "message": d.message, "hint": d.hint,
        "span": asdict(d.span),
        "fixes": [asdict(f) for f in d.fixes],
        "related": [{"message": message, "span": asdict(span)} for message, span in d.related],
        "check": d.check or None,
    }


def _card(card: Card) -> dict[str, Any]:
    out = asdict(card)
    del out["text"]  # 화면은 parts 를 이어 붙여 읽는다
    out["parts"] = [p if isinstance(p, str) else asdict(p) for p in card.parts]
    return out


def _symbol(symbol: str, traded: bool, universe: Any) -> dict[str, Any]:
    stock = universe.get(symbol)
    return {"symbol": symbol, "name": universe.name(symbol), "market": stock.market if stock else "",
            "role": "trade" if traded else "watch"}
