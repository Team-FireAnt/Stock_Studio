"""ClickHouse의 하루 봉과 상장 주식 수를 읽는다 (검증 4).

`candles_day`, `candles_minute`, `stock_info`는 시세 쪽이 채운다. 표가 아직 없으면 자료가 없는
것으로 답해, 받는 쪽이 0이 아니라 "모름"이라고 하게 한다.
"""

import urllib.error
import urllib.parse
import urllib.request
from datetime import date

import numpy as np

from knowledge_graph.errors import PriceError
from knowledge_graph.prices.daily_prices import DailyPrices
from knowledge_graph.settings import ClickhouseSettings

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class ClickhousePrices:
    def __init__(self, settings: ClickhouseSettings) -> None:
        self._settings = settings

    def read_daily(self, first: date, last: date) -> DailyPrices:
        """ClickHouse가 답하지 않으면 PriceError다."""
        answer = self._ask(
            _DAILY_QUERY,
            {"param_first": first.isoformat(), "param_last": last.isoformat()},
        )
        return _create_prices(np.frombuffer(answer, _DAILY_ROW))

    def read_listed_shares(self) -> dict[str, int]:
        """지금의 주식 수다. 그날의 주식 수는 시세 쪽에도 없다."""
        rows = np.frombuffer(self._ask(_SHARES_QUERY, {}), _SHARES_ROW)
        return {code.decode(): shares for code, shares in rows.tolist()}

    def read_evening_codes(self) -> frozenset[str]:
        """KRX는 9시 전에 열지 않아서, 그때 거래된 것은 넥스트레이드의 것이다."""
        rows = np.frombuffer(self._ask(_EVENING_QUERY, {}), _EVENING_ROW)
        return frozenset(code.decode() for (code,) in rows.tolist())

    def _ask(self, query: str, parameters: dict[str, str]) -> bytes:
        settings = self._settings
        names = urllib.parse.urlencode(
            {"database": settings.database, **parameters}
        )
        request = urllib.request.Request(
            f"http://{settings.host}:{settings.port}/?{names}",
            data=query.encode(),
            headers={
                "X-ClickHouse-User": settings.user,
                "X-ClickHouse-Key": settings.password,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=_TIMEOUT) as answer:
                return answer.read()
        except urllib.error.HTTPError as error:
            return _read_failure(error)
        except OSError as error:
            raise PriceError(
                f"ClickHouse: expected an answer but got {error}"
            ) from error


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_TIMEOUT = 20
# 모든 칸의 크기가 같아서 받은 그대로 배열로 읽을 수 있다
_DAILY_QUERY = """
SELECT toFixedString(code, 12), toInt32(day), close,
       ifNull(prev_close, 0), volume, traded_value
FROM candles_day FINAL
WHERE day BETWEEN {first:Date} AND {last:Date}
FORMAT RowBinary
"""
_DAILY_ROW = np.dtype(
    [
        ("code", "S12"),
        ("day", "<i4"),
        ("close", "<i8"),
        ("prev_close", "<i8"),
        ("volume", "<i8"),
        ("traded_value", "<i8"),
    ]
)
_SHARES_QUERY = """
SELECT toFixedString(code, 12), toInt64(assumeNotNull(listed_shares))
FROM stock_info FINAL
WHERE listed_shares > 0
FORMAT RowBinary
"""
_SHARES_ROW = np.dtype([("code", "S12"), ("listed_shares", "<i8")])
# KRX가 저녁 장을 열기 바로 앞의 두 주. 1분봉이 처음 있는 2026년 1월부터 모두
# 보아도 같은 종목이다(2027-01-02 확인).
_EVENING_QUERY = """
SELECT DISTINCT toFixedString(code, 12)
FROM candles_minute
WHERE time >= toDateTime('2026-09-01 00:00:00', 'Asia/Seoul')
  AND time < toDateTime('2026-09-14 00:00:00', 'Asia/Seoul')
  AND toHour(time, 'Asia/Seoul') < 9 AND volume > 0
FORMAT RowBinary
"""
_EVENING_ROW = np.dtype([("code", "S12")])
_NO_TABLE = "UNKNOWN_TABLE"


def _read_failure(error: urllib.error.HTTPError) -> bytes:
    """표가 없는 것만 자료가 없는 것으로 친다. 나머지는 에러다."""
    text = error.read().decode(errors="replace")
    if _NO_TABLE in text:
        return b""
    raise PriceError(f"ClickHouse: expected rows but got {text[:200]!r}")


def _create_prices(rows: np.ndarray) -> DailyPrices:
    days, day_places = np.unique(rows["day"], return_inverse=True)
    codes, code_places = np.unique(rows["code"], return_inverse=True)
    shape = (len(days), len(codes))
    changes, traded_values, closes = np.full((3, *shape), np.nan)
    is_traded = (rows["prev_close"] > 0) & (rows["volume"] > 0)
    previous = np.where(is_traded, rows["prev_close"], 1)
    change = (rows["close"] / previous - 1) * 100
    changes[day_places, code_places] = np.where(is_traded, change, np.nan)
    traded_values[day_places, code_places] = rows["traded_value"]
    closes[day_places, code_places] = rows["close"]
    return DailyPrices(
        days=tuple(days.astype("datetime64[D]").tolist()),
        codes=tuple(code.decode() for code in codes.tolist()),
        changes=changes,
        traded_values=traded_values,
        closes=closes,
    )
