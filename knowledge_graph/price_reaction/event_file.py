"""공시마다 한 줄을 파일로 저장한다. 조건을 더할 때 이 줄을 나눠 센다."""

from collections.abc import Iterable
from pathlib import Path

from knowledge_graph.price_reaction.event_builder import Event

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 모르는 값은 0과 헷갈리지 않게 글자로 적는다.
UNKNOWN = "모름"

COLUMNS = (
    "stock_code", "role", "disclosure_ids", "start_day", "end_day",
    "start_close", "end_close", "stock_return", "index_return", "excess",
    "usual_low", "usual_high", "usual_days", "size",
    "sales_ratio", "period_days", "past_count", "past_excess",
    "usual_value", "disclosed_time",
)


def write_events(events: Iterable[Event], path: Path) -> None:
    """다 쓴 뒤에 이름을 바꾼다. 도중에 멈춰도 옛 파일이 남는다."""
    temporary = path.with_name(f"{path.name}.tmp")
    lines = ["\t".join(COLUMNS), *map(_format_event, events)]
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temporary.replace(path)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _format_event(event: Event) -> str:
    usual, features = event.usual, event.features
    limits = (
        (None, None, None) if usual is None
        else (usual.low, usual.high, usual.day_count)
    )
    values = (
        event.stock_code, event.role.value, ",".join(event.disclosure_ids),
        event.start_day, event.end_day, event.start_close, event.end_close,
        event.move.stock_return, event.move.index_return, event.move.excess,
        *limits, event.size.value,
        features.contract.sales_ratio, features.contract.period_days,
        features.past_count, features.past_excess, features.usual_value,
        features.contract.disclosed_time,
    )
    return "\t".join(map(_format_value, values))


def _format_value(value: object) -> str:
    if value is None:
        return UNKNOWN
    return f"{value:.6g}" if isinstance(value, float) and (
        abs(value) < 1
    ) else str(value)
