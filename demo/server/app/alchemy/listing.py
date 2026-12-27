"""바이트코드를 사람이 읽을 수 있게 쓴다. 명령마다 어느 줄에서 나왔는지 보이도록 소스의 줄을 함께 적는다."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .bytecode import Instruction, Program
from .korean import decimal
from .source import show


def listing(program: Program, name: Callable[[str], str]) -> str:
    """name 은 종목코드 → 종목명."""
    source = program.source.split("\n")
    parts = [("지표 갱신: 봉마다 한 번씩", 0, program.body), ("문장: 적힌 순서대로", program.body, program.end)]
    parts += [(f"신호등 {light.spec.id}: {light.spec.text}", (light.group or (light.start,))[0], light.end)
              for light in program.lights]
    out: list[str] = []
    for title, start, end in parts:
        out += ["", f"■ {title}"] if out else [f"■ {title}"]
        line = 0
        for at in range(start, end):
            step = program.code[at]
            if step.line != line:
                line = step.line
                out.append(f"  {line}행  {show(source[line - 1].strip(), 100)}")
            out.append(f"    {at:>4}  {step.op:<17}{_argument(step, program, name)}".rstrip())
    return "\n".join(out)


def _argument(step: Instruction, program: Program, name: Callable[[str], str]) -> str:
    op, arg = step.op, step.arg
    match op:
        case "CONST":
            return _constant(arg)
        case "FIELD":
            symbol, field, lag = arg
            return f"{_owner(symbol, name)}.{field}" + (f"[{lag}]" if lag else "")
        case "TEXT" | "POSITION":
            return f"{_owner(arg[0], name)}.{arg[1]}"
        case "STOCK" | "HOLDING":
            return _owner(arg, name)
        case "STOCKS":
            return f"{len(arg)}종목"
        case "BETWEEN_TIME":
            return " ~ ".join(f"{m // 60:02d}:{m % 60:02d}" for m in arg)
        case "IF_NEW":
            end, symbols, every = arg
            which = (f"{_owner(symbols[0], name)}에" if len(symbols) == 1
                     else f"{len(symbols)}종목 {'가운데 하나라도' if every else '모두'}")
            return f"{which} 새 봉이 없으면 → {end}"
        case "EACH" | "WHERE" | "TOP":
            end, _, _, data = arg
            return f"종목마다 {end - 1}까지" + (f", 앞의 {data}종목" if op == "TOP" else "")
        case "JUMP_IF_FALSE" | "JUMP_IF_TRUE":
            return f"→ {arg}"
        case "SKIP_UNLESS_TRUE":
            return f"→ {arg[0]}"
        case "NEED":
            return f"${arg[1]} 이미 있으면 → {arg[0]}"
        case "LOAD" | "STORE":
            return f"${arg}"
        case "SIGNAL" | "PLOT" | "HIGHLIGHT" | "MARK" | "ALERT":
            return program.plots[arg[0]].name
        case "BUY" | "SELL":
            return program.orders[arg].id
        case "STATE" | "AGO":
            return f"#{arg[0]}"
    if isinstance(arg, tuple):  # 지표 갱신
        size = program.memories[arg[0]].size
        return f"#{arg[0]}" + (f", {size // 60}분" if op == "WITHIN" else f", {size}봉" if size else "")
    return "" if arg is None else str(arg)


def _owner(symbol: str | None, name: Callable[[str], str]) -> str:
    return "stock" if symbol is None else name(symbol)


def _constant(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return f'"{value}"' if isinstance(value, str) else decimal(value)
