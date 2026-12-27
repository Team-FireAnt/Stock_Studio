import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fake_collector  # noqa: E402
from clickhouse_connect.driver.exceptions import OperationalError  # noqa: E402

from app.config import ROOT, Settings  # noqa: E402
from app.db import Database  # noqa: E402

NO_DATABASE = "테스트용 ClickHouse 가 꺼져 있어 건너뜀. tests/docker-compose.yml 의 첫머리에 적힌 대로 켠 뒤 다시 돌린다"
NO_FILES = "sample_data 폴더에 1분봉 파일이 없어 건너뜀. README.md 의 '켜기'대로 넣은 뒤 다시 돌린다"


def need_files() -> None:
    """시세 파일은 저장소에 없다. 아직 받지 못한 사람도 나머지 테스트는 돌릴 수 있게 한다."""
    if not any((ROOT.parent / "sample_data").glob("*candles*.jsonl")):
        pytest.skip(NO_FILES, allow_module_level=True)


def collector_settings(database: str, data_dir: Path) -> Settings:
    """테스트용 컨테이너만 가리키는 설정. 테스트가 .env 의 수집 DB 에 닿지 않게 직접 적는다."""
    return Settings(mode="collector", sample_dir=data_dir, ch_host=fake_collector.HOST, ch_port=fake_collector.PORT,
                    ch_user=fake_collector.USER, ch_password=fake_collector.PASSWORD, ch_database=database, ch_secure=False,
                    port=8100, data_dir=data_dir, anthropic_api_key="", anthropic_model="", slack_webhook_url="")


@pytest.fixture(scope="module")
def scratch_db(request, tmp_path_factory):
    """이 테스트 파일만 쓰는 빈 DB. (쓰기용 접속, 서버가 쓰는 읽기 전용 접속)을 주고 끝나면 지운다."""
    name = f"stock_test_{request.module.__name__.removeprefix('test_')}"
    try:
        writer = fake_collector.connect(name)
    except OperationalError:
        pytest.skip(NO_DATABASE)
    fake_collector.prepare(writer)  # 지난번에 도중에 멈췄으면 남아 있는 것이 있다
    db = Database(collector_settings(name, tmp_path_factory.mktemp("data")))
    yield writer, db
    db.close()
    writer.command(f"DROP DATABASE {name}")
    writer.close()
