"""지난 공시 자료를 한 번에 받아 dart_details에 넣는다. 서버 A의 공시 수집기 이미지에서 돌린다(on_a.sh가 켠다).

    accounts   다중회사 주요계정(fnlttMultiAcnt). 회사 100곳씩, 2015년부터 모든 보고서
    events     주요사항보고서(유상증자, 전환사채, 합병, 자기주식 등). 그런 공시를 낸 회사마다 한 번씩
    documents  소송, 시설투자, 최대주주변경, 배당 같은 공시의 원문. 공시마다 한 번씩

여러 개를 적으면 그 순서로 받는다. 대상은 코스피와 코스닥이다. 멈췄다 다시 켜면 이어서 받는다.
DART 요청은 공시 수집기와 같은 하루 몫 안에서만 쓰고, 다 쓰면 다음 날 이어서 받는다.
"""

import asyncio
import hashlib
import io
import json
import logging
import sys
import zipfile
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from functools import partial

from dart_collector import supply
from dart_collector.api import BudgetExhausted, DartClient, DartError, NoKeyError
from dart_collector.catalog import normalize, trigger
from dart_collector.collector import HISTORY_FROM, detail_rows
from dart_collector.config import KST, load_settings, today
from dart_collector.writer import COLUMNS, DETAILS, Writer

log = logging.getLogger("dart_past")

ACCOUNTS = "fnlttMultiAcnt"
FIRST_YEAR = 2015  # OpenDART가 주는 가장 이른 사업연도
REPORTS = {"11013": (4, 1), "11012": (7, 1), "11014": (10, 1), "11011": (13, 1)}  # 보고서마다 기간이 끝난 다음 날. 13월은 다음 해 1월이다
COMPANIES = 100  # 넘기면 021로 거절한다
TRIES = 5

# 시장은 그 회사의 가장 늦은 공시에 적힌 것이다
LISTED = """
SELECT corp_code, stock_code FROM dart_corps FINAL
INNER JOIN (SELECT corp_code, argMax(corp_cls, (rcept_dt, seq)) AS market FROM dart_disclosures GROUP BY corp_code) AS latest USING (corp_code)
WHERE stock_code != '' AND market IN ('Y', 'K') ORDER BY corp_code
"""
EVENTS = """
SELECT DISTINCT corp_code, report_nm FROM dart_disclosures
WHERE corp_cls IN ('Y', 'K') AND stock_code != '' AND rcept_dt >= '2015-01-01' AND report_nm LIKE '%주요사항보고서%'
"""

# 그래프 담당이 정한 공시와 순서(1/2). 정정은 제목이 [로 시작해 빠진다. 배당은 맨 뒤다
DOCUMENTS = "dart_documents"
COLUMNS[DOCUMENTS] = ("rcept_no", "status", "names", "texts", "fields", "recv_ts")
DOCUMENTS_TABLE = f"""CREATE TABLE IF NOT EXISTS {DOCUMENTS}
(
    rcept_no  String,
    status    LowCardinality(String),                 -- ok, missing(DART에 원문이 없음), broken(압축을 풀지 못함)
    names     Array(String),                          -- 압축 안의 파일 이름
    texts     Array(String) CODEC(ZSTD(3)),           -- 파일마다 받은 그대로의 글. 태그가 섞여 있다
    fields    String CODEC(ZSTD(3)),                  -- 모든 표의 [항목, 값] (JSON). 줄의 마지막 칸이 값, 그 앞 칸이 항목이다
    recv_ts   DateTime64(6, 'Asia/Seoul')
) ENGINE = ReplacingMergeTree(recv_ts) ORDER BY rcept_no"""
WANTED = r"""
WITH replaceRegexpAll(report_nm, '[\\s·ㆍ・‧･,]', '') AS n
SELECT rcept_no FROM dart_disclosures FINAL
WHERE stock_code != '' AND corp_cls IN ('Y', 'K') AND rcept_dt >= '2015-01-01'
  AND match(n, '^(현금현물배당결정|주식배당결정|주식소각결정|신규시설투자|소송등의제기|벌금등의부과|횡령배임혐의발생|최대주주변경|타법인주식및출자증권(취득|처분|양수|양도)결정|회사합병결정|회사분할결정|회사분할합병결정|주식교환이전결정|영업양수결정|영업양도결정)')
ORDER BY match(n, '배당결정'), rcept_no DESC
"""
BATCH = 20
# 수집기의 catalog에 없는 옛 제목. 양수와 양도처럼 둘 가운데 어느 것인지 모르면 둘 다 묻는다
OLD_NAMES = {
    "주요사항보고서(합병결정)": ("cmpMgDecsn",),
    "주요사항보고서(분할(분할합병)결정)": ("cmpDvDecsn", "cmpDvmgDecsn"),
    "주요사항보고서(중요한영업양수도결정)": ("bsnInhDecsn", "bsnTrfDecsn"),
    "주요사항보고서(주식의포괄적교환이전결정)": ("stkExtrDecsn",),
}


def periods(day: date) -> list[tuple[int, str]]:
    """기간이 이미 끝난 보고서. 최근 것부터 받는다."""
    found = []
    for year in range(day.year, FIRST_YEAR - 1, -1):
        for code, (month, first) in reversed(REPORTS.items()):
            if day >= date(year + month // 13, (month - 1) % 12 + 1, first):
                found.append((year, code))
    return found


async def ask(send: Callable[[], Awaitable]) -> dict | bytes | None:
    """잠깐 안 되는 것은 쉬었다 다시 묻는다. 하루 몫을 다 쓴 것은 그대로 올린다."""
    for attempt in range(1, TRIES + 1):
        try:
            return await send()
        except (BudgetExhausted, NoKeyError):
            raise
        except DartError as error:
            if attempt == TRIES:
                raise
            log.warning("%s. %d초 뒤에 다시 물어요", error, 10 * attempt)
            await asyncio.sleep(10 * attempt)
    raise AssertionError


async def store(writer: Writer, rows: list[tuple], done: str) -> None:
    """자료가 들어간 것을 본 뒤에만 받았다고 적는다."""
    if not await writer.insert(DETAILS, rows, spool=False):
        raise SystemExit("멈춤: ClickHouse에 넣지 못했어요. 다시 켜면 이어서 받아요.")
    await writer.save_state({done: "1"}, datetime.now(UTC))


async def accounts(client: DartClient, writer: Writer, done: set[str]) -> None:
    companies = dict(await writer.query(LISTED))
    by_stock = {stock: corp for corp, stock in companies.items()}
    corps = list(companies)
    jobs = []
    for year, report in periods(today()):
        for start in range(0, len(corps), COMPANIES):
            batch = corps[start : start + COMPANIES]
            name = f"past:{ACCOUNTS}:{year}:{report}:{hashlib.sha256(','.join(batch).encode()).hexdigest()[:12]}"
            jobs.append((name, year, report, batch))
    waiting = [job for job in jobs if job[0] not in done]
    log.info("회사 %d곳, 요청 %d번 가운데 %d번 남음", len(corps), len(jobs), len(waiting))
    unknown = 0
    for number, (name, year, report, batch) in enumerate(waiting, 1):
        data = await ask(partial(client.json, f"{ACCOUNTS}.json", background=True, corp_code=",".join(batch), bsns_year=year, reprt_code=report))
        by_corp = defaultdict(list)
        for row in data.get("list") or []:
            corp = row.get("corp_code") or by_stock.get((row.get("stock_code") or "").strip(), "")
            unknown += not corp
            by_corp[corp].append(row)
        rows = [line for corp, items in by_corp.items() for line in detail_rows(ACCOUNTS, corp, {"list": items}, year, report)]
        await store(writer, rows, name)
        if number % 50 == 0 or number == len(waiting):
            log.info("%d/%d (%d년 %s까지)", number, len(waiting), year, report)
    if unknown:
        log.warning("어느 회사인지 모르는 줄 %d개는 corp_code를 비워 넣었어요", unknown)
    for line in await writer.query(
        f"SELECT bsns_year, uniqExact(corp_code), count() FROM {DETAILS} FINAL WHERE api = '{ACCOUNTS}' GROUP BY bsns_year ORDER BY bsns_year"
    ):
        log.info("%d년: 회사 %d곳, %d줄", *line)


async def events(client: DartClient, writer: Writer, done: set[str]) -> None:
    """회사 하나의 지난 것이 요청 한 번에 모두 온다. 그래서 공시마다가 아니라 회사와 종류마다 묻는다."""
    jobs, unmatched = set(), 0
    for corp, title in await writer.query(EVENTS):
        found = trigger(title, {"DS005"})
        paths = [found.apis[0].path] if found else OLD_NAMES.get(normalize(title))
        if paths:
            jobs.update((path, corp) for path in paths)
        else:
            unmatched += 1
    waiting = sorted(job for job in jobs if f"past:event:{job[0]}:{job[1]}" not in done)
    log.info("요청 %d번 가운데 %d번 남음. 짝이 되는 조회가 없는 제목은 %d가지예요", len(jobs), len(waiting), unmatched)
    for number, (path, corp) in enumerate(waiting, 1):
        data = await ask(partial(client.json, f"{path}.json", background=True, corp_code=corp, bgn_de=HISTORY_FROM, end_de=f"{today():%Y%m%d}"))
        await store(writer, detail_rows(path, corp, data), f"past:event:{path}:{corp}")
        if number % 200 == 0 or number == len(waiting):
            log.info("%d/%d", number, len(waiting))


def read_document(number: str, blob: bytes | None) -> tuple:
    status, names, texts, fields = "ok", [], [], []
    try:
        if blob is None:
            status = "missing"
        else:
            with zipfile.ZipFile(io.BytesIO(blob)) as files:
                names = files.namelist()
                texts = [supply._decode(files.read(name)) for name in names]
    except zipfile.BadZipFile:
        status, names, texts = "broken", [], []
    for text in texts:
        tables = supply._Tables()
        tables.feed(text)
        tables.close()
        fields += [pair for table in tables.tables for pair in supply._rows(table)]
    return number, status, names, texts, json.dumps(fields, ensure_ascii=False), datetime.now(UTC)


async def documents(client: DartClient, writer: Writer, done: set[str]) -> None:
    await writer._run(lambda c: c.command(DOCUMENTS_TABLE))
    saved = {row[0] for row in await writer.query(f"SELECT rcept_no FROM {DOCUMENTS}")}
    wanted = [row[0] for row in await writer.query(WANTED)]
    waiting = [number for number in wanted if number not in saved]
    log.info("원문 %d건 가운데 %d건 남음", len(wanted), len(waiting))
    rows = []

    async def save() -> None:
        if rows and not await writer.insert(DOCUMENTS, rows, spool=False):
            raise SystemExit("멈춤: ClickHouse에 넣지 못했어요. 다시 켜면 이어서 받아요.")
        rows.clear()

    try:
        for count, number in enumerate(waiting, 1):
            blob = await ask(partial(client.binary, "document.xml", background=True, rcept_no=number))
            rows.append(await asyncio.to_thread(read_document, number, blob))
            if len(rows) >= BATCH:
                await save()
                await save_usage(client, writer)
            if count % 1000 == 0 or count == len(waiting):
                log.info("%d/%d", count, len(waiting))
    finally:
        await save()
    for line in await writer.query(f"SELECT status, count() FROM {DOCUMENTS} FINAL GROUP BY status ORDER BY status"):
        log.info("원문 %s %d건", *line)


async def save_usage(client: DartClient, writer: Writer) -> None:
    """다시 켜져도 오늘 보낸 요청을 이어서 센다. 공시 수집기가 적는 usage:와는 이름이 다르다."""
    await writer.save_state({f"past-usage:{today():%Y%m%d}:{owner}": str(used) for owner, used in client.usage().items()}, datetime.now(UTC))


def read_usage(state: dict[str, str]) -> dict[str, int]:
    """공시 수집기와 이 프로그램 가운데 큰 쪽부터 센다. 이 프로그램이 적은 수에는 켤 때까지의 수집기 것이 들어 있다."""
    used: dict[str, int] = {}
    for kind in ("usage", "past-usage"):
        prefix = f"{kind}:{today():%Y%m%d}:"
        for name, value in state.items():
            if name.startswith(prefix):
                owner = name.removeprefix(prefix)
                used[owner] = max(used.get(owner, 0), int(value))
    return used


JOBS = {"accounts": accounts, "events": events, "documents": documents}


async def main(names: list[str]) -> None:
    settings = load_settings()
    client, writer = DartClient(settings), Writer(settings)
    client.restore(f"{today():%Y%m%d}", read_usage(await writer.load_state()))
    try:
        for name in names:
            while True:
                state = await writer.load_state()
                try:
                    await JOBS[name](client, writer, {key for key in state if key.startswith("past:")})
                    break
                except BudgetExhausted as error:
                    await save_usage(client, writer)
                    tomorrow = datetime.combine(today() + timedelta(days=1), datetime.min.time(), KST) + timedelta(minutes=10)
                    log.info("%s. %s에 이어서 받아요", error, tomorrow.strftime("%m-%d %H:%M"))
                    while (left := (tomorrow - datetime.now(KST)).total_seconds()) > 0:
                        await asyncio.sleep(min(left, 600))
            await save_usage(client, writer)
            log.info("=== %s 모두 받았어요. 지금까지 보낸 요청 %d번", name, client.requests)
    except (DartError, NoKeyError) as error:
        raise SystemExit(f"멈춤: {error}. 같은 명령을 다시 치면 이어서 받아요.") from None
    finally:
        await client.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%m-%d %H:%M:%S")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # 주소에 인증키가 들어 있어 찍지 않는다
    asyncio.run(main(sys.argv[1:]))
