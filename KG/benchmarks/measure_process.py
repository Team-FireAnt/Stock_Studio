"""서버 프로그램 하나가 차지하는 메모리 (검증 20).

`measure_loading.py`가 따로 띄운다. 적어 둔 줄을 읽어 올린 뒤에 잰 바이트를
JSON 한 줄로 찍는다.
"""

import gc
import json
import os
import pickle
import resource
import subprocess
import sys
from pathlib import Path

# 쓰지는 않지만, 서버를 켜면 함께 올라오는 꾸러미의 자리까지 센다
import knowledge_graph.api.http_app
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.live_view import LiveView

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def main() -> None:
    empty = _read_used()
    with Path(sys.argv[1]).open("rb") as file:
        rows, at = pickle.load(file)
    graph = Graph()
    graph.load(rows)
    # 서버도 올리고 나면 읽은 줄을 버린다
    del rows
    # 서버가 붙들고 있는 것이라, 쓰지 않아도 이름을 두어 남긴다
    view = LiveView(graph, at)
    gc.collect()
    found = {"empty": empty, "loaded": _read_used(), "peak": _read_peak()}
    print(json.dumps(found))


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _read_used() -> int:
    """이 프로그램이 지금 쓰는 실제 메모리(RSS)."""
    command = ["ps", "-o", "rss=", "-p", str(os.getpid())]
    return int(subprocess.check_output(command)) * 1024


def _read_peak() -> int:
    """지금까지 가장 많이 쓴 때. 맥은 바이트, 리눅스는 KB로 준다."""
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


if __name__ == "__main__":
    main()
