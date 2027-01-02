"""회사 이름으로 네이버 뉴스를 찾아 지난 기사를 news_articles에 넣는다. 서버 A의 예전 수집기 이미지에서 돌린다(on_a.sh가 켠다).

네이버는 검색어마다 1,000건까지만 준다. 최신순만 받으면 큰 회사는 며칠 치뿐이라, 관련 높은 순으로도 한 번 더 받는다.
낱말을 적으면 "삼성전자 수주"처럼 회사 이름에 붙여 찾는다. 그래프 담당이 정한 낱말은 on_a.sh에 있다(1/2).
이미 있는 기사는 다시 넣지 않는다. 여러 번 돌려도 된다.

    python news_past.py --refill    ClickHouse에 못 넣어 spool/에 내려 둔 기사를 다시 넣기

news_articles는 달마다 나눠 저장하고, ClickHouse는 한 번에 100달까지만 받는다. 그래서 해마다 나눠 넣는다.
"""

import asyncio
import json
import logging
import sys
from datetime import UTC, datetime, timedelta, timezone
from itertools import groupby

from news_collector.collector import REQUEST_GAP, article_row
from news_collector.config import load_settings
from news_collector.naver import PAGE, STARTS, URL, Article, NaverError, NaverNews, QuotaExceeded, parse_items
from news_collector.writer import _TS_IDX, ARTICLES, Writer

log = logging.getLogger("news_past")
KST = timezone(timedelta(hours=9))

# 그래프 담당이 준 30곳(1/2). 뉴스에서 쓰는 이름이다
COMPANIES = (
    "삼성전자", "한국전력", "SK하이닉스", "현대건설", "한화시스템", "한화에어로스페이스", "LIG디펜스앤에어로스페이스", "현대로템", "삼성물산", "한화오션",
    "현대차", "두산에너빌리티", "삼성SDS", "삼성E&A", "삼성중공업", "KT", "한국가스공사", "HD현대중공업", "코오롱글로벌", "삼호개발",
    "LG유플러스", "LG CNS", "비에이치아이", "지엔씨에너지", "우원개발", "이노시뮬레이션", "삼일씨엔에스", "한국항공우주", "HD현대마린엔진", "STX엔진",
)  # fmt: skip


async def search(naver: NaverNews, query: str, sort: str, start: int) -> list[Article]:
    """수집기의 search와 같고 정렬만 고를 수 있다."""
    for attempt in (1, 2, 3):
        try:
            answer = await naver._http.get(URL, params={"query": query, "display": PAGE, "start": start, "sort": sort})
            if answer.status_code == 429:
                raise QuotaExceeded(answer.text[:200])
            if answer.status_code == 200:
                return parse_items(answer.json(), query)
            reason = f"HTTP {answer.status_code}"
        except QuotaExceeded:
            raise
        except Exception as error:  # noqa: BLE001
            reason = type(error).__name__
        await asyncio.sleep(5 * attempt)
    raise NaverError(f"{query}: {reason}")


async def insert(writer: Writer, rows: list[tuple], spool: bool = True) -> bool:
    """첫 칸이 기사가 나온 때다."""
    rows = sorted(rows, key=lambda row: row[0])
    done = [await writer.insert(ARTICLES, list(year), spool=spool) for _, year in groupby(rows, key=lambda row: row[0].year)]
    return all(done)


async def refill() -> None:
    settings = load_settings()
    writer = Writer(settings)
    files = sorted(settings.spool_dir.glob(f"{ARTICLES}-*.jsonl"))
    total = 0
    for path in files:
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        for row in rows:
            for place in _TS_IDX[ARTICLES]:
                row[place] = datetime.fromisoformat(row[place])
        if not await insert(writer, rows, spool=False):
            raise SystemExit(f"멈춤: {path.name}을 넣지 못했어요. 파일은 그대로 있어요.")
        path.unlink()
        total += len(rows)
    log.info("=== 파일 %d개, %d건을 다시 넣었어요", len(files), total)


async def main(words: list[str]) -> None:
    settings = load_settings()
    naver, writer = NaverNews(settings), Writer(settings)
    saved = 0
    try:
        for query in [f"{company} {word}".strip() for company in COMPANIES for word in words or [""]]:
            found: dict[str, Article] = {}
            for sort in ("date", "sim"):
                for start in STARTS:
                    items = await search(naver, query, sort, start)
                    await asyncio.sleep(REQUEST_GAP)
                    found.update((item.link, item) for item in items)
                    if len(items) < PAGE:
                        break
            stored = await writer.existing_links(list(found.values()))
            new = sorted((item for item in found.values() if item.link not in stored), key=lambda item: (item.pub_ts, item.link))
            if new and not await insert(writer, [article_row(item, datetime.now(UTC)) for item in new]):
                log.warning("ClickHouse에 넣지 못해 파일로 뒀어요. 밤 23:40에 다시 넣어요")
            saved += len(new)
            oldest = min((item.pub_ts for item in found.values()), default=None)
            log.info("%s: 찾은 기사 %d건, 새로 넣은 것 %d건, 가장 오래된 것 %s", query, len(found), len(new), oldest and oldest.astimezone(KST).date())
        log.info("=== 모두 받았어요. 새 기사 %d건", saved)
    except QuotaExceeded:
        raise SystemExit("멈춤: 네이버가 오늘 한도를 넘었다고 해요(429). 내일 같은 명령을 다시 치세요.") from None
    except NaverError as error:
        raise SystemExit(f"멈춤: {error}. 같은 명령을 다시 치세요.") from None
    finally:
        await naver.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%m-%d %H:%M:%S")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(refill() if sys.argv[1:] == ["--refill"] else main(sys.argv[1:]))
