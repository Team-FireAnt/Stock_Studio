"""설정. demo/.env 만 읽는다.

셸에 떠 있는 환경 변수는 보지 않는다. 다른 일로 넣어 둔 API 키를 허락 없이 쓰지 않기 위해서다.
시험할 때만 DEMO_ 로 시작하는 환경 변수로 덮어쓴다(예: DEMO_DATA_DIR=/tmp/demo DEMO_PORT=8101).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]  # demo/
YES, NO = ("1", "true", "yes", "on"), ("0", "false", "no", "off")


@dataclass(frozen=True)
class Settings:
    mode: str  # "collector" 수집기의 DB, "sample" sample_data 폴더의 1분봉 파일
    sample_dir: Path
    ch_host: str
    ch_port: int
    ch_user: str
    ch_password: str
    ch_database: str
    ch_secure: bool
    port: int
    data_dir: Path  # 전략, 주문, 설정이 담긴 SQLite 가 놓이는 곳. 두 모드가 섞이지 않게 나눈다
    anthropic_api_key: str
    anthropic_model: str
    slack_webhook_url: str

    @property
    def is_sample(self) -> bool:
        return self.mode == "sample"


def _switch(name: str, text: str) -> bool:
    """켜고 끄는 값. 수집기의 .env 를 그대로 옮겨 적을 수 있게 같은 낱말을 받는다. 모르는 낱말을 "끔"으로 보면 비밀번호가
    암호 없이 나갈 수 있어서 서버를 켜지 않는다."""
    word = text.strip().lower()
    if word not in YES + NO:
        raise SystemExit(f"demo/.env 의 {name} 값을 알 수 없습니다: {text}. 켜려면 1, 끄려면 0 을 적어 주세요.")
    return word in YES


def _port(name: str, text: str) -> int:
    """포트 번호. 잘못 적었으면 파이썬의 긴 오류 대신, 어느 값이 틀렸는지 한 문장으로 알리고 끝낸다."""
    try:
        port = int(text)
    except ValueError:
        raise SystemExit(f"demo/.env 의 {name} 값은 숫자여야 합니다: {text}") from None
    if not 1 <= port <= 65_535:
        raise SystemExit(f"demo/.env 의 {name} 값은 1부터 65535 사이여야 합니다: {text}")
    return port


def load() -> Settings:
    env = {k: v or "" for k, v in dotenv_values(ROOT / ".env").items()}

    def get(name: str, default: str = "") -> str:
        return os.environ.get(f"DEMO_{name}") or env.get(name) or default

    host = get("CLICKHOUSE_HOST")
    mode = "collector" if host else "sample"
    return Settings(
        mode=mode, sample_dir=Path(get("SAMPLE_DATA", str(ROOT.parent / "sample_data"))),
        ch_host=host, ch_port=_port("CLICKHOUSE_PORT", get("CLICKHOUSE_PORT", "8123")),
        ch_user=get("CLICKHOUSE_USER", "default"), ch_password=get("CLICKHOUSE_PASSWORD"),
        ch_database=get("CLICKHOUSE_DATABASE", "stock"),
        ch_secure=_switch("CLICKHOUSE_SECURE", get("CLICKHOUSE_SECURE", "0")), port=_port("PORT", get("PORT", "8100")),
        data_dir=Path(get("DATA_DIR", str(ROOT / "data" / mode))),
        anthropic_api_key=get("ANTHROPIC_API_KEY"), anthropic_model=get("ANTHROPIC_MODEL", "claude-opus-5-6"),
        slack_webhook_url=get("SLACK_WEBHOOK_URL"),
    )
