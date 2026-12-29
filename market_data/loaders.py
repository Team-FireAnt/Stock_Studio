"""재생기, 장중 봉, 전략이 봉과 호가를 읽어 오는 함수"""

import json
from datetime import date, datetime
from pathlib import Path

from candles import read_candles, read_finished_candles, read_forming_candles
from orderbook import read_orderbooks

SAMPLES = Path(__file__).parent.parent / "samples"


def load_from_samples(day: date, codes: list[str]) -> list[dict]:
    path = SAMPLES / f"{day:%Y%m%d}-candles.jsonl"
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as lines:
        return [candle for candle in map(json.loads, lines) if candle["code"] in codes]


def load_from_server(day: date, codes: list[str]) -> list[dict]:
    return list(read_candles(day, 1, codes))


def load_finished_from_server(opened: datetime, codes: list[str]) -> list[dict]:
    return list(read_finished_candles(opened, codes))


def load_forming_from_server(since: datetime, codes: list[str]) -> list[dict]:
    return list(read_forming_candles(since, codes))


def load_orderbooks_from_server(since: datetime, codes: list[str]) -> list[dict]:
    return list(read_orderbooks(since, codes))
