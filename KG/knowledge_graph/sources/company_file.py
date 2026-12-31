"""상장사 목록을 사람이 적은 파일에서 읽는다.

목록을 어디서 받을지 정해지기 전까지 쓴다. 새로 상장했거나 이름을 바꾼 회사만
적어도 된다.
"""

from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from knowledge_graph.people_files import read_people_file
from knowledge_graph.reading.answer_shapes import StrictShape
from knowledge_graph.source_rows import ListedCompany

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def read_company_file(path: Path) -> list[ListedCompany]:
    """code, name, name_en, market이 적힌 JSON 목록. name_en은 빼도 된다."""
    lines = read_people_file(path, _COMPANIES, "a list of listed companies")
    return [
        ListedCompany(line.code, line.name, line.name_en, line.market)
        for line in lines
    ]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


class _CompanyLine(StrictShape):
    code: Annotated[str, Field(pattern=r"^[0-9A-Z]{6}$")]
    name: Annotated[str, Field(min_length=1)]
    name_en: str | None = None
    market: Literal["KOSPI", "KOSDAQ"]


_COMPANIES = TypeAdapter(list[_CompanyLine])
