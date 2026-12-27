"""컴파일러가 만들고 VM 이 읽는 프로그램. 스택에 값을 쌓고 꺼내며 계산하는 명령의 목록이다.

명령은 두 부분으로 나뉜다. 앞부분은 지표를 갱신하고, 뒷부분은 문장을 적힌 순서대로 계산한다. 지표를 먼저 갱신하므로 조건을
끝까지 보든 말든 지표는 봉마다 한 번씩 이번 값을 받는다. 그 뒤에 신호등마다 짧은 코드가 하나씩 붙는다.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from ..contracts import ExitRule, Guards, IfUnfilled, PlotSpec, Side, WatchSpec


@dataclass(frozen=True, slots=True)
class Instruction:
    """op 의 뜻은 vm.py 의 표에 있다. arg 는 op 마다 다르다. 다른 자리로 뛰는 명령은 뛸 자리가 arg 의 첫 값이고, 언제나 뒤쪽으로만 뛴다."""

    op: str
    arg: Any = None
    line: int = 0  # 소스의 줄


@dataclass(frozen=True, slots=True)
class Memory:
    """지표 하나가 쓰는 기억. each 가 있으면 where 안의 지표라 그 종목마다 하나씩 따로 갖는다."""

    op: str
    size: int
    each: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class OrderSpec:
    """BUY 와 SELL 명령이 내는 주문."""

    id: str
    side: Side
    line: int
    max_slip_micro: int
    if_unfilled: IfUnfilled
    quantity: int | None
    amount: int | None
    fraction_micro: int | None


@dataclass(frozen=True, slots=True)
class Light:
    """신호등 하나. start 부터는 상태를, reads 부터 end 까지는 글에 쓸 값들을 쌓는 명령이다. 글은 watch.py 가 쓴다."""

    spec: WatchSpec
    form: str
    label: str
    missing: str
    types: tuple[str, ...]  # 글에 쓸 값의 타입
    symbols: tuple[str, ...]  # 이 조건이 읽는 종목
    warmup: int  # 값을 내려면 봉이 몇 개 있어야 하는지
    start: int
    reads: int
    end: int
    own: tuple[int, ...]  # 종목이 바뀔 때마다 비울 칸
    group: tuple[int, int] | None  # 종목마다 보는 조건이면 묶음을 쌓는 명령의 자리
    memory: int  # form 이 within 이면 그 기억의 번호


@dataclass(frozen=True, slots=True)
class Program:
    """contracts.Program 에 VM 이 쓸 것을 더했다."""

    name: str
    source: str
    interval: int
    symbols: tuple[str, ...]
    trade_symbols: tuple[str, ...]
    since: dict[str, date]
    uses_index: bool
    warmup_bars: int
    exits: tuple[ExitRule, ...]
    guards: Guards
    watches: tuple[WatchSpec, ...]
    plots: tuple[PlotSpec, ...]

    code: tuple[Instruction, ...]
    body: int  # 문장을 계산하는 명령이 시작하는 자리
    end: int  # 문장을 계산하는 명령이 끝나는 자리. 그 뒤는 신호등의 코드다
    slots: int  # 한 봉 안에서 다시 쓰는 값을 담는 칸의 수
    memories: tuple[Memory, ...]
    orders: tuple[OrderSpec, ...]
    lights: tuple[Light, ...]
    fields: dict[str, dict[str, int]]  # 종목 → 읽는 필드 → 몇 봉 전까지 읽는지
    markets: dict[str, str]
