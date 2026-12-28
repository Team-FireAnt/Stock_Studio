"""못 바꾼 이름을 많이 나온 순서로 파일에 남긴다."""

import csv
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from knowledge_graph.supply.counterparty import UnmatchedName


def count_unmatched_names(
    names: Iterable[UnmatchedName],
) -> list[tuple[UnmatchedName, int]]:
    """많이 나온 순서. 횟수가 같으면 이름 순서라 결과가 늘 같다."""
    counts = Counter(names)
    return sorted(
        counts.items(), key=lambda item: (-item[1], item[0].written_name)
    )


def write_unmatched_names(path: Path, names: Iterable[UnmatchedName]) -> None:
    # 엑셀에서 한글이 깨지지 않게 BOM을 붙인다.
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(("횟수", "이유", "공시에 적힌 이름"))
        for name, count in count_unmatched_names(names):
            writer.writerow((count, name.reason.value, name.written_name))
