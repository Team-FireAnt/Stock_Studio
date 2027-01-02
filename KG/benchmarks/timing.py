"""잰 시간을 표 하나로 찍고, 목표 안인지 말한다 (검증 20).

가운데 값만 적으면 가끔 느린 것이 가려진다. 그래서 목표 안인지는 p99(100번
가운데 99번이 이보다 빠르다)로 가리고, 가장 느린 것도 함께 적는다.
"""

import os
import platform
import time
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Target:
    """명세 11.4의 한 줄. `limit`는 ms이고, 목표가 없으면 None이다."""

    name: str
    limit: float | None = None


LOOKUP = Target("바로 이어진 것 찾기", 1)
CHANGE = Target("바뀐 것 하나 넣기", 10)
SCORE = Target("두 칸 점수 계산", 10)
PAST_GRAPH = Target("과거 날짜의 그래프 하나 만들기", 100)
METHOD = Target("두 방식 견주기")
OTHER = Target("목표 없이 참고로 잰 것")


@dataclass(frozen=True)
class Timing:
    """`values`는 한 번마다 걸린 ms다."""

    target: Target
    name: str
    values: Sequence[float]

    @property
    def slow(self) -> float:
        return float(np.quantile(self.values, 0.99))

    @property
    def is_within(self) -> bool:
        return self.target.limit is None or self.slow <= self.target.limit


@dataclass(frozen=True)
class Pace:
    """한 번마다 `rest`초를 쉬고 시킨다. 한 가지는 `limit`번까지만 시킨다."""

    rest: float
    limit: int

    def wait(self) -> None:
        if self.rest:
            time.sleep(self.rest)

    def time_each[Question](
        self,
        function: Callable[[Question], object],
        questions: Sequence[Question],
    ) -> list[float]:
        """걸린 ms. 쉰 시간은 들어 있지 않다."""
        values = []
        for question in questions[: self.limit]:
            self.wait()
            values.append(time_call(function, question)[0])
        return values


# 쉬지 않고 이어서 시킨다. 일 자체가 얼마나 걸리는지 알 수 있다.
BUSY = Pace(rest=0, limit=2_000)
# 서버는 다음 일이 올 때까지 쉰다. 그동안 CPU는 느려지고 캐시는 식는다.
RESTED = Pace(rest=0.02, limit=100)


def time_call[Result](
    function: Callable[..., Result], *arguments: object
) -> tuple[float, Result]:
    """걸린 시간(ms)과 답."""
    started_at = time.perf_counter_ns()
    result = function(*arguments)
    return (time.perf_counter_ns() - started_at) / 1e6, result


def format_table(timings: Sequence[Timing]) -> list[str]:
    """목표마다 묶은 표."""
    lines = [_format_row("잰 것 (ms)", *_TITLES)]
    for target, members in _group_by_target(timings).items():
        limit = "" if target.limit is None else f": 목표 {target.limit:g}ms"
        lines += ["", f"[{target.name}{limit}]"]
        lines += [_format_timing(timing) for timing in members]
    return lines


def list_verdicts(timings: Sequence[Timing]) -> list[str]:
    """목표마다 한 문장. 딸린 것이 모두 안쪽이어야 이룬 것이다."""
    return [
        _create_verdict(target, members)
        for target, members in _group_by_target(timings).items()
        if target.limit is not None
    ]


def format_value(value: float) -> str:
    return f"{value:,.0f}" if value >= 100 else f"{value:.2f}"


def pad_text(text: str, width: int, is_right: bool = False) -> str:
    """한글은 두 칸을 차지한다."""
    used = sum(
        2 if unicodedata.east_asian_width(letter) in "WF" else 1
        for letter in text
    )
    room = " " * max(0, width - used)
    return room + text if is_right else text + room


def describe_machine() -> str:
    return (
        f"{platform.system()} {platform.machine()} {os.cpu_count()}코어, "
        f"파이썬 {platform.python_version()}, numpy {np.__version__}"
    )


def describe_load() -> str:
    """다른 일이 많으면 느리게 나온다."""
    loads = " ".join(f"{load:.1f}" for load in os.getloadavg())
    return f"부하(1분, 5분, 15분) {loads}"


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_TITLES = ("가운데", "p95", "p99", "가장 느림", "횟수", "목표 안")
_NAME_WIDTH = 46
_VALUE_WIDTH = 10


def _group_by_target(
    timings: Sequence[Timing],
) -> dict[Target, list[Timing]]:
    groups: dict[Target, list[Timing]] = {}
    for timing in timings:
        groups.setdefault(timing.target, []).append(timing)
    return groups


def _format_timing(timing: Timing) -> str:
    quantiles = np.quantile(timing.values, (0.5, 0.95, 0.99, 1.0))
    answer = "예" if timing.is_within else "아니오"
    return _format_row(
        f"  {timing.name}",
        *(format_value(value) for value in quantiles),
        f"{len(timing.values):,}",
        "" if timing.target.limit is None else answer,
    )


def _format_row(name: str, *values: str) -> str:
    cells = [pad_text(value, _VALUE_WIDTH, is_right=True) for value in values]
    return pad_text(name, _NAME_WIDTH) + "".join(cells)


def _create_verdict(target: Target, timings: Sequence[Timing]) -> str:
    outside = [timing for timing in timings if not timing.is_within]
    slowest = max(timings, key=lambda timing: timing.slow)
    result = (
        f"{len(timings)}가지 가운데 {len(outside)}가지가 넘는다"
        if outside
        else "모두 안쪽이다"
    )
    return (
        f"{target.name} {target.limit:g}ms: {result}. 가장 느린 것은 "
        f"'{slowest.name}'이고 p99가 {format_value(slowest.slow)}ms다"
    )
