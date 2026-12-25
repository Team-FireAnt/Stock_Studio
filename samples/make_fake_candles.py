"""연습용 가짜 1분 가격을 만든다. 실제 시세가 아니다.

실행: python samples/make_fake_candles.py
같은 코드로 다시 만들면 항상 같은 파일이 나온다.
"""

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
DAY = datetime(2026, 12, 19, tzinfo=KST)  # 토요일. 실제 시세와 헷갈리지 않게 장이 없는 날로 정했다.
TICK = 100  # 5만~20만 원 구간의 호가 단위
OUT = Path(__file__).parent

# (시각, 전날 종가 대비 %) 사이를 직선으로 잇고 작은 흔들림을 더한다.
STOCKS = {
    "000660": {  # SK하이닉스: 09:30부터 올라 3%를 넘긴다
        "prev_close": 100_000,
        "volume": 3_000,
        "path": [("08:00", 0.2), ("09:00", 0.5), ("09:30", 1.0), ("09:45", 3.6), ("10:30", 5.0),
                 ("13:00", 4.6), ("15:30", 4.2), ("20:00", 4.4)],
    },
    "042700": {  # 한미반도체: 뒤따라 오른 뒤 13시부터 떨어져 손절 구간이 나온다
        "prev_close": 80_000,
        "volume": 1_200,
        "path": [("08:00", 0.0), ("09:00", 0.1), ("09:45", 0.4), ("11:00", 4.0), ("13:00", 3.6),
                 ("14:00", -2.0), ("15:30", -1.6), ("20:00", -1.4)],
    },
}


def minute_of(text):
    hour, minute = text.split(":")
    return int(hour) * 60 + int(minute)


def session_of(minute):
    """거래가 없는 시간이면 None."""
    if minute_of("08:00") <= minute < minute_of("08:50"):
        return "pre"
    if minute_of("09:00") <= minute < minute_of("15:20") or minute == minute_of("15:30"):
        return "regular"  # 15:30은 종가가 한 번에 정해지는 거래
    if minute_of("15:40") <= minute < minute_of("20:00"):
        return "after"
    return None


def target_percent(path, minute):
    points = [(minute_of(time), percent) for time, percent in path]
    for (start, a), (end, b) in zip(points, points[1:]):
        if start <= minute <= end:
            return a + (b - a) * (minute - start) / (end - start)
    raise ValueError(minute)


def make_candles(code, stock):
    rng = random.Random(code)
    prev_close = stock["prev_close"]
    last = None
    for minute in range(minute_of("08:00"), minute_of("20:00")):
        session = session_of(minute)
        if session is None:
            continue
        if session != "regular" and rng.random() < 0.15:
            continue  # 거래가 없던 1분은 줄을 만들지 않는다
        target = prev_close * (1 + target_percent(stock["path"], minute) / 100)
        close = round((target + rng.gauss(0, TICK)) / TICK) * TICK
        if session == "regular" and rng.random() < 0.03:
            close += TICK // 2  # 중간가 체결: 호가 단위에 맞지 않지만 정상이다
        closing_auction = minute == minute_of("15:30")
        opening = close if last is None or closing_auction else last
        spread = 0 if closing_auction else 1
        high = max(opening, close) + spread * rng.randint(0, 2) * TICK
        low = min(opening, close) - spread * rng.randint(0, 2) * TICK
        size = 1.0 if session == "regular" else 0.1
        if minute < minute_of("09:10") and session == "regular" or closing_auction:
            size = 4.0
        volume = max(1, int(stock["volume"] * size * rng.uniform(0.5, 1.5)))
        last = close
        yield {
            "code": code,
            "time": (DAY + timedelta(minutes=minute)).isoformat(),
            "bar_close_time": (DAY + timedelta(minutes=minute + 1)).isoformat(),
            "session": session,
            "open": opening,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
            "prev_close": prev_close,
        }


def write_tsv(path, candles):
    """Alchemy VM이 바로 읽는 모양. 시각은 Unix 초다."""
    columns = ["bar_open_time", "bar_close_time", "open", "high", "low", "close", "volume",
               "prev_day_close", "stock.ticker"]
    rows = ["\t".join(columns)]
    for candle in candles:
        start = int(datetime.fromisoformat(candle["time"]).timestamp())
        end = int(datetime.fromisoformat(candle["bar_close_time"]).timestamp())
        rows.append("\t".join(str(value) for value in [
            start, end, candle["open"], candle["high"], candle["low"], candle["close"],
            candle["volume"], candle["prev_close"], candle["code"]]))
    path.write_text("\n".join(rows) + "\n", encoding="utf-8", newline="\n")


def main():
    everything = []
    for code, stock in STOCKS.items():
        candles = list(make_candles(code, stock))
        write_tsv(OUT / f"fake-{code}.tsv", candles)
        everything += candles
    everything.sort(key=lambda candle: (candle["time"], candle["code"]))
    lines = [json.dumps(candle, ensure_ascii=False) for candle in everything]
    (OUT / "fake-candles.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(everything)}줄을 만들었어요.")


if __name__ == "__main__":
    main()
