"""시세 프로그램의 숫자와 주소. 코드에 숫자를 흩어 두지 않고 여기서 환경 변수로 바꾼다.

이름은 `MARKET_` + 칸 이름의 대문자다. 예: MARKET_BATCH_SECONDS=0.1
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, fields
from pathlib import Path

from shared import settings

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


@dataclass(frozen=True)
class Config:
    # --- 어디에 붙나 ---
    source: str = ""  # sample | live
    clickhouse_host: str = ""
    clickhouse_port: int = 0
    clickhouse_user: str = field(default="", repr=False)
    clickhouse_password: str = field(default="", repr=False)
    clickhouse_db: str = ""
    redis_url: str = field(default="", repr=False)
    ls_rest_url: str = ""
    ls_ws_url: str = ""
    ls_keys: str = ""  # 키 이름을 쉼표로. 값은 {이름}_LS_app_key, {이름}_LS_app_secret에 둔다
    graph_server_url: str = ""
    var: Path = settings.VAR

    # --- 큐(명세 1번) ---
    queue_prefix: str = ""  # 시험할 때만 쓴다
    send_seconds: float = 0.05
    queue_keep_seconds: int = 7_200
    queue_max_entries: int = 15_000_000
    memory_ticks: int = 200_000  # Redis가 받지 못할 때 메모리에 두는 수. 넘으면 파일에 적는다
    read_count: int = 1_000  # 한 번에 읽는 수. Redis가 요청을 하나씩 처리해서 크게 읽지 않는다

    # --- DB 저장(명세 2번) ---
    trade_store: str = "queue"  # queue: db_writer가 저장 | collector: 수집기가 바로 저장
    store_seconds: float = 1.0
    store_alert_seconds: float = 300.0
    store_memory: int = 200_000  # DB가 받지 못할 때 읽어 둔 채로 기다리는 수
    table_seconds: float = 1.0  # 호가, VI, 지수를 모아 넣는 간격
    table_memory: int = 2_000_000
    evening_at: str = "20:05"  # 저녁 채우기를 시작하는 때
    evening_until: str = "23:30"  # 저녁 채우기가 이때까지 안 끝나면 1분봉 저장은 기다리지 않는다
    minute_chunk: int = 100  # 1분봉을 만들 때 한 번에 읽는 종목 수
    first_tick_day: str = "2026-12-28"  # 이날부터 체결로 1분봉을 만든다. 그 앞은 LS가 준 봉을 old_bars가 옮긴다(명세 2번)

    # --- LS(지금-규칙 1번, 4번) ---
    sessions_per_key: int = 3
    registrations_per_session: int = 200
    registrations_per_second: float = 40.0
    ping_seconds: float = 20.0
    reconnect_max_seconds: float = 60.0
    reconnect_stable_seconds: float = 60.0
    allocation_file: str = ""  # 어느 키가 어느 종목을 맡는지 적은 파일. 비우면 순서대로 나눈다
    query_seconds: float = 1.1  # 키 하나의 조회 간격

    # --- 빠진 체결 채우기(명세 7번) ---
    fill: str = "on"  # on | off
    gap_wait_seconds: float = 1.0
    fill_reject_rest_seconds: float = 60.0
    fill_reject_limit: int = 3
    fill_pause_lag_seconds: float = 1.0
    fill_max_pages: int = 2_000  # 이보다 크게 빠졌으면 저녁으로 미룬다
    focus_seconds: float = 10.0  # ticks:focus에 적힌 지 이만큼 지나면 보지 않는 것으로 본다

    # --- 시세 서버(명세 3번, 4번, 9번) ---
    server_host: str = "127.0.0.1"
    server_port: int = 18_100
    batch_seconds: float = 0.2
    quote_seconds: float = 1.0
    alive_seconds: float = 1.0
    bar_wait_seconds: float = 2.0
    batch_max_ticks: int = 300  # 한 묶음이 이보다 많으면 snapshot으로 바꾼다
    slow_max_ticks: int = 1_000  # 느린 화면에 이보다 밀리면 버리고 snapshot을 보낸다
    slow_close_seconds: float = 30.0  # 이만큼 한 글자도 못 보내면 끊는다
    catch_up_seconds: float = 10.0
    recent_ticks: int = 100
    recent_seconds: float = 20.0  # DB에 아직 없을 수 있는 체결을 메모리에 두는 시간
    restart_overlap_seconds: int = 600
    book_poll_seconds: float = 0.2
    index_poll_seconds: float = 1.0
    graph_timeout_seconds: float = 2.0
    themes_seconds: float = 30.0
    history_threads: int = 1  # 지난 시세를 읽을 때 ClickHouse가 쓰는 CPU
    usual_days: int = 20  # 평소 거래량을 재는 거래일 수
    max_connections: int = 500
    max_connections_per_person: int = 10
    max_tick_codes: int = 20
    max_quote_codes: int = 200
    max_book_codes: int = 20
    ws_compress: int = 0

    # --- 감시(명세 6번) ---
    watch: str = "queue,storage,trades,storing,minute_bars,market_server,app_server,graph_server"  # 서버가 둘이면 서로의 것만 적는다
    watch_seconds: float = 60.0
    silence_seconds: float = 60.0  # 체결이 이만큼 없으면 멈춘 것으로 본다

    @property
    def is_sample(self) -> bool:
        return self.source == "sample"

    @property
    def is_local(self) -> bool:
        """저장소가 모두 이 컴퓨터에 있는지. 지우거나 표를 바꾸는 일은 이때만 한다."""
        redis_host = self.redis_url.split("//")[-1].split("@")[-1].split("/")[0].rsplit(":", 1)[0]
        return self.clickhouse_host in LOCAL_HOSTS and redis_host in LOCAL_HOSTS

    @property
    def trade_stream(self) -> str:
        return f"{self.queue_prefix}ticks:trade"

    @property
    def fill_stream(self) -> str:
        return f"{self.queue_prefix}ticks:fill"

    @property
    def focus_key(self) -> str:
        return f"{self.queue_prefix}ticks:focus"

    @property
    def spool(self) -> Path:
        return self.var / "spool" / self.clickhouse_db

    @property
    def bars(self) -> Path:
        return self.var / "bars"


def load(**changes: object) -> Config:
    """환경 변수를 읽는다. changes로 준 값이 이긴다(시험할 때 쓴다)."""
    values: dict[str, object] = {
        "source": settings.required("MARKET_SOURCE"),
        "clickhouse_host": settings.required("CLICKHOUSE_HOST"),
        "clickhouse_port": int(settings.required("CLICKHOUSE_PORT")),
        "clickhouse_user": settings.required("CLICKHOUSE_USER"),
        "clickhouse_password": settings.optional("CLICKHOUSE_PASSWORD"),
        "clickhouse_db": settings.required("CLICKHOUSE_DB"),
        "redis_url": settings.required("REDIS_URL"),
        "ls_rest_url": settings.optional("LS_REST_URL"),
        "ls_ws_url": settings.optional("LS_WS_URL"),
        "ls_keys": settings.optional("LS_KEYS"),
        "graph_server_url": settings.optional("GRAPH_SERVER_URL"),
    }
    for item in fields(Config):
        written = os.environ.get(f"MARKET_{item.name.upper()}")
        if written is None or item.name in values:
            continue
        kind = type(item.default)
        values[item.name] = kind(written)
    values.update(changes)
    return Config(**values)  # type: ignore[arg-type]
