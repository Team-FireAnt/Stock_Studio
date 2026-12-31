"""체결 한 건과 큐에 넣는 모양(명세 1번의 16칸)."""

from __future__ import annotations

from typing import NamedTuple

FORMAT = "1"
FIELDS = ("v", "symbol", "ts", "recv_ts", "venue", "price", "volume", "side", "cum_volume", "sell_n", "buy_n", "sell_vol", "buy_vol", "value", "change", "key_id")

UNKNOWN, BUY, SELL = "unknown", "buy", "sell"
SIDE_NUMBERS = {UNKNOWN: 0, BUY: 1, SELL: 2}  # ticks_trade.side의 Enum8 값
SIDES = (UNKNOWN, BUY, SELL)


class Tick(NamedTuple):
    """시각은 ts가 거래소 체결 시각(Unix 초), recv_ts가 받은 시각(Unix 마이크로초)이다. value와 change는 모르면 None이다."""

    symbol: str
    ts: int
    recv_ts: int
    venue: str
    price: int
    volume: int
    side: str
    cum_volume: int
    sell_n: int | None
    buy_n: int | None
    sell_vol: int | None
    buy_vol: int | None
    value: int | None  # 그날 누적 거래대금(백만 원). 채운 체결은 모른다
    change: int | None
    key_id: str

    @property
    def before(self) -> int:
        """이 체결 바로 앞까지의 누적 거래량."""
        return self.cum_volume - self.volume

    @property
    def has_place(self) -> bool:
        """하루의 어디인지 아는 체결. 누적 거래량이나 수량이 0이면 봉에도, 구멍에도 넣을 자리가 없다."""
        return self.cum_volume > 0 and self.volume > 0

    @property
    def count(self) -> int:
        """그날의 누적 체결 건수."""
        return (self.sell_n or 0) + (self.buy_n or 0)


class QueueError(ValueError):
    """큐의 메시지가 약속한 모양이 아니다."""


def to_fields(tick: Tick) -> dict[str, str | int]:
    """모르는 값은 빈 글자로 적는다. 0과 가리기 위해서다."""
    values = ("" if value is None else value for value in tick)
    return dict(zip(FIELDS, (FORMAT, *values), strict=True))


_KEYS = [name.encode() for name in FIELDS]


def from_fields(raw: list[bytes]) -> Tick:
    """raw는 [칸, 값, 칸, 값, …]. 칸이 늘거나 순서가 바뀌어도 읽는다."""
    values = raw[1::2] if raw[0:32:2] == _KEYS else _reorder(raw)
    if values[0] != b"1":
        raise QueueError(f"expected message format 1 but got {values[0]!r}")
    return Tick(
        values[1].decode(), int(values[2]), int(values[3]), values[4].decode(), int(values[5]), int(values[6]), values[7].decode(), int(values[8]),
        _number(values[9]), _number(values[10]), _number(values[11]), _number(values[12]), _number(values[13]), _number(values[14]), values[15].decode(),
    )  # fmt: skip


def _reorder(raw: list[bytes]) -> list[bytes]:
    found = dict(zip(raw[0::2], raw[1::2], strict=True))
    try:
        return [found[key] for key in _KEYS]
    except KeyError as error:
        raise QueueError(f"missing field {error.args[0]!r} in queue message") from None


def _number(value: bytes) -> int | None:
    return int(value) if value else None
