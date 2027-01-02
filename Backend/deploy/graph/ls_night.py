"""밤마다 LS증권의 테마와 뉴스 본문을 받아 ClickHouse에 넣는다. 서버 A의 예전 수집기 이미지에서 돌린다(on_a.sh가 켠다).

    python ls_night.py          날마다 23:40에
    python ls_night.py --now    켜자마자 한 번 받고, 그 뒤로 날마다 23:40에

새 토큰을 받으면 같은 키의 실시간 연결이 끊길 수 있어서, 빠진 체결 채우기가 끝난 밤에만 돈다.
받은 것은 그래프 DB에 넣을 파일로 먼저 내놓고, ClickHouse에는 따로 넣는다. 못 넣은 것은 파일로 두었다가 다음에 넣는다.
테마는 지난 것을 다시 받을 수 없다. 그날 것을 모두 받았을 때만 넣고, 넣은 날은 바꾸지 않는다.
"""

import asyncio
import contextlib
import json
import logging
import sys
import time
from collections.abc import Awaitable
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
from tick_backfill import api
from tick_collector import graph_outbox
from tick_collector.config import COLLECTOR_DIR, load_settings
from tick_collector.ls import now_kst
from tick_collector.writer import make_client

log = logging.getLogger("ls_night")

START, STOP = (23, 40), (6, 30)  # 07:00에 토큰이 바뀐다
CLOSED_FROM, CLOSED_UNTIL = (7, 0), (20, 15)  # 거래일의 이 사이에는 어떤 경우에도 묻지 않는다
HOLIDAYS = Path("/holidays.json")
LOOK_BACK_DAYS = 20
OUTBOX = COLLECTOR_DIR / "graph_outbox"
PENDING = COLLECTOR_DIR / "spool" / "ls_night"
COLUMNS = {
    "ls_themes": ("day", "theme_code", "theme_name", "symbol", "recv_ts"),
    "ls_news_bodies": ("realkey", "body", "codes", "recv_ts"),
}
STARTED = Path("/tmp/started")  # 컨테이너가 다시 켜져도 --now는 한 번만 한다
FEWEST_THEMES = 50  # 이보다 적으면 목록이 잘린 것으로 본다
MAX_FAILURES = 20  # 이만큼 이어서 실패하면 오늘은 그만둔다

api.PATHS.update({"t8425": "/stock/sector", "t1537": "/stock/sector", "t3102": "/stock/investinfo"})
api.RETRY = 3

TABLES = (
    """CREATE TABLE IF NOT EXISTS ls_themes
(
    day         Date,                                 -- 받은 날
    theme_code  LowCardinality(String),
    theme_name  LowCardinality(String),
    symbol      LowCardinality(String),
    recv_ts     DateTime64(6, 'Asia/Seoul')           -- 하루 치는 모두 같다
) ENGINE = ReplacingMergeTree(recv_ts) ORDER BY (day, theme_code, symbol)""",
    """CREATE TABLE IF NOT EXISTS ls_news_bodies
(
    realkey  String,                                  -- ls_news의 realkey
    body     String CODEC(ZSTD(3)),                   -- 받은 그대로. 태그가 섞여 있다. 비어 있으면 LS가 본문을 주지 않은 것
    codes    Array(String),                           -- 본문을 물을 때 함께 온 종목. ls_news의 codes보다 넓다
    recv_ts  DateTime64(6, 'Asia/Seoul')
) ENGINE = ReplacingMergeTree(recv_ts) ORDER BY realkey""",
)
# 우리 종목이 붙은 것부터, 그 안에서는 최근 것부터
WAITING = f"""
SELECT realkey FROM ls_news
WHERE recv_ts > now() - INTERVAL {LOOK_BACK_DAYS} DAY AND realkey != '' AND realkey NOT IN (SELECT realkey FROM ls_news_bodies)
GROUP BY realkey ORDER BY max(match(codes, '[1-9A-Z]')) DESC, max(recv_ts) DESC
"""


def is_allowed(now: datetime) -> bool:
    """거래일 장중이 아닌지. 휴장일 파일이 없으면 평일을 모두 거래일로 본다."""
    closed = set()
    with contextlib.suppress(OSError):
        closed = set(json.loads(HOLIDAYS.read_text(encoding="utf-8"))["days"])
    is_trading = now.weekday() < 5 and now.date().isoformat() not in closed
    return not (is_trading and CLOSED_FROM <= (now.hour, now.minute) < CLOSED_UNTIL)


class Store:
    """ClickHouse. 멈춰 있어도 받는 일은 계속한다."""

    def __init__(self, settings) -> None:
        self._settings = settings
        self._client = None

    def client(self):
        if self._client is None:
            self._client = make_client(self._settings.clickhouse)
            for table in TABLES:
                self._client.command(table)
        return self._client

    def put(self, table: str, rows: list[tuple]) -> None:
        """파일로 적은 뒤에 넣는다. 넣지 못하면 파일이 남고, 다음에 넣을 때 함께 넣는다."""
        graph_outbox.drop(OUTBOX, table, COLUMNS[table], rows)
        PENDING.mkdir(parents=True, exist_ok=True)
        path = PENDING / f"{time.time_ns()}-{table}.json"
        path.write_text(json.dumps([[str(v) if isinstance(v, date) and not isinstance(v, datetime) else v.timestamp() if isinstance(v, datetime) else v for v in row] for row in rows], ensure_ascii=False), encoding="utf-8")
        self.flush()

    def flush(self) -> None:
        for path in sorted(PENDING.glob("*.json")):
            table = path.stem.split("-", 1)[1]
            rows = []
            for row in json.loads(path.read_text(encoding="utf-8")):
                row[-1] = datetime.fromtimestamp(row[-1], now_kst().tzinfo)
                if table == "ls_themes":
                    row[0] = date.fromisoformat(row[0])
                rows.append(row)
            try:
                self.client().insert(table, rows, column_names=COLUMNS[table])
            except Exception as error:  # noqa: BLE001
                self._client = None
                log.error("ClickHouse에 넣지 못해 파일로 둠: %s", type(error).__name__)
                return
            path.unlink()


def _has_themes(store: Store, day: date) -> bool:
    try:
        return bool(store.client().query("SELECT count() FROM ls_themes WHERE day = %(day)s", {"day": day}).result_rows[0][0])
    except Exception as error:  # noqa: BLE001 - 모르면 받는다. 두 번 넣어도 한 줄이다
        log.warning("ClickHouse를 읽지 못함: %s", type(error).__name__)
        return False


async def save_themes(ls: api.LsRest, store: Store, day: date) -> None:
    if _has_themes(store, day):
        log.info("테마: %s 것은 이미 있어요", day)
        return
    body, _ = await ls._post("t8425", {"dummy": ""}, None)
    themes = {str(row["tmcode"]).strip(): str(row["tmname"]).strip() for row in body.get("t8425OutBlock") or []}
    if len(themes) < FEWEST_THEMES:
        raise api.LsError(f"테마가 {len(themes)}개뿐이라 넣지 않음")
    log.info("테마 %d개의 종목을 받는 중", len(themes))
    members, empty = [], []
    for code, name in themes.items():
        body, more = await ls._post("t1537", {"tmcode": code}, None)
        stocks = {str(row.get("shcode") or "").strip() for row in body.get("t1537OutBlock1") or []} - {""}
        expected = int(float((body.get("t1537OutBlock") or {}).get("tmcnt") or 0))
        if more or len(stocks) < expected:  # 덜 받은 것을 넣으면 나머지가 테마에서 나간 것이 된다
            raise api.LsError(f"테마 {code}: {expected}종목 가운데 {len(stocks)}종목만 와서 넣지 않음")
        if not stocks:
            empty.append(code)
        members += [(code, name, stock) for stock in sorted(stocks)]
    if len(empty) > len(themes) // 10:
        raise api.LsError(f"종목이 없는 테마가 {len(empty)}개라 넣지 않음")
    at = now_kst()
    store.put("ls_themes", [(day, *member, at) for member in members])
    log.info("테마 %d개, %d줄을 넣었어요 (%s). 종목이 없는 테마 %d개", len(themes), len(members), day, len(empty))


async def save_bodies(ls: api.LsRest, store: Store, until: datetime) -> None:
    waiting = [row[0] for row in store.client().query(WAITING).result_rows]
    log.info("본문을 받을 뉴스 %d건", len(waiting))
    rows, saved, empty, failures = [], 0, 0, 0
    for number, key in enumerate(waiting, 1):
        if now_kst() >= until or not is_allowed(now_kst()):
            log.info("시간이 되어 멈춰요. 나머지 %d건은 다음 밤에 받아요", len(waiting) - number + 1)
            break
        try:
            body, _ = await ls._post("t3102", {"sNewsno": key}, None)
            failures = 0
        except api.LsError as error:
            failures += 1
            log.warning("본문을 받지 못함: %s", str(error)[:200])
            if failures >= MAX_FAILURES:
                log.warning("이어서 %d번 실패해 오늘은 그만둬요", failures)
                break
            continue
        text = "".join(str(row.get("sBody") or "") for row in body.get("t3102OutBlock1") or [])
        codes = list(dict.fromkeys(code for row in body.get("t3102OutBlock") or [] if (code := str(row.get("sJongcode") or "").strip("\x00 ").lstrip("A")) and code.strip("0")))
        empty += not text.strip()
        rows.append((key, text, codes, now_kst()))
        if len(rows) >= 50:
            store.put("ls_news_bodies", rows)
            saved, rows = saved + len(rows), []
        if number % 500 == 0:
            log.info("%d/%d", number, len(waiting))
    if rows:
        store.put("ls_news_bodies", rows)
    log.info("본문 %d건을 넣었어요. 본문이 빈 것 %d건", saved + len(rows), empty)


async def refill() -> None:
    """ClickHouse가 멈췄을 때 공시·뉴스 수집기가 파일로 내려 둔 것을 다시 넣는다."""
    for name in ("dart_collector", "news_collector"):
        again = await asyncio.create_subprocess_exec(sys.executable, "-m", name, "replay-spool")
        if await again.wait():
            log.error("%s가 내려 둔 것을 다시 넣지 못함. 다음 밤에 다시 넣는다", name)


async def once(until: datetime) -> bool:
    """테마와 본문을 모두 받았으면 참. 하나가 안 돼도 다른 하나는 받는다."""
    settings = load_settings()
    store = Store(settings)
    store.flush()
    await refill()
    day = now_kst().date()  # 다시 묻는 사이에 자정이 지나도 시작한 날의 것이다
    async with httpx.AsyncClient(timeout=20) as http:
        ls = api.LsRest(settings.keys[-1], http)
        has_themes = await _try("테마", save_themes(ls, store, day)) or await _try("테마", save_themes(ls, store, day))
        return await _try("본문", save_bodies(ls, store, until)) and has_themes


async def _try(name: str, work: Awaitable[None]) -> bool:
    try:
        await work
    except Exception as error:  # noqa: BLE001
        log.error("%s 받기 실패: %s: %s", name, type(error).__name__, str(error)[:300])
        return False
    return True


def next_start(now: datetime) -> datetime:
    start = now.replace(hour=START[0], minute=START[1], second=0, microsecond=0)
    return start if now < start else start + timedelta(days=1)


def next_stop(now: datetime) -> datetime:
    stop = now.replace(hour=STOP[0], minute=STOP[1], second=0, microsecond=0)
    return stop if now < stop else stop + timedelta(days=1)


async def tonight() -> None:
    try:
        is_done = await once(next_stop(now_kst()))
    except Exception as error:  # noqa: BLE001 - 하루가 안 돼도 내일은 받는다
        log.error("받지 못함: %s: %s", type(error).__name__, str(error)[:300])
        return
    log.info("=== 모두 받았어요" if is_done else "=== 다 받지 못했어요. 23:40에 다시 받아요")


async def main() -> None:
    if "--now" in sys.argv and not STARTED.exists():
        if is_allowed(now_kst()):
            STARTED.touch()
            await tonight()
        else:
            log.warning("장이 열리는 날 07:00~20:15에는 받지 않아요. 23:40에 받아요")
    while True:
        start = next_start(now_kst())
        log.info("다음은 %s", start.strftime("%m-%d %H:%M"))
        while (left := (start - now_kst()).total_seconds()) > 0:
            await asyncio.sleep(min(left, 600))  # 컴퓨터의 시각이 바뀌어도 늦지 않게 나눠 잔다
        await tonight()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%m-%d %H:%M:%S")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(main())
