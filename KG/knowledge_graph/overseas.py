"""해외 회사 명단과 해외용 검색어 (검증 29).

명단은 코드 밖의 파일에 있다. 사람이 보고 더하고 AI가 더하지 않는다.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from knowledge_graph.settings import DATA_FOLDER

OVERSEAS_FILE = DATA_FOLDER / "overseas.json"


@dataclass(frozen=True)
class OverseasCompany:
    name: str
    other_names: tuple[str, ...]
    country: str


def read_overseas_companies(
    path: Path = OVERSEAS_FILE,
) -> Sequence[OverseasCompany]:
    listed = json.loads(path.read_text(encoding="utf-8"))["companies"]
    return tuple(
        OverseasCompany(
            name=company["name"],
            other_names=tuple(company["other_names"]),
            country=company["country"],
        )
        for company in listed
    )


def read_overseas_keywords(path: Path = OVERSEAS_FILE) -> tuple[str, ...]:
    """해외 회사의 이름과 세상일의 낱말."""
    listed = json.loads(path.read_text(encoding="utf-8"))
    names = [company["name"] for company in listed["companies"]]
    return (*names, *listed["world_keywords"])
