"""큐로 만든 시세 서버의 1분봉과 1분마다의 매수·매도 수량이 DB에 저장된 체결로 만든 것과 같은지 본다. 예전 수집기가 둘 다 보내는 동안에 쓴다.

    docker exec -i stock-market-server python - < compare.py

시세 서버는 켤 때만 그날 체결을 DB에서 읽는다. 그러니 장이 열리기 전에 켜 둬야 큐로 받은 것을 보게 된다.
봉의 거래량은 누적 거래량으로 구해서 체결이 몇 건 빠져도 같을 수 있다. 빠진 체결은 매수·매도 수량으로 찾는다.
"""

import json
import statistics
import time
import urllib.parse
import urllib.request

import numpy as np

from market_data import config as configuration
from market_data.history import History
from market_data.minute_bars import make_bars
from shared import clock

STOCKS = 200
SETTLE = 90  # DB에는 몇 초 늦게 들어가므로 끝난 지 이만큼 지난 봉만 견준다
SERVER = "http://127.0.0.1:18100"
NAMES = ("t", "open", "high", "low", "close", "volume")


def ask(path: str, **query: object) -> dict:
    with urllib.request.urlopen(f"{SERVER}{path}?{urllib.parse.urlencode(query)}", timeout=10) as answer:
        return json.load(answer)


def main() -> None:
    config = configuration.load()
    history = History(config, threads=1)
    now = clock.now()
    day = clock.today()
    begin = clock.day_start(day)
    until = (int(now) - SETTLE) // 60 * 60
    sql = "SELECT symbol, count() FROM ticks_trade WHERE ts >= toDateTime64({a:UInt32}, 3) AND ts < toDateTime64({b:UInt32}, 3) GROUP BY symbol ORDER BY count() DESC"
    found = history.client.query(sql, parameters={"a": begin, "b": begin + 86_400}).result_rows
    if not found:
        print(f"{day}: 저장된 체결이 없어요. 장이 열린 날에 돌려 주세요.")
        return
    half = STOCKS // 2
    codes = [code for code, _ in found[:half]] + [code for code, _ in found[half :: max(1, (len(found) - half) // half)]][:half]  # 많은 종목 반, 골고루 반
    same = wrong = 0
    same_sides = wrong_sides = missing = 0
    examples = []
    for i in range(0, len(codes), 50):
        for code, ticks in history.day_ticks(codes[i : i + 50], day).items():
            stored = make_bars(ticks["t"].astype("i8"), ticks["price"], ticks["volume"], ticks["cum_volume"], None)
            expected = {int(row["bar_close_time"]): tuple(int(row[name]) for name in NAMES[1:]) for row in stored if begin < row["bar_close_time"] <= until}
            served = {int(row[0]): tuple(int(value) for value in row[1:6]) for row in read_bars(code) if begin < row[0] <= until}
            for t in expected.keys() | served.keys():
                if expected.get(t) == served.get(t):
                    same += 1
                else:
                    wrong += 1
                    examples.append((code, t, expected.get(t), served.get(t)))
            sides = by_minute(ticks, until)
            told = {int(t): (buy, sell) for t, buy, sell in ask("/api/trade-stats", code=code)["by_minute"]["rows"] if t <= until and buy + sell}
            for t in sides.keys() | told.keys():
                stored_sides, told_sides = sides.get(t, (0, 0)), told.get(t, (0, 0))
                if stored_sides == told_sides:
                    same_sides += 1
                else:
                    wrong_sides += 1
                    missing += sum(stored_sides) - sum(told_sides)
    print(f"{time.strftime('%H:%M', time.gmtime(now + 32_400))} 종목 {len(codes)}개의 1분봉: 같음 {same}개, 다름 {wrong}개")
    print(f"1분마다의 매수·매도 수량: 같음 {same_sides}개, 다름 {wrong_sides}개 (큐 쪽에 모자란 주식 {missing}주)")
    for code, t, expected, served in examples[:10]:
        print(f"  {code} {time.strftime('%H:%M', time.gmtime(t + 32_400))} DB {expected} 시세 서버 {served}")
    lags = []
    for _ in range(20):
        last = ask("/api/market/state").get("last_tick_t")
        if last:
            lags.append(clock.now() - last)
        time.sleep(0.25)
    if lags:
        print(f"시세 서버의 마지막 체결은 보통 {statistics.median(lags):.1f}초 전 것")


def by_minute(ticks: np.ndarray, until: int) -> dict[int, tuple[int, int]]:
    """끝난 시각마다 (매수, 매도). 같은 체결이 두 번 저장됐으면 하나만 센다."""
    _, unique = np.unique(ticks["cum_volume"], return_index=True)
    ticks = ticks[unique]
    found: dict[int, tuple[int, int]] = {}
    for t, side, volume in zip((ticks["t"].astype("i8") // 60 * 60 + 60).tolist(), ticks["side"].tolist(), ticks["volume"].tolist(), strict=True):
        if t <= until and side:
            buy, sell = found.get(t, (0, 0))
            found[t] = (buy + volume, sell) if side == 1 else (buy, sell + volume)
    return found


def read_bars(code: str) -> list:
    return ask("/api/bars", code=code, interval="1m", count=1_000)["rows"]


main()
