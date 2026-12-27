"""설정, SQLite, WebSocket 허브, 전략 저장."""
import asyncio
import json
import math
import re
import socket
import sqlite3
from dataclasses import replace
from types import SimpleNamespace

import pytest
from conftest import collector_settings

from app import config, db
from app.hub import MAX_QUEUE, Hub
from app.market import rules
from app.saved import Saved
from app.strategies import Changed, StrategyBook, declared_name, examples, renamed


# ---- 설정 ----


@pytest.fixture
def env_file(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    for name in ("PORT", "DATA_DIR", "SAMPLE_DATA", "CLICKHOUSE_HOST", "CLICKHOUSE_PORT"):
        monkeypatch.delenv(f"DEMO_{name}", raising=False)
    return tmp_path / ".env"


def test_without_env_file_reads_the_files_only(env_file, monkeypatch):
    monkeypatch.setenv("CLICKHOUSE_HOST", "db.example.com")  # 셸에 다른 일로 떠 있는 값은 쓰지 않는다
    monkeypatch.setenv("ANTHROPIC_API_KEY", "someone-elses-key")
    settings = config.load()
    assert (settings.is_sample, settings.ch_host, settings.anthropic_api_key) == (True, "", "")
    assert settings.sample_dir == env_file.parent.parent / "sample_data"  # demo 와 나란히 있는 폴더


def test_env_file_switches_to_collector_database(env_file):
    env_file.write_text("CLICKHOUSE_HOST=db.example.com\nCLICKHOUSE_PASSWORD=pw\nCLICKHOUSE_SECURE=1\nPORT=\n")
    settings = config.load()
    assert (settings.mode, settings.ch_host, settings.ch_password, settings.ch_secure) == (
        "collector", "db.example.com", "pw", True)
    assert (settings.ch_database, settings.port) == ("stock", 8100)
    assert settings.data_dir.name == "collector"  # 파일의 시세로 만든 주문과 섞이지 않는다


def test_any_real_port_number_is_fine(env_file):
    env_file.write_text("PORT=1\nCLICKHOUSE_PORT=65535\n")
    settings = config.load()
    assert (settings.port, settings.ch_port) == (1, 65_535)


@pytest.mark.parametrize("written, told", [
    ("PORT=abc", "demo/.env 의 PORT 값은 숫자여야 합니다: abc"),
    ("PORT=0", "demo/.env 의 PORT 값은 1부터 65535 사이여야 합니다: 0"),
    ("PORT=65536", "demo/.env 의 PORT 값은 1부터 65535 사이여야 합니다: 65536"),
    ("CLICKHOUSE_HOST=db.example.com\nCLICKHOUSE_PORT=http", "demo/.env 의 CLICKHOUSE_PORT 값은 숫자여야 합니다: http"),
])
def test_a_wrong_port_is_told_in_one_sentence(env_file, written, told):
    """어느 값이 틀렸는지만 말한다. 함께 적혀 있는 비밀번호와 API 키는 말하지 않는다."""
    env_file.write_text(f"CLICKHOUSE_PASSWORD=pw\nANTHROPIC_API_KEY=my-key\n{written}\n", encoding="utf-8")
    with pytest.raises(SystemExit) as stopped:
        config.load()
    assert stopped.value.code == told


# ---- 시세 DB 를 얼마나 기다리는지 ----


def test_only_long_work_waits_a_minute_for_the_database(monkeypatch):
    """화면이 기다리는 조회는 8초, 오래 걸리는 일이라고 적은 조회는 60초. 여러 스레드로 나눠 읽어도 같다."""
    def connect(_settings, *, seconds, wait):
        answer = SimpleNamespace(column_names=["wait"], result_rows=[[wait]])
        return SimpleNamespace(query=lambda *_, **__: answer, close=lambda: None)

    monkeypatch.setattr(db, "_connect", connect)
    database = db.Database(SimpleNamespace(ch_database="any"))

    def ask(_=None) -> int:
        return database.rows("SELECT 1")[0]["wait"]

    assert ask() == 8 and db.side_by_side(ask, range(3), workers=2) == [8, 8, 8]
    with db.patient():
        assert ask() == 60 and db.side_by_side(ask, range(3), workers=2) == [60, 60, 60]
    assert ask() == 8
    database.close()


def test_a_database_that_is_down_is_told_only_in_our_words(tmp_path, caplog):
    """라이브러리도 실패할 때마다 영어로 한 줄을 적는다. 모의투자는 1초에 두 번 물으므로 서버를 켠 창이 그 말로 가득 찬다."""
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]  # 닫은 뒤에는 아무도 듣지 않는다
    problem = db.connection_problem(replace(collector_settings("any", tmp_path), ch_port=port))
    assert f"127.0.0.1:{port}" in problem and caplog.records == []


# ---- SQLite ----


class Disk:
    """남은 자리(room)가 정해진 디스크 위의 SQLite. 쓴 것을 확정할 때마다 하나씩 줄고, 다 쓰면 진짜처럼 그 순간에 실패한다."""

    def __init__(self, saved: Saved):
        self.room: float = math.inf
        self._db, saved._db = saved._db, self

    def __getattr__(self, name: str):
        return getattr(self._db, name)

    def execute(self, sql: str, params=()):
        if sql == "COMMIT" or sql.startswith(("INSERT", "UPDATE", "DELETE")) and not self._db.in_transaction:
            if self.room < 1:
                raise sqlite3.OperationalError("database or disk is full")
            self.room -= 1
        return self._db.execute(sql, params)


def test_together_rolls_back_everything_when_one_write_fails():
    saved = Saved(":memory:")
    saved.init("CREATE TABLE t (id INTEGER PRIMARY KEY)")
    with pytest.raises(Exception, match="UNIQUE"), saved.together():
        saved.run("INSERT INTO t VALUES (1)")
        saved.run("INSERT INTO t VALUES (1)")
    assert saved.rows("SELECT * FROM t") == []


def test_a_full_disk_does_not_spoil_the_next_save():
    """COMMIT 이 실패했을 때 묶음을 닫지 않으면, 자리가 생긴 뒤에도 아무것도 저장하지 못한다."""
    saved = Saved(":memory:")
    disk = Disk(saved)
    disk.room = 0
    with pytest.raises(sqlite3.OperationalError, match="full"), saved.together():
        saved.put("a", 1)
    disk.room = math.inf
    with saved.together():
        saved.put("b", 2)
    assert (saved.get("a"), saved.get("b")) == (None, 2)


@pytest.mark.parametrize("error", [sqlite3.OperationalError("database or disk is full"), ValueError("시험용 오류")])
def test_the_first_error_is_told_even_when_sqlite_already_rolled_back(error):
    saved = Saved(":memory:")
    with pytest.raises(type(error), match=str(error)), saved.together():
        saved._db.execute("ROLLBACK")  # 디스크가 가득 차면 SQLite 가 스스로 되돌리기도 한다
        raise error


# ---- 허브 ----


class FakeSocket:
    """받은 메시지를 모으는 WebSocket. sending 이 꺼져 있으면 느린 연결처럼 보내기에서 멈춘다."""

    def __init__(self):
        self.incoming: asyncio.Queue[str] = asyncio.Queue()
        self.sent: list[list[dict]] = []
        self.sending = asyncio.Event()
        self.sending.set()
        self.closed = None

    async def accept(self): ...

    async def receive_text(self):
        return await self.incoming.get()

    async def send_text(self, text):
        await self.sending.wait()
        self.sent.append(json.loads(text))

    async def close(self, code, reason=""):
        self.closed = code


def with_client(scenario):
    async def main():
        hub, socket = Hub(), FakeSocket()
        hub.attach()
        task = asyncio.create_task(hub.serve(socket))
        await scenario(hub, socket)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return hub

    return asyncio.run(main())


async def tell(socket, op, *channels):
    socket.incoming.put_nowait(json.dumps({"op": op, "ch": channels}))
    await asyncio.sleep(0.01)


def test_only_watched_channels_are_sent_and_counted():
    async def scenario(hub, socket):
        await tell(socket, "sub", "quote:000660", "book:042700")
        assert hub.wanted("quote:") == {"000660"} and hub.wanted("book:") == {"042700"}
        hub.publish("quote:000660", 1)
        hub.publish("quote:005930", 2)
        await asyncio.sleep(0.01)
        await tell(socket, "unsub", "quote:000660")
        hub.publish("quote:000660", 3)
        await asyncio.sleep(0.01)
        assert socket.sent == [[{"ch": "quote:000660", "d": 1}]]

    hub = with_client(scenario)
    assert hub.wanted("") == set() and hub.clients == 0


def test_slow_client_gets_every_trade_but_only_the_latest_quote():
    async def scenario(hub, socket):
        await tell(socket, "sub", "quote:000660", "trades:000660")
        socket.sending.clear()
        hub.publish("quote:000660", 0)
        await asyncio.sleep(0.01)  # 이 묶음을 보내다가 막힌다
        for i in range(1, 4):
            hub.publish("quote:000660", i)
            hub.publish("trades:000660", [i])
        socket.sending.set()
        await asyncio.sleep(0.01)
        assert [m["d"] for m in socket.sent[1]] == [[1], [2], [3], 3]

    with_client(scenario)


def test_second_viewer_gets_the_last_value_at_once():
    async def scenario(hub, socket):
        await tell(socket, "sub", "quote:000660", "trades:000660")
        hub.publish("quote:000660", 1)
        hub.publish("trades:000660", [1])
        await asyncio.sleep(0.01)
        late = FakeSocket()
        task = asyncio.create_task(hub.serve(late))
        await tell(late, "sub", "quote:000660", "trades:000660")
        assert late.sent == [[{"ch": "quote:000660", "d": 1}]]  # 지난 체결은 다시 보내지 않는다
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    with_client(scenario)


def test_value_of_an_unwatched_channel_is_forgotten():
    async def scenario(hub, socket):
        await tell(socket, "sub", "quote:000660")
        hub.publish("quote:000660", 1)
        await tell(socket, "unsub", "quote:000660")
        hub.publish("quote:000660", 2)
        await tell(socket, "sub", "quote:000660")
        assert socket.sent == [[{"ch": "quote:000660", "d": 1}]]

    with_client(scenario)


@pytest.mark.parametrize("message", [
    "[]", "1", '{"op":"sub"}', '{"op":"sub","ch":"quote:000660"}', '{"op":"what","ch":[]}'])
def test_strange_messages_are_ignored(message):
    async def scenario(hub, socket):
        socket.incoming.put_nowait(message)
        await tell(socket, "sub", "quote:000660")
        assert hub.wanted("quote:") == {"000660"}

    with_client(scenario)


def test_client_that_never_catches_up_is_disconnected():
    async def scenario(hub, socket):
        await tell(socket, "sub", "trades:000660")
        for i in range(MAX_QUEUE + 1):
            hub.publish("trades:000660", [i])
        await asyncio.sleep(0.01)
        assert socket.closed == 1013

    with_client(scenario)


# ---- 전략 저장 ----


def test_examples_are_added_once_and_stay_deleted():
    saved = Saved(":memory:")
    book = StrategyBook(saved)
    assert book.all()[0]["name"] == "하이닉스 따라 사기"
    for row in book.all():
        book.delete(row["id"])
    assert StrategyBook(saved).all() == []


def test_examples_say_what_they_show():
    found = examples()
    assert [(e["name"], e["about"]) for e in found] == [
        ("하이닉스 따라 사기", "두 종목"), ("하이닉스 공급사 따라 사기", "관계로 찾은 종목들"), ("거래량 급증 구간 표시", "차트만"),
        ("골든크로스 알림", "알림"), ("최고가를 넘으면 사기", "한 종목")]
    for e in found:
        assert declared_name(e["source"]) == e["name"] and not e["source"].startswith(f"// {e['about']}\n")
    assert [r["source"] for r in StrategyBook(Saved(":memory:")).all()] == [e["source"] for e in found]


def test_what_an_example_says_stays_true_after_an_edit():
    """"3%를 2%로"나 "한미반도체 말고 테크윙"은 주석과 이름을 고치지 않는다. 그래서 예제의 주석에는 숫자와 종목을 적지 않는다."""
    for e in examples():
        comments = re.findall(r"//([^\n]*)", e["source"])
        names = [text for text in re.findall(r'"([^"]*)"', e["source"]) if not re.fullmatch(r"\d\d:\d\d", text)]
        assert not [text for text in comments + names if re.search(r"\d", text)], e["name"]
        assert comments and not [text for text in comments if re.search("하이닉스|한미반도체", text)]


def test_number_of_a_deleted_strategy_is_never_used_again():
    book = StrategyBook(Saved(":memory:"))
    first = book.create("첫째", "a")
    book.delete(first["id"])
    assert book.create("둘째", "b")["id"] > first["id"]
    book.publish("글", "나", "", "a", 0)
    [post] = book.gallery()
    book._saved.run("DELETE FROM gallery")
    assert book.publish("글", "나", "", "a", 0)["id"] > post["id"]


def test_saving_over_a_change_made_elsewhere_is_refused():
    book = StrategyBook(Saved(":memory:"))
    row = book.create("가", 'strategy "가" // 1')
    changed = book.update(row["id"], source='strategy "나" // 2', base=row["source"])
    assert (changed["name"], changed["source"]) == ("나", 'strategy "나" // 2')
    with pytest.raises(Changed):
        book.update(row["id"], source='strategy "다" // 3', base=row["source"])
    assert book.get(row["id"]) == changed
    # 저장은 됐는데 답을 받지 못해서 다시 보낸 것은 부딪힌 것이 아니다
    assert book.update(row["id"], source=changed["source"], base=row["source"])["source"] == changed["source"]
    assert book.update(999, source="", base="") is None


def test_updating_keeps_the_name_in_the_code_and_the_list_the_same():
    book = StrategyBook(Saved(":memory:"))
    row = book.create("가", 'strategy "가" // 1')
    assert book.update(row["id"], name="나")["source"] == 'strategy "나" // 1'
    both = book.update(row["id"], name="다", source='strategy "라" // 2')
    assert (both["name"], both["source"]) == ("다", 'strategy "다" // 2')
    unnamed = book.update(row["id"], source="on bar_close(1m) { }")
    assert (unnamed["name"], unnamed["source"]) == ("다", "on bar_close(1m) { }")


def test_turning_the_clock_back_leaves_no_strategy_from_the_future(monkeypatch):
    monkeypatch.setattr(rules, "now", lambda: 1_000)
    book = StrategyBook(Saved(":memory:"))
    row = book.create("가", "a")
    book.publish("글", "나", "", "a", 0)
    book.not_after(400)
    assert (book.get(row["id"])["created"], book.get(row["id"])["updated"], book.gallery()[0]["created"]) == (
        400, 400, 400)


@pytest.mark.parametrize("source, name", [
    ('strategy "가 나"\non bar_close(1m) { }', "가 나"),
    ('// strategy "주석"\n  strategy "진짜"', "진짜"),
    (r'strategy "따옴표 \"안\""', '따옴표 "안"'),
    ("on bar_close(1m) { strategy = close }", ""),
])
def test_name_written_in_code(source, name):
    assert declared_name(source) == name


def test_renaming_changes_only_the_name_in_code():
    source = '// 메모: strategy "옛 이름"\nstrategy "옛 이름" // 설명\n'
    changed = renamed(source, r'새 "이름" \1')
    assert declared_name(changed) == r'새 "이름" \1'
    assert changed.startswith('// 메모: strategy "옛 이름"\n') and changed.endswith(" // 설명\n")
    assert renamed("on bar_close(1m) { }", "이름") == "on bar_close(1m) { }"
