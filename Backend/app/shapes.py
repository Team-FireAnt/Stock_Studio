"""저장된 것을 화면이 받는 모양으로 바꾼다(Frontend 명세 8.2, interfaces 4장).

바깥으로 나가는 모양은 모두 이 파일에 있다. 모양이 바뀌면 여기만 고친다. DB나 다른 서버를 부르지 않는다.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from itertools import groupby
from typing import Any

from app import constitution
from app.accounts import Snapshot
from app.assistant.ask import AskAnswer
from app.assistant.chat import ChatAnswer
from app.clients.market import Quote
from app.korean import clock_text
from app.money import Lot, percent
from app.trades import Trade
from shared import clock, tick_size

Json = dict[str, Any]
Row = Mapping[str, Any]


def _seconds(t: float | None) -> int | None:
    return None if t is None else int(t)


def _rounded(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(value, digits)


# --- 회원, 전략, 알림 ---


def user(row: Row | None) -> Json | None:
    if row is None:
        return None
    return {"id": row["id"], "email": row["email"], "nickname": row["nickname"], "created": _seconds(row["created"])}


def strategy(row: Row) -> Json:
    return {name: row[name] for name in ("id", "name", "source", "created", "updated")}


def alert(row: Row) -> Json:
    return {name: row[name] for name in ("id", "kind", "title", "body", "link", "read")} | {"t": _seconds(row["t"])}


# --- 계좌와 주문 ---


def account(snapshot: Snapshot) -> Json:
    row = snapshot.account
    total = snapshot.total
    return {
        "kind": row["kind"],
        "broker": row["broker"],
        "t": _seconds(clock.now()),
        "start_cash": row["start_cash"],
        "cash": row["cash"],
        "orderable_cash": max(0, snapshot.orderable_cash),
        "stock_value": snapshot.stock_value,
        "total": total,
        "pnl": {"today": snapshot.today, "unrealized": snapshot.unrealized, "realized": row["realized"]},
        "holdings": [
            holding(code, lot, snapshot.quotes.get(code), snapshot.orderable_shares(code), total)
            for code, lot in snapshot.holdings.items()
        ],
    }


def holding(code: str, lot: Lot, quote: Quote | None, orderable_shares: int, total: int | None) -> Json:
    price = quote.price if quote else None
    value = None if price is None else price * lot.shares
    basis = lot.cost + lot.buy_fee
    pnl = None if value is None else value - basis
    return {
        "code": code,
        "name": quote.name if quote else code,
        "shares": lot.shares,
        "orderable_shares": orderable_shares,
        "avg_price": _rounded(lot.average),
        "price": price,
        "value": value,
        "pnl": pnl,
        "pnl_pct": None if pnl is None else _rounded(percent(pnl, basis)),
        "weight_pct": None if value is None or not total else _rounded(percent(value, total)),
    }


def order(row: Row, fills: Iterable[Row]) -> Json:
    filled = row["filled_shares"]
    return {
        **{name: row[name] for name in ("id", "code", "name", "side", "order_type", "limit_price", "trigger_price", "shares")},
        "filled_shares": filled,
        "avg_price": _rounded(row["filled_amount"] / filled) if filled else None,
        "status": row["status"],
        "ordered_t": _seconds(row["ordered_t"]),
        "updated_t": _seconds(row["updated_t"]),
        "filled_t": _seconds(row["filled_t"]),
        "fee": row["fee"],
        "tax": row["tax"],
        "fills": [{"t": _seconds(fill["t"]), "price": fill["price"], "shares": fill["shares"]} for fill in fills],
        "source": row["source"],
        "strategy_name": row["strategy_name"],
        "live_id": row["live_id"],
        "account": row["account_kind"],
        "reason": row["reason"],
    }


def limits(row: Row, snapshot: Snapshot, blocked: Iterable[Row]) -> Json:
    """거래 헌법"""
    pending = row["pending"]
    return {
        "limits": {name: row["limits"].get(name) for name in constitution.RULES},
        "pending": {"limits": pending, "from": row["pending_from"].isoformat()} if pending else None,
        "used": {"daily_buy": snapshot.bought_today, "daily_loss": snapshot.loss_today},
        "blocked": [
            {name: item[name] for name in ("code", "name", "shares", "price", "rule", "message", "source")} | {"t": _seconds(item["t"])}
            for item in blocked
        ],
    }


def connection(row: Row, brokers: Iterable[Any]) -> Json:
    """계좌 연결. `available`과 `note`는 8.2에 없는 칸이다. 아직 연결할 수 없는 증권사를 솔직하게 알린다."""
    return {
        "kind": row["kind"],
        "broker": row["broker"],
        "connected_t": _seconds(row["connected_t"]),
        "brokers": [
            {
                "id": broker.id,
                "name": broker.name,
                "available": broker.available,
                "note": broker.note,
                "fields": [{"key": field.key, "label": field.label, "secret": field.secret} for field in broker.fields],
            }
            for broker in brokers
        ],
    }


# --- 백테스트 ---


def backtest(row: Row, *, queue_ahead: int | None, result: Json | None) -> Json:
    """`result`는 목록이면 `{"summary": …}`, 하나를 읽을 때는 전체다."""
    return {
        "id": row["id"],
        "name": row["name"],
        "created": _seconds(row["created"]),
        "request": row["request"],
        "result": result,
        **backtest_progress(row, queue_ahead=queue_ahead),
    }


def backtest_json(row: Row, *, queue_ahead: int | None, result: bytes) -> bytes:
    """`backtest`를 JSON으로 적은 것. 이미 JSON인 전체 결과를 해석하지 않고 그대로 끼운다.

    자주 사고파는 전략의 결과는 수십 MB라, 해석했다가 다시 적으면 그동안 서버가 멈춘다.
    """
    rest = backtest(row, queue_ahead=queue_ahead, result=None)
    del rest["result"]
    text = json.dumps(rest, ensure_ascii=False, separators=(",", ":")).encode()
    return b"".join((text.removesuffix(b"}"), b',"result":', result, b"}"))


def backtest_progress(row: Row, *, queue_ahead: int | None) -> Json:
    """줄에 서 있을 때도 "running"이다. 앞에 남은 수로 가린다."""
    is_waiting = row["status"] == "waiting"
    return {
        "status": "running" if is_waiting else row["status"],
        "progress": 1.0 if row["status"] == "done" else round(row["progress"], 4),
        "queue_ahead": queue_ahead if is_waiting else None,
        "error": row["error"],
    }


def summary(values: Mapping[str, Any]) -> Json:
    """성과 숫자. 비율은 소수 둘째 자리까지 준다."""
    return {name: _rounded(value) if isinstance(value, float) else value for name, value in values.items()}


def trade(number: int, item: Trade, market_buy_pct: float | None = None, market_sell_pct: float | None = None) -> Json:
    return {
        "no": number,
        "code": item.code,
        "shares": item.shares,
        "buy_t": item.buy_t,
        "buy_price": _rounded(item.buy_price),
        "sell_t": item.sell_t,
        "sell_price": _rounded(item.sell_price),
        "exit": item.exit,
        "pnl": item.pnl,
        "pnl_pct": _rounded(item.pnl_pct),
        "cost": item.cost,
        "market_buy_pct": _rounded(market_buy_pct),
        "market_sell_pct": _rounded(market_sell_pct),
    }


# --- 켜 둔 매매 전략 ---


def live(row: Row, waiting: Iterable[Row], stopped_since: float | None) -> Json:
    """`stopped_since`는 전략 실행 프로그램이 답하지 않기 시작한 때. 시세가 끊긴 것처럼 판단이 멈춰 있으므로 같은 칸으로도 알린다."""
    silent_since = row["no_data_since"] or stopped_since
    return {
        "id": row["id"],
        "name": row["name"],
        "state": row["state"],
        "started_t": _seconds(row["started_t"]),
        "ended_t": _seconds(row["ended_t"]),
        "judged_t": row["judged_t"],
        "no_data_since": _seconds(silent_since),
        "ended": row["ended"],
        "request": row["request"],
        "conditions": row["conditions"],
        "pending_orders": [_live_order(item, item["shares"] - item["filled_shares"]) for item in waiting],
        "errors": [] if stopped_since is None else [
            f"{clock_text(stopped_since)}부터 전략을 돌리는 프로그램이 답하지 않아서 판단하지 못하고 있어요. 다시 켜지면 이어서 판단해요."
        ],
    }


def live_orders(row: Row, fills: Sequence[Row], trade_no: int | None) -> list[Json]:
    """매매 전략의 주문을 백테스트 결과의 `orders`와 같은 모양으로 바꾼다.

    그 모양은 체결된 때와 가격을 하나만 담는다. 그래서 여러 1분봉에 나눠 체결된 주문은 봉마다 한 줄로 나누고,
    체결되지 않은 나머지가 있으면 한 줄을 더한다(FE-OPEN-16을 정하기 전까지).
    """
    lines = []
    for bar_t, group in groupby(sorted(fills, key=lambda fill: fill["bar_t"]), key=lambda fill: fill["bar_t"]):
        items = list(group)
        shares = sum(item["shares"] for item in items)
        lines.append(
            _live_order(row, shares)
            | {
                "filled_t": bar_t,
                "price": _rounded(sum(item["price"] * item["shares"] for item in items) / shares),
                "fee": sum(item["fee"] for item in items),
                "tax": sum(item["tax"] for item in items),
                "trade_no": trade_no,
            }
        )
    left = row["shares"] - row["filled_shares"]
    if left:
        lines.append(_live_order(row, left) | {"unfilled": row["unfilled"]} | _near_prices(row))
    return lines


def _near_prices(row: Row) -> Json:
    """호가 단위에 맞지 않아 내지 않은 지정가의 바로 아래와 위의 맞는 가격(FE-RUN-13)."""
    if row["unfilled"] != "invalid_price":
        return {}
    below, _ = tick_size.near_prices(row["limit_price"])
    return {"near_prices": [below, below + tick_size.tick_size(below)]}  # 원 아래를 버리고 저장해서, 저장한 값은 맞는 가격일 수도 있다


def _live_order(row: Row, shares: int) -> Json:
    return {
        "id": row["id"],
        "live_id": row["live_id"],
        "strategy_name": row["strategy_name"],
        "code": row["code"],
        "side": row["side"],
        "shares": shares,
        "reason": row["order_reason"],
        "order_type": row["order_type"],
        "limit_price": row["limit_price"],
        "expires_t": _seconds(row["expires_t"]),
        "ordered_t": row["judged_t"],
        "signal_price": row["signal_price"],
        "filled_t": None,
        "price": None,
        "fee": 0,
        "tax": 0,
        "unfilled": None,
        "trade_no": None,
        "conditions": row["conditions"],
        "had_gap": row["had_gap"],
    }


# --- 말로 만들기와 묻기 ---


def chat_answer(answer: ChatAnswer) -> Json:
    return {"reply": answer.reply, "source": answer.source, "mode": answer.mode}


def ask_answer(answer: AskAnswer) -> Json:
    return {"answer": answer.answer, "facts": answer.facts, "mode": answer.mode}


# --- 전략 공유와 커뮤니티 ---


def shared_post(row: Row, me: int | None) -> Json:
    return {name: row[name] for name in ("id", "title", "description", "author", "kind", "source", "performance")} | {
        "created": _seconds(row["created"]),
        "mine": me is not None and row["user_id"] == me,
    }


def post(row: Row) -> Json:
    return {name: row[name] for name in ("id", "code", "author", "likes", "comments", "liked", "mine")} | {
        "text": row["body"],
        "t": _seconds(row["t"]),
    }


def comment(row: Row) -> Json:
    return {"id": row["id"], "author": row["author"], "text": row["body"], "t": _seconds(row["t"]), "mine": row["mine"]}
