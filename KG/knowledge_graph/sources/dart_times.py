"""DART의 날짜별 공시 목록에서 공시가 나온 시각을 읽는다 (검증 1).

로그인 없이 보는 코스피와 코스닥의 목록이다. 시각은 분까지만 적혀 있다.
임원과 대주주의 지분 보고서는 이 목록에 없다.
"""

import re
import time as timer
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, time
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import urlopen

from knowledge_graph.errors import CollectorError

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 주소를 주면 그 페이지의 글을 돌려준다
type PageReader = Callable[[str], str]


def read_listed_times(read_page: PageReader, day: date) -> dict[str, time]:
    """그날 나온 공시의 접수번호마다 나온 시각. 쉬는 날이면 비어 있다.

    목록에 적힌 수와 읽은 수가 다르면 CollectorError다. 빠진 것을 "시각을
    못 찾은 공시"로 잘못 세지 않는다.
    """
    times: dict[str, time] = {}
    for market in _MARKETS:
        times |= _read_market(read_page, market, day)
    return times


def create_page_reader() -> PageReader:
    """앞의 물음에서 0.4초가 지나야 다음을 묻는다.

    거절당하면 CollectorError로 멈춘다. 답이 오다 끊긴 것은 1분 쉬고 한 번만
    다시 묻는다.
    """
    asked_at = -_PAUSE_SECONDS

    def read_page(url: str) -> str:
        nonlocal asked_at
        timer.sleep(max(0, asked_at + _PAUSE_SECONDS - timer.monotonic()))
        asked_at = timer.monotonic()
        with urlopen(url, timeout=_TIMEOUT_SECONDS) as response:
            return response.read().decode("utf-8")

    def read_page_again(url: str) -> str:
        try:
            return read_page(url)
        except HTTPError as error:
            raise _create_error(url, error) from error
        except (OSError, HTTPException):
            timer.sleep(_REST_SECONDS)
        try:
            return read_page(url)
        except (OSError, HTTPException) as error:
            raise _create_error(url, error) from error

    return read_page_again


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_MARKETS = ("mainY", "mainK")
_URL = (
    "https://dart.fss.or.kr/dsac001/{market}.do"
    "?selectDate={day:%Y.%m.%d}&currentPage={number}"
)
_PAUSE_SECONDS = 0.4
_REST_SECONDS = 60
_TIMEOUT_SECONDS = 30
_COUNTS = re.compile(r"\[\d+/(\d+)\]\s*\[총 ([\d,]+)건\]")
_NOTHING = "검색된 자료가 없습니다"
_ROW = re.compile(
    r"<tr>\s*<td>\s*(\d{2}:\d{2})\s*</td>.*?rcpNo=(\d{14})", re.DOTALL
)


def _create_error(url: str, error: Exception) -> CollectorError:
    return CollectorError(f"{url}: expected a page but got {error}")


@dataclass(frozen=True)
class _ListPage:
    """`total`은 이 페이지가 아니라 그날 그 시장의 공시 수다."""

    page_count: int
    total: int
    times: dict[str, time]


def _read_market(
    read_page: PageReader, market: str, day: date
) -> dict[str, time]:
    first = _read_list_page(read_page, market, day, 1)
    times = dict(first.times)
    for number in range(2, first.page_count + 1):
        times |= _read_list_page(read_page, market, day, number).times
    if len(times) != first.total:
        raise CollectorError(
            f"{market} {day}: expected {first.total} disclosures "
            f"but read {len(times)}"
        )
    return times


def _read_list_page(
    read_page: PageReader, market: str, day: date, number: int
) -> _ListPage:
    url = _URL.format(market=market, day=day, number=number)
    text = read_page(url)
    counts = _COUNTS.search(text)
    if counts is None:
        if _NOTHING in text:
            return _ListPage(1, 0, {})
        raise CollectorError(f"{url}: expected a list but got another page")
    return _ListPage(
        page_count=int(counts[1]),
        total=int(counts[2].replace(",", "")),
        times={
            disclosure_id: time.fromisoformat(written)
            for written, disclosure_id in _ROW.findall(text)
        },
    )
