"""언제 안 것으로 할지 정한다(명세 4절의 known_at 표) (검증 1)."""

from collections.abc import Callable

from knowledge_graph.building.workspace import Workspace
from knowledge_graph.clock import now
from knowledge_graph.moments import (
    DAY,
    convert_seconds,
    find_day,
    find_day_start,
)
from knowledge_graph.source_rows import Disclosure

# 저장하기 바로 앞에 부르면 그것을 안 시각을 돌려준다. 읽고 묻는 데 걸린
# 시간이 빠지지 않게, 시각을 미리 정하지 않고 부를 때 정한다.
type KnownClock = Callable[[], int]


def fix_known_at(moment: int) -> KnownClock:
    """나중에 받은 옛 자료는 정해 둔 시각에 안 것으로 한다."""
    return lambda: moment


def create_live_clock(workspace: Workspace) -> KnownClock:
    """저장이 끝나는 때를 미리 알 수 없어 조금 늦춰 적는다."""

    def find_known_at() -> int:
        moment = now()
        parameters = workspace.graph.parameters.find(moment)
        return moment + convert_seconds(parameters.save_margin_seconds)

    return find_known_at


def find_disclosure_moment(disclosure: Disclosure, delay: int) -> int:
    """나중에 받은 공시. 나온 시각을 모르면 다음 날 0시다."""
    if disclosure.is_time_known:
        return disclosure.published_at + delay
    return find_day_start(find_day(disclosure.published_at + DAY))
