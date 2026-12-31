"""환경 변수를 읽는다. 저장소 맨 위의 .env가 있으면 먼저 읽는다. 이미 있는 환경 변수가 이긴다."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "Backend"
VAR = Path(os.environ.get("STOCKSTUDIO_VAR") or BACKEND / "var")
SAMPLE_COMPANIES = BACKEND / "shared" / "sample_companies.json"


def load_env(path: Path = ROOT / ".env") -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        os.environ.setdefault(name.strip(), value.strip())


def required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"missing environment variable {name}. copy .env.example to .env and fill it in")
    return value


def optional(name: str, default: str = "") -> str:
    return os.environ.get(name) or default


load_env()
