"""환경 변수. 저장소 맨 위의 .env를 읽되, 이미 있는 환경 변수가 이긴다.

주소와 비밀번호는 코드에 적지 않는다. 이름은 `.env.example`에 있다.
"""

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from knowledge_graph.errors import GraphError

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parents[2]
SQL_FOLDER = ROOT / "DB" / "postgres" / "kg"
DATA_FOLDER = ROOT / "KG" / "data"
# 정답지처럼 공개 저장소에 올리지 않는 것. `.gitignore`에 있다.
VAR_FOLDER = ROOT / "KG" / "var"
# 시험 자료와 쉬는 날은 시세 쪽과 같은 파일을 읽는다. 여기서 고치지 않는다.
SAMPLE_FILE = ROOT / "Backend" / "shared" / "sample_companies.json"
HOLIDAY_FILE = ROOT / "Backend" / "shared" / "holidays.json"


@dataclass(frozen=True)
class ClickhouseSettings:
    host: str
    port: int
    user: str
    password: str
    database: str


@dataclass(frozen=True)
class ServerAddress:
    host: str
    port: int


def load_environment(path: Path = ROOT / ".env") -> None:
    """파일이 없으면 아무 일도 하지 않는다. 운영에서는 환경 변수로만 준다."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        name, separator, value = line.strip().partition("=")
        if separator and not name.startswith("#"):
            os.environ.setdefault(name.strip(), value.strip())


def read_database_url() -> str:
    return _read_required("KG_DATABASE_URL")


def read_claude_key() -> str | None:
    """없으면 None이고, 그때는 기사를 읽지 않는다."""
    return os.environ.get("ANTHROPIC_API_KEY") or None


def read_collector_names() -> list[str]:
    """켤 수집기. 쉼표로 나눠 적고, 비어 있으면 아무것도 켜지 않는다."""
    names = os.environ.get("KG_COLLECTORS", "").split(",")
    return [name.strip() for name in names if name.strip()]


def read_clickhouse_settings() -> ClickhouseSettings:
    return ClickhouseSettings(
        host=_read_required("CLICKHOUSE_HOST"),
        port=int(_read_required("CLICKHOUSE_PORT")),
        user=_read_required("CLICKHOUSE_USER"),
        password=_read_required("CLICKHOUSE_PASSWORD"),
        database=_read_required("CLICKHOUSE_DB"),
    )


def read_http_address() -> ServerAddress:
    """화면과 다른 서버가 부르는 주소."""
    return _parse_address("GRAPH_SERVER_URL", "http://127.0.0.1:18300")


def read_line_address() -> ServerAddress:
    """Alchemy VM이 한 줄씩 묻는 주소."""
    return _parse_address("GRAPH_VM_ADDRESS", "127.0.0.1:18301")


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _read_required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise GraphError(
            f"environment: expected {name} but it is empty. "
            "copy .env.example to .env and fill it in"
        )
    return value


def _parse_address(name: str, default: str) -> ServerAddress:
    text = os.environ.get(name) or default
    parts = urlsplit(text if "//" in text else f"//{text}")
    if parts.hostname is None or parts.port is None:
        raise GraphError(f"environment: expected {name} as host:port")
    return ServerAddress(parts.hostname, parts.port)
