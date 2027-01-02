"""공시, 뉴스, 테마를 서버 B에 있는 그래프 DB의 `원본`에 넣는다. 서버 A에서 돌린다(on_a.sh가 켠다).

    python graph_writer.py           계속
    python graph_writer.py --once    밀린 것을 모두 넣고 끝낸다

두 길로 넣고, 둘은 따로 돈다.
1. 내놓은 파일: 수집기가 ClickHouse와 따로 내놓은 파일(market_data/graph_outbox.py)을 넣고 지운다. ClickHouse가 멈춰도 들어간다.
   그래프 DB가 멈추면 파일이 쌓이고, 돌아오면 오래된 것부터 넣는다.
2. ClickHouse: 이미 모아 둔 지난 것을 처음에 모두 넣고, 그 뒤에는 1번에서 빠진 것을 찾아 넣는다.

여러 번 넣어도 한 줄이고, 먼저 들어 있던 줄은 고치지 않는다. 비어 있던 공시의 표(fields)만 채운다.
표의 모양과 뜻은 DB/postgres/kg/02-source-tables.sql과 KG의 collected_folder.py를 따른다.
"""

import html
import json
import logging
import os
import re
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import clickhouse_connect
import psycopg

log = logging.getLogger("graph_writer")

PLACE = Path(os.environ.get("GRAPH_PLACE", "/state/place.json"))  # 2번에서 어디까지 넣었는지. 지우면 처음부터 다시 본다
OUTBOXES = [Path(folder) for folder in os.environ.get("GRAPH_OUTBOXES", "/outbox").split(":")]
KST = timezone(timedelta(hours=9))
OUTBOX_SECONDS = 2
POLL_SECONDS = 60
RETRY_SECONDS = 30
LOOK_BACK_SECONDS = 600
LOOK_BACK = 2 * 86_400 * 1_000_000  # 저장에 실패했다가 늦게 들어온 것도 찾으려고 10분마다 이틀을 다시 본다
PAGE = 5_000
LIVE_SECONDS = 600  # 나온 지 이 안에 받았으면 나온 직후에 받은 것으로 본다. 네이버는 5분마다 묻는다
DART = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo="

# 모두 칸이 at(받은 때, 마이크로초), id로 시작하고 그 순서로 준다
DISCLOSURES = """
SELECT toUnixTimestamp64Micro(recv_ts) AS at, rcept_no AS id, stock_code, report_nm, toUnixTimestamp(toDateTime(rcept_dt, 'Asia/Seoul')) AS day, live
FROM dart_disclosures WHERE corp_cls IN ('Y', 'K') AND stock_code != ''
"""
CONTRACTS = """
SELECT toUnixTimestamp64Micro(recv_ts) AS at, rcept_no AS id, stock_code, report_nm, toUnixTimestamp(toDateTime(rcept_dt, 'Asia/Seoul')) AS day, fields, toString(origin_dt) AS origin
FROM dart_supply_contracts WHERE stock_code != '' AND fields NOT IN ('', '[]')
"""
DOCUMENTS = """
SELECT toUnixTimestamp64Micro(recv_ts) AS at, rcept_no AS id, fields FROM dart_documents WHERE status = 'ok' AND fields NOT IN ('', '[]')
"""
NAVER = """
SELECT toUnixTimestamp64Micro(recv_ts) AS at, link AS id, toUnixTimestamp(toDateTime(pub_ts)) AS published, title, description, '' AS codes
FROM news_articles WHERE link != ''
"""
LS = """
SELECT toUnixTimestamp64Micro(recv_ts) AS at, realkey AS id, toUnixTimestamp(toDateTime(ts)) AS published, title, '' AS description, codes
FROM ls_news WHERE realkey != ''
"""
BODIES = "SELECT toUnixTimestamp64Micro(recv_ts) AS at, realkey AS id, body FROM ls_news_bodies WHERE body != ''"
THEMES = """
SELECT toUnixTimestamp64Micro(recv_ts) AS at, concat(theme_code, symbol) AS id, toString(day), theme_code, theme_name, symbol FROM ls_themes
"""

Row = tuple[Any, ...]


class _Text(HTMLParser):
    """본문에서 글만 남긴다. 줄이 바뀌는 태그는 줄바꿈으로 바꾼다."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: object) -> None:
        self._hidden += tag in ("script", "style")
        if tag in ("br", "p", "div", "tr", "li"):
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        self._hidden = max(0, self._hidden - (tag in ("script", "style")))

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self.parts.append(data)


def read_text(body: str) -> str:
    parser = _Text()
    parser.feed(html.unescape(body) if "&lt;" in body else body)
    parser.close()
    lines = (re.sub(r"[ \t\xa0\x00]+", " ", line).strip() for line in "".join(parser.parts).splitlines())
    return "\n".join(line for line in lines if line)


def read_codes(text: str) -> list[str]:
    """종목마다 12자리(앞의 0 여섯, 종목코드 6자리)를 이어 붙인 것을 나눈다."""
    found = (text[start + 6 : start + 12] for start in range(0, len(text), 12))
    return list(dict.fromkeys(code for code in found if re.fullmatch(r"[0-9A-Z]{6}", code) and code != "000000"))


def _json(text: str) -> str:
    return text.replace("\\u0000", " ")


def _clean(text: str) -> str:
    return text.replace("\x00", " ")  # PostgreSQL은 이 글자를 받지 않는다


SAVE_DISCLOSURE = """
INSERT INTO 원본.disclosures AS old (id, source, company_code, title, published_at, time_known, received_at, fields, link, live)
VALUES (%s, 'dart', %s, %s, to_timestamp(%s), %s, to_timestamp(%s), %s, %s, %s)
ON CONFLICT (id) DO UPDATE SET fields = excluded.fields WHERE old.fields IS NULL AND excluded.fields IS NOT NULL
"""
FILL_DISCLOSURE = "UPDATE 원본.disclosures SET fields = %s WHERE id = %s AND fields IS NULL"
SAVE_ARTICLE = """
INSERT INTO 원본.articles (source, source_id, published_at, received_at, title, summary, link, codes, live)
VALUES (%s, %s, to_timestamp(%s), to_timestamp(%s), %s, %s, %s, %s, %s) ON CONFLICT (source, source_id) DO NOTHING
"""
SAVE_BODY = """
INSERT INTO 원본.article_bodies (article_id, body, fetched_at)
SELECT id, %s, to_timestamp(%s) FROM 원본.articles WHERE source = 'ls' AND source_id = %s ON CONFLICT (article_id) DO NOTHING
"""
SAVE_THEME = """
INSERT INTO 원본.theme_members (day, theme_code, theme_name, stock, source, received_at)
VALUES (%s, %s, %s, %s, 'ls', to_timestamp(%s)) ON CONFLICT (source, day, theme_code, stock) DO NOTHING
"""


def _disclosure(row: Row) -> Row:
    """DART는 몇 시에 나왔는지 주지 않는다. 나오자마자 받은 것만 받은 때를 쓰고, 나머지는 날짜만 안다."""
    at, number, stock, title, day, live = row
    return number, stock, _clean(title), at / 1e6 if live else day, bool(live), at / 1e6, None, DART + number, bool(live)


def _contract(row: Row) -> Row:
    at, number, stock, title, day, fields, origin = row
    pairs = json.loads(fields)
    if origin:  # 수집기는 고치는 날짜를 표가 아니라 따로 둔 칸에 준다
        pairs.insert(0, ["정정관련 공시서류제출일", origin])
    return number, stock, _clean(title), day, False, at / 1e6, _json(json.dumps(pairs, ensure_ascii=False)), DART + number, False


def _article(source: str) -> Callable[[Row], Row]:
    def make(row: Row) -> Row:
        at, key, published, title, summary, codes = row
        live = at / 1e6 - published <= LIVE_SECONDS
        link = key if source == "naver" else None
        return source, key, published, at / 1e6, _clean(title), _clean(summary) or None, link, read_codes(codes), live

    return make


@dataclass(frozen=True)
class Feed:
    name: str
    table: str
    select: str
    save: str
    change: Callable[[Row], Row]
    dropped: Callable[[dict[str, Any]], Row | None] | None = None  # None이면 내놓은 파일로는 오지 않는다
    page: int = PAGE


def _at(row: dict[str, Any]) -> int:
    return round(row["recv_ts"] * 1e6)


def _day(text: str) -> int:
    return int(datetime.combine(date.fromisoformat(text), datetime.min.time(), KST).timestamp())


# 내놓은 파일의 한 줄을 아래 select가 주는 줄과 같은 모양으로 바꾼다. 넣지 않을 것이면 None이다
def _drop_disclosure(row: dict[str, Any]) -> Row | None:
    wanted = row["corp_cls"] in ("Y", "K") and row["stock_code"]
    return (_at(row), row["rcept_no"], row["stock_code"], row["report_nm"], _day(row["rcept_dt"]), row["live"]) if wanted else None


def _drop_contract(row: dict[str, Any]) -> Row | None:
    wanted = row["stock_code"] and row["fields"] not in ("", "[]")
    return (_at(row), row["rcept_no"], row["stock_code"], row["report_nm"], _day(row["rcept_dt"]), row["fields"], row["origin_dt"]) if wanted else None


def _drop_naver(row: dict[str, Any]) -> Row | None:
    return (_at(row), row["link"], int(row["pub_ts"]), row["title"], row["description"], "") if row["link"] else None


def _drop_ls(row: dict[str, Any]) -> Row | None:
    return (_at(row), row["realkey"], int(row["ts"]), row["title"], "", row["codes"]) if row["realkey"] else None


def _drop_body(row: dict[str, Any]) -> Row | None:
    return (_at(row), row["realkey"], row["body"]) if row["body"] else None


def _drop_theme(row: dict[str, Any]) -> Row:
    return _at(row), row["theme_code"] + row["symbol"], row["day"], row["theme_code"], row["theme_name"], row["symbol"]


# 표는 공시가 들어간 뒤에, 본문은 기사가 들어간 뒤에 넣는다. 테마 하루 치는 나눠 넣지 않는다
FEEDS = (
    Feed("공시", "dart_disclosures", DISCLOSURES, SAVE_DISCLOSURE, _disclosure, _drop_disclosure),
    Feed("공급계약 표", "dart_supply_contracts", CONTRACTS, SAVE_DISCLOSURE, _contract, _drop_contract),
    Feed("공시 원문의 표", "dart_documents", DOCUMENTS, FILL_DISCLOSURE, lambda row: (_json(row[2]), row[1]), page=500),
    Feed("네이버 기사", "news_articles", NAVER, SAVE_ARTICLE, _article("naver"), _drop_naver),
    Feed("LS 기사", "ls_news", LS, SAVE_ARTICLE, _article("ls"), _drop_ls),
    Feed("LS 본문", "ls_news_bodies", BODIES, SAVE_BODY, lambda row: (_clean(read_text(row[2])) or "-", row[0] / 1e6, row[1]), _drop_body),
    Feed("테마", "ls_themes", THEMES, SAVE_THEME, lambda row: (*row[2:6], row[0] / 1e6), _drop_theme, page=1_000_000),
)


def copy_feed(source: Any, target: psycopg.Connection, feed: Feed, place: tuple[int, str]) -> tuple[tuple[int, str], int]:
    """place 다음에 들어온 것을 한 쪽 넣는다. 다음 자리와 읽은 줄 수를 돌려준다."""
    sql = f"SELECT * FROM ({feed.select}) WHERE (at, id) > ({{at:Int64}}, {{id:String}}) ORDER BY at, id LIMIT {feed.page}"
    rows = source.query(sql, parameters={"at": place[0], "id": place[1]}).result_rows
    if rows:
        with target.transaction(), target.cursor() as cursor:
            cursor.executemany(feed.save, [feed.change(row) for row in rows])
        place = rows[-1][0], rows[-1][1]
    return place, len(rows)


def copy_all(source: Any, target: psycopg.Connection, places: dict[str, tuple[int, str]]) -> None:
    """모두 따라잡을 때까지. 넣은 뒤에만 자리를 옮겨, 중간에 꺼지면 다시 넣는다."""
    for feed in FEEDS:
        if not source.query("EXISTS TABLE " + feed.table).result_rows[0][0]:
            continue  # ls_night.py를 아직 한 번도 돌리지 않았다
        total = 0
        while True:
            places[feed.name], count = copy_feed(source, target, feed, places.get(feed.name, (0, "")))
            total += count
            if count:
                write_places(places)
            if count < feed.page:
                break
            if total % 100_000 == 0:
                log.info("%s %d건째", feed.name, total)
        if total:
            log.info("%s %d건을 봤어요", feed.name, total)


def read_places() -> dict[str, tuple[int, str]]:
    try:
        return {name: (at, key) for name, (at, key) in json.loads(PLACE.read_text(encoding="utf-8")).items()}
    except FileNotFoundError:
        return {}


def write_places(places: dict[str, tuple[int, str]]) -> None:
    new = PLACE.with_suffix(".new")
    new.write_text(json.dumps(places), encoding="utf-8")
    new.replace(PLACE)


def connect_graph() -> psycopg.Connection:
    """주소와 비밀번호는 PGHOST 같은 환경 변수로 받는다."""
    target = psycopg.connect(autocommit=True, connect_timeout=5)
    if target.execute("SELECT EXISTS (SELECT FROM 원본.disclosures WHERE source = 'sample') OR EXISTS (SELECT FROM 원본.articles WHERE source = 'sample')").fetchone()[0]:
        raise SystemExit("멈춤: 그래프 DB에 지어낸 시험 자료가 있어요. 진짜 자료와 섞지 않으려고 넣지 않았어요.")
    return target


def connect_clickhouse() -> Any:
    return clickhouse_connect.get_client(
        host=os.environ["CLICKHOUSE_HOST"], port=int(os.environ["CLICKHOUSE_PORT"]), username=os.environ["CLICKHOUSE_USER"],
        password=os.environ["CLICKHOUSE_PASSWORD"], database=os.environ["CLICKHOUSE_DB"], settings={"max_threads": 1}, connect_timeout=5,
    )  # fmt: skip


def empty_outboxes(target: psycopg.Connection) -> int:
    """내놓은 파일을 오래된 것부터 넣고 지운다. 읽을 수 없는 파일은 .bad로 바꿔 두고 나머지를 이어서 넣는다."""
    feeds = {feed.table: feed for feed in FEEDS if feed.dropped}
    count = 0
    for path in sorted((path for folder in OUTBOXES for path in folder.glob("*.jsonl")), key=lambda path: path.name):
        try:
            feed = feeds[path.stem.split("-", 2)[2]]
            rows = [feed.dropped(json.loads(line)) for line in path.read_text(encoding="utf-8").split("\n") if line]
            values = [feed.change(row) for row in rows if row]
            with target.transaction(), target.cursor() as cursor:
                cursor.executemany(feed.save, values)
        except (KeyError, ValueError, TypeError, IndexError, psycopg.DataError, psycopg.IntegrityError) as error:
            log.error("ALERT 넣을 수 없는 파일 %s: %s", path.name, type(error).__name__)
            path.rename(path.with_suffix(".bad"))
            continue
        path.unlink()
        count += len(values)
    return count


def follow_outboxes(is_once: bool) -> None:
    with connect_graph() as target:
        while True:
            if count := empty_outboxes(target):
                log.info("수집기가 내놓은 %d줄을 넣었어요", count)
            if is_once:
                return
            time.sleep(OUTBOX_SECONDS)
            target.execute("SELECT 1")  # 넣을 것이 없을 때도 끊긴 것을 안다


def follow_clickhouse(is_once: bool) -> None:
    source, places, looked_back = connect_clickhouse(), read_places(), time.monotonic()
    with connect_graph() as target:
        while True:
            copy_all(source, target, places)
            if is_once:
                return
            time.sleep(POLL_SECONDS)
            if time.monotonic() - looked_back > LOOK_BACK_SECONDS:
                looked_back = time.monotonic()
                edge = int(time.time() * 1e6) - LOOK_BACK
                places = {name: min(place, (edge, "")) for name, place in places.items()}


def keep_going(name: str, work: Callable[[bool], None]) -> None:
    """한쪽이 끊겨도 다른 쪽은 계속 돈다. 끊긴 쪽은 쉬었다가 이어서 한다."""
    while True:
        try:
            work(False)
        except SystemExit as error:
            log.error("%s", error)
            os._exit(1)
        except Exception as error:  # noqa: BLE001
            log.warning("%s: 끊겨서 %d초 뒤에 이어서 해요: %s: %s", name, RETRY_SECONDS, type(error).__name__, str(error)[:200])
            time.sleep(RETRY_SECONDS)


def show_counts() -> None:
    with connect_graph() as target:
        for name, count in target.execute(
            "SELECT '공시 ' || source, count(*) FROM 원본.disclosures GROUP BY source UNION ALL SELECT '표가 있는 공시', count(fields) FROM 원본.disclosures UNION ALL SELECT '기사 ' || source, count(*) FROM 원본.articles GROUP BY source "
            "UNION ALL SELECT '본문', count(*) FROM 원본.article_bodies UNION ALL SELECT '테마 줄', count(*) FROM 원본.theme_members"
        ):
            log.info("그래프 DB의 %s: %d", name, count)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%m-%d %H:%M:%S")
    if "--counts" in sys.argv:
        show_counts()
    elif "--once" in sys.argv:
        follow_outboxes(True)
        follow_clickhouse(True)
        show_counts()
    else:
        threading.Thread(target=keep_going, args=("ClickHouse 쪽", follow_clickhouse), daemon=True).start()
        keep_going("수집기 쪽", follow_outboxes)


if __name__ == "__main__":
    main()
