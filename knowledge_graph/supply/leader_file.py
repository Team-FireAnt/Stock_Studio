"""언어 팀의 VM이 읽는 파일을 쓴다. (검증 10)

칸의 이름과 뜻은 언어 팀과 정한 것이다. 혼자 바꾸지 않는다.
"""

import json
from collections.abc import Iterable
from pathlib import Path

from knowledge_graph.supply.supplier_timeline import SupplierSnapshot
from knowledge_graph.supply.text_file import replace_lines

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def write_leader_file(
    path: Path, snapshots: Iterable[SupplierSnapshot]
) -> None:
    replace_lines(path, (_format_snapshot(item) for item in snapshots))


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _format_snapshot(snapshot: SupplierSnapshot) -> str:
    # None은 "아직 모름"이다. "없음"인 빈 목록과 다르다.
    return json.dumps({
        "leader": snapshot.leader,
        "known_at": int(snapshot.known_at.timestamp()),
        "suppliers": list(snapshot.suppliers),
        "competitors": None,
        "theme_peers": None,
        "co_movers": None,
        "holdings": None,
    })
