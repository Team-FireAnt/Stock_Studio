"""기간마다 다른 곳에 있는 가격을 3시 30분 종가 하나로 잇는다. (검증 15, 16)

지수는 3시 30분에 멈춘다. 저녁 8시 가격과 비교하면 저녁에 움직인 만큼
틀린다.
"""

from datetime import date

from knowledge_graph.price_reaction.price_files import (
    DailyBar,
    MinuteClose,
    RawPrices,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 이날부터 받아 둔 KRX만의 일봉을 쓴다. 그 앞은 저녁 거래가 없었다.
KRX_START = date(2025, 2, 1)
# KRX도 저녁 8시까지 거래하기 시작한 날.
MINUTE_START = date(2026, 9, 14)


def create_regular_closes(prices: RawPrices) -> dict[date, float]:
    """거래가 없던 날과 3시 30분 가격을 모르는 날은 넣지 않는다."""
    closes: dict[date, float] = {}
    for day, bar in prices.daily_bars.items():
        close = _find_close(prices, day, bar)
        if close is not None and close > 0:
            closes[day] = close
    return closes


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# LS증권의 일봉과 1분봉은 같은 가격도 아주 조금 다를 때가 있다.
_SAME_PRICE_GAP = 0.01


def _find_close(
    prices: RawPrices, day: date, bar: DailyBar
) -> float | None:
    # 거래 정지된 날에도 앞날 가격이 적힌 봉이 올 수 있다.
    if bar.volume <= 0:
        return None
    if day < KRX_START:
        return bar.close
    if day < MINUTE_START:
        return prices.krx_closes.get(day)
    minute = prices.minute_closes.get(day)
    return None if minute is None else _adjust_close(minute, bar)


def _adjust_close(minute: MinuteClose, bar: DailyBar) -> float:
    """일봉은 액면분할 뒤 기준으로 고쳐져 있고 1분봉은 그대로다."""
    ratio = bar.close / minute.last_close
    if abs(ratio - 1) <= _SAME_PRICE_GAP:
        return minute.regular_close
    return minute.regular_close * ratio
