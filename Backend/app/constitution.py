"""거래 헌법. 어떤 주문도 어길 수 없는 한도 다섯 가지(FE-MY-03).

엄격하게 바꾸면 바로, 느슨하게 바꾸면 다음 거래일부터 적용한다. 파는 주문은 막지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from app import config, db, events
from app.errors import bad_input
from app.korean import particle
from shared import clock, market_calendar

RULES = ("daily_buy", "daily_loss", "order_amount", "stock_weight_pct", "repeat_seconds")
_BOUNDS = {
    "daily_buy": (1, 10**12),
    "daily_loss": (1, 10**12),
    "order_amount": (1, 10**12),
    "stock_weight_pct": (0.1, 100),
    "repeat_seconds": (0, 86_400),
}
_NAMES = {
    "daily_buy": "하루 매수 한도",
    "daily_loss": "하루 손실 한도",
    "order_amount": "한 번 주문 금액",
    "stock_weight_pct": "종목 비중",
    "repeat_seconds": "되풀이 주문 시간",
}

Limits = dict[str, Any]


@dataclass(frozen=True)
class Usage:
    """한도를 얼마나 썼는지. 금액은 원이다."""

    daily_buy: int  # 오늘 산 금액과 기다리는 매수 주문의 금액
    daily_loss: int  # 오늘 손익이 손실이면 그 크기, 이익이면 0
    total: int  # 계좌의 총 평가 금액
    stock_amount: int  # 이 종목의 평가 금액과 기다리는 매수 주문의 금액
    repeated_seconds_ago: float | None  # 똑같은 매수를 마지막으로 낸 뒤 지난 시간. 낸 적이 없으면 None


@dataclass(frozen=True)
class Block:
    rule: str
    message: str


def find_block(limits: Limits, usage: Usage, amount: int, stock_name: str) -> Block | None:
    """이 매수를 막는 규칙. 막지 않으면 None."""
    loss, order, buy = limits.get("daily_loss"), limits.get("order_amount"), limits.get("daily_buy")
    weight, repeat = limits.get("stock_weight_pct"), limits.get("repeat_seconds")
    if loss is not None and usage.daily_loss >= loss:
        return Block("daily_loss", f"오늘 손실이 하루 손실 한도 {loss:,}원에 닿아서 오늘은 새로 살 수 없고, 파는 주문만 낼 수 있어요.")
    if repeat and usage.repeated_seconds_ago is not None and usage.repeated_seconds_ago < repeat:
        wait = max(1, round(repeat - usage.repeated_seconds_ago))
        return Block("repeat_seconds", f"똑같은 주문을 방금 내서 막았으니, 더 사려면 {wait}초 뒤에 다시 주문해 주세요.")
    if order is not None and amount > order:
        return Block("order_amount", f"한 번에 {order:,}원까지만 주문하게 정해 두어서 {amount:,}원 주문은 막았으니 수량을 줄여 주세요.")
    if buy is not None and usage.daily_buy + amount > buy:
        left = max(0, buy - usage.daily_buy)
        advice = "수량을 줄여 주세요" if left else "다음 거래일에 다시 주문해 주세요"
        return Block("daily_buy", f"하루 매수 한도가 {left:,}원 남아서 {amount:,}원 주문은 막았으니 {advice}.")
    if weight is not None:
        after = (usage.stock_amount + amount) / usage.total * 100 if usage.total > 0 else 100.0
        if after > weight:
            return Block(
                "stock_weight_pct",
                f"이 주문을 더하면 {particle(stock_name, '이', '가')} 계좌의 {after:.1f}%가 되어"
                f" 종목 비중 한도 {weight:g}%를 넘으니 수량을 줄여 주세요.",
            )
    return None


def check_limits(changes: Any) -> Limits:
    """화면이 보낸 한도를 살핀다. null은 그 한도를 두지 않는다는 뜻이다."""
    if not isinstance(changes, dict) or not changes:
        raise bad_input("바꿀 한도를 하나 이상 적어 주세요.")
    checked: Limits = {}
    for name, number in changes.items():
        if name not in _BOUNDS:
            raise bad_input("모르는 한도가 들어 있어요. 화면을 새로 고친 뒤 다시 해 주세요.")
        low, high = _BOUNDS[name]
        whole_only = name != "stock_weight_pct"
        if number is None:
            checked[name] = None
            continue
        is_number = isinstance(number, (int, float)) and not isinstance(number, bool)
        if not is_number or not low <= number <= high or (whole_only and number != int(number)):
            kind = "정수로" if whole_only else "숫자로"
            raise bad_input(f"{particle(_NAMES[name], '은', '는')} {low:,}부터 {high:,} 사이의 {kind} 적어 주세요.")
        checked[name] = int(number) if whole_only else number
    return checked


def split_changes(current: Limits, changes: Limits) -> tuple[Limits, Limits]:
    """바로 적용할 것과 다음 거래일부터 적용할 것으로 나눈다."""
    now, later = {}, {}
    for name, number in changes.items():
        if number == current.get(name) or _is_stricter(name, number, current.get(name)):
            now[name] = number
        else:
            later[name] = number
    return now, later


def _is_stricter(name: str, number: float | None, than: float | None) -> bool:
    if number is None:
        return False
    if than is None:
        return True
    # 되풀이 주문 시간은 길수록 더 오래 막으므로 큰 것이 엄격하다.
    return number > than if name == "repeat_seconds" else number < than


# --- 저장 ---


async def loss_limits(conn: db.Connection, user_ids: list[int]) -> dict[int, int | None]:
    """사람마다 지금 적용되는 하루 손실 한도. 여러 사람을 자주 볼 때 쓴다."""
    day = market_calendar.latest_trading_day(clock.now())
    limits = dict.fromkeys(user_ids, config.DEFAULT_LIMITS["daily_loss"])
    for row in await db.many(conn, "SELECT user_id, limits, pending, pending_from FROM constitutions WHERE user_id = ANY(%s)", (user_ids,)):
        now = row["limits"] | (row["pending"] if row["pending"] and row["pending_from"] <= day else {})
        limits[row["user_id"]] = now.get("daily_loss")
    return limits


async def note_loss_alert(conn: db.Connection, user_id: int) -> bool:
    """하루 손실 한도에 닿았다고 오늘 처음 알리는 것이면 참."""
    await read(conn, user_id)
    row = await db.one(
        conn,
        "UPDATE constitutions SET loss_alerted = %(today)s WHERE user_id = %(user)s AND loss_alerted IS DISTINCT FROM %(today)s RETURNING user_id",
        {"user": user_id, "today": clock.today()},
    )
    return row is not None


async def read(conn: db.Connection, user_id: int, *, lock: bool = False) -> db.Row:
    """지금 적용되는 한도. 날이 바뀌었으면 미뤄 둔 것을 먼저 더한다."""
    await conn.execute(
        "INSERT INTO constitutions (user_id, limits) VALUES (%s, %s) ON CONFLICT DO NOTHING",
        (user_id, db.json_value(config.DEFAULT_LIMITS)),
    )
    suffix = " FOR UPDATE" if lock else ""
    row = await db.one(conn, f"SELECT * FROM constitutions WHERE user_id = %s{suffix}", (user_id,))
    assert row is not None
    day = market_calendar.latest_trading_day(clock.now())
    if row["pending"] and row["pending_from"] <= day:
        # 둘이 함께 읽어도 한 번만 더하도록 조건을 DB가 다시 보게 한다.
        await conn.execute(
            "UPDATE constitutions SET limits = limits || pending, pending = NULL, pending_from = NULL"
            " WHERE user_id = %s AND pending_from <= %s",
            (user_id, day),
        )
        row = await db.one(conn, "SELECT * FROM constitutions WHERE user_id = %s", (user_id,))
        assert row is not None
    return row


async def change(conn: db.Connection, user_id: int, changes: Any) -> db.Row:
    checked = check_limits(changes)
    row = await read(conn, user_id, lock=True)
    now, later = split_changes(row["limits"], checked)
    pending = {name: number for name, number in (row["pending"] or {}).items() if name not in checked} | later
    updated = await db.one(
        conn,
        "UPDATE constitutions SET limits = limits || %s, pending = %s, pending_from = %s WHERE user_id = %s RETURNING *",
        (
            db.json_value(now),
            db.json_value(pending) if pending else None,
            market_calendar.next_trading_day(clock.today()) if pending else None,
            user_id,
        ),
    )
    assert updated is not None
    await events.publish(conn, "constitution", user=user_id)
    return updated


async def note_block(
    conn: db.Connection, *, user_id: int, code: str, name: str, shares: int, price: int | None, block: Block, source: str,
    live_id: str | None,
) -> None:
    await conn.execute(
        "INSERT INTO blocked_orders (user_id, day, t, code, name, shares, price, rule, message, source, live_id)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (user_id, clock.today(), clock.now(), code, name, shares, price, block.rule, block.message, source, live_id),
    )


async def blocked_on(conn: db.Connection, user_id: int, day: date) -> list[db.Row]:
    return await db.many(
        conn, "SELECT * FROM blocked_orders WHERE user_id = %s AND day = %s ORDER BY id DESC LIMIT 200", (user_id, day)
    )
