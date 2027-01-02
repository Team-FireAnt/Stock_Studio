"""지난 공시 자료를 한 번에 받아 dart_details에 넣는다. 서버 A의 공시 수집기 이미지에서 돌린다(on_a.sh가 켠다).

    accounts   다중회사 주요계정(fnlttMultiAcnt). 회사 100곳씩, 2015년부터 모든 보고서
    events     주요사항보고서(유상증자, 전환사채, 합병, 자기주식 등). 그런 공시를 낸 회사마다 한 번씩

대상은 코스피와 코스닥이다. 멈췄다 다시 켜면 이어서 받는다. DART 요청은 공시 수집기와 같은 하루 몫 안에서만 쓴다.
"""

import asyncio
import hashlib
import logging
import sys
from collections import defaultdict
from datetime import UTC, date, datetime

from dart_collector.api import BudgetExhausted, DartClient, DartError, NoKeyError
from dart_collector.catalog import trigger
from dart_collector.collector import HISTORY_FROM, detail_rows
from dart_collector.config import load_settings, today
from dart_collector.writer import DETAILS, Writer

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


def periods(day: date) -> list[tuple[int, str]]:
    """기간이 이미 끝난 보고서. 최근 것부터 받는다."""
    found = []
    for year in range(day.year, FIRST_YEAR - 1, -1):
        for code, (month, first) in reversed(REPORTS.items()):
            if day >= date(year + month // 13, (month - 1) % 12 + 1, first):
                found.append((year, code))
    return found


async def ask(client: DartClient, path: str, **params: object) -> dict:
    """잠깐 안 되는 것은 쉬었다 다시 묻는다. 하루 몫을 다 쓴 것은 그대로 올린다."""
    for attempt in range(1, TRIES + 1):
        try:
            return await client.json(f"{path}.json", background=True, **params)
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
        data = await ask(client, ACCOUNTS, corp_code=",".join(batch), bsns_year=year, reprt_code=report)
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
        if found:
            jobs.add((found.apis[0].path, corp))
        else:
            unmatched += 1
    waiting = sorted(job for job in jobs if f"past:event:{job[0]}:{job[1]}" not in done)
    log.info("요청 %d번 가운데 %d번 남음. 짝이 되는 조회가 없는 제목은 %d가지예요", len(jobs), len(waiting), unmatched)
    for number, (path, corp) in enumerate(waiting, 1):
        data = await ask(client, path, corp_code=corp, bgn_de=HISTORY_FROM, end_de=f"{today():%Y%m%d}")
        await store(writer, detail_rows(path, corp, data), f"past:event:{path}:{corp}")
        if number % 200 == 0 or number == len(waiting):
            log.info("%d/%d", number, len(waiting))


async def main(what: str) -> None:
    settings = load_settings()
    client, writer = DartClient(settings), Writer(settings)
    state = await writer.load_state()
    prefix = f"usage:{today():%Y%m%d}:"
    client.restore(f"{today():%Y%m%d}", {name.removeprefix(prefix): int(value) for name, value in state.items() if name.startswith(prefix)})
    try:
        await {"accounts": accounts, "events": events}[what](client, writer, {name for name in state if name.startswith("past:")})
        log.info("=== 모두 받았어요. 이번에 보낸 요청 %d번", client.requests)
    except (BudgetExhausted, NoKeyError) as error:
        raise SystemExit(f"멈춤: {error}. 내일 같은 명령을 다시 치면 이어서 받아요.") from None
    except DartError as error:
        raise SystemExit(f"멈춤: {error}. 같은 명령을 다시 치면 이어서 받아요.") from None
    finally:
        await client.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # 주소에 인증키가 들어 있어 찍지 않는다
    asyncio.run(main(sys.argv[1]))
