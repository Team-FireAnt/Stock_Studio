"""수집기의 ClickHouse에서 공시와 회사를 바로 읽는다. 쓰지 않는다. (검증 31, 35)"""

from collections.abc import Iterator
from datetime import date
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from knowledge_graph.supply.company_lookup import Company
from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.input_files import (
    DisclosureFile,
    parse_companies,
    parse_disclosures,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class ClickHouse:
    """묻거나 읽지 못하면 SupplyError. 비밀번호는 에러에 적지 않는다."""

    def __init__(self, url: str, user: str, password: str) -> None:
        self._url = url
        self._headers = {
            "X-ClickHouse-User": user, "X-ClickHouse-Key": password
        }

    def read_disclosures(self, since: date) -> DisclosureFile:
        """그날부터 접수된 공시. KIND 시각은 없다."""
        return parse_disclosures(self._read("disclosures", since), {})

    def read_companies(self) -> list[Company]:
        return parse_companies(self._read("companies", date(1970, 1, 1)))

    def _read(self, name: str, since: date) -> Iterator[tuple[str, str]]:
        options = {**_OPTIONS, "param_since": since.isoformat()}
        request = Request(
            f"{self._url}/?{urlencode(options)}",
            data=Path(__file__).with_name(f"{name}.sql").read_bytes(),
            headers=self._headers,
        )
        lines = _send(request).splitlines()
        for number, line in enumerate(lines, start=1):
            yield f"clickhouse {name}:{number}", line


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_TIMEOUT_SECONDS = 60

# 수집기가 쓰는 서버라 조금만 쓴다. wait_end_of_query가 없으면 읽다가 실패해도
# 앞부분만 온 것을 모른다.
_OPTIONS = {
    "max_threads": 1,
    "max_memory_usage": 500_000_000,
    "wait_end_of_query": 1,
}


def _send(request: Request) -> str:
    try:
        with urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
            return response.read().decode("utf-8")
    except HTTPError as error:
        detail = error.read(300).decode("utf-8", "replace")
        raise SupplyError(f"clickhouse: {error.code} {detail}") from error
    except (OSError, HTTPException) as error:
        raise SupplyError(f"clickhouse: {error!r}") from error
