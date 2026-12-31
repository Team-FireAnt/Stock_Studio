"""지금 시각. 모든 프로그램은 여기의 now()만 쓴다.

`Backend/shared/clock.py`와 같은 약속이다. 장이 쉬는 날에도 시험 자료로
장중을 흉내 내려고 CLOCK_OFFSET_SECONDS를 더한다. 운영에서는 0이다.
"""

import os
import time

from knowledge_graph.moments import convert_seconds


def now() -> int:
    """지금(마이크로초)."""
    offset = float(os.environ.get("CLOCK_OFFSET_SECONDS") or 0)
    return convert_seconds(time.time() + offset)
