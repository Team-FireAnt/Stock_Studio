"""alchemy-vm의 대역. 명령줄과 입출력의 모양은 진짜와 같고(interfaces 5장, Alchemy 명세 10장), 판단은 소스에 적은 대로만 한다.

    # buy 09:02 10            09:02에 끝난 봉에서 10주를 시장가로 산다
    # buy 09:02 10 at 69000   69,000원 지정가로 산다
    # sell 09:05 all gain     그 봉에서 모두 판다. gain이면 이익을 본 조건을 붙인다
    # sell 09:05 all at 72000 72,000원 지정가로 판다
    # stop 3                  평균 단가보다 3% 떨어지면 손절한다
    # sleep 0.2               진행 상황을 알릴 때마다 쉰다
    # fail 글자               실패한 보고서를 낸다
    # crash                   보고서 없이 꺼진다

장중 모드에서만 쓰는 것

    # crash 10:02             그 봉을 받으면 꺼진다
    # broken 10:02 글자       그 봉을 받으면 더 돌릴 수 없다고 하고 꺼진다
    # first 09:01             그 봉은 장의 첫 봉이라서 사지 않는다
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

KST = timezone(timedelta(hours=9))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("strategy", type=Path)
    parser.add_argument("bars", type=Path, nargs="?")
    for name in ("--json", "--hits", "--progress", "--no-drawings", "--no-signals", "--stream", "--external-fills"):
        parser.add_argument(name, action="store_true")
    parser.add_argument("--cash", type=int)
    parser.add_argument("--fee", type=Decimal, default=Decimal(0))
    parser.add_argument("--tax", type=Decimal, default=Decimal(0))
    parser.add_argument("--trade-from", type=int, default=0)
    parser.add_argument("--memory-limit", type=int, required=True)  # 상한 없이 켜는 곳이 없어야 한다
    options = parser.parse_args()
    rules = [line[2:].split() for line in options.strategy.read_text(encoding="utf-8").splitlines() if line.startswith("# ")]
    if options.stream:
        Stream(rules, options.trade_from).run()
    else:
        print(json.dumps(replay(rules, options), ensure_ascii=False))


def find(rules: list[list[str]], name: str) -> list[str] | None:
    return next((rule[1:] for rule in rules if rule[0] == name), None)


def clock_of(t: int) -> str:
    return datetime.fromtimestamp(t, KST).strftime("%H:%M")


def iso(t: int) -> str:
    return datetime.fromtimestamp(t, KST).isoformat()


def decide(rules: list[list[str]], t: int, close: int, held: int) -> dict | None:
    """이 봉에서 낼 주문. 갖고 있으면 사지 않고, 없으면 팔지 않는다."""
    for rule in rules:
        if rule[0] == "buy" and rule[1] == clock_of(t) and not held:
            condition = {"text": f"close > {close - 1}", "left": close, "right": close - 1, "unit": "원", "passed": True}
            limit = int(rule[4]) if len(rule) > 4 else None
            return {"side": "buy", "shares": int(rule[2]), "reason": "strategy", "limit_price": limit, "conditions": [condition]}
        if rule[0] == "sell" and rule[1] == clock_of(t) and held:
            shares = held if rule[2] == "all" else min(held, int(rule[2]))
            conditions = [{"text": "position.return_pct >= 1%", "left": 1.4, "right": 1, "unit": "%", "passed": True}] if rule[-1] == "gain" else []
            limit = int(rule[4]) if len(rule) > 4 else None
            return {"side": "sell", "shares": shares, "reason": "strategy", "limit_price": limit, "conditions": conditions}
    return None


def is_stopped(rules: list[list[str]], price: float, average: float) -> bool:
    stop = find(rules, "stop")
    return stop is not None and price <= average * (1 - float(stop[0]) / 100)


# --- 파일 모드 ---


def replay(rules: list[list[str]], options: argparse.Namespace) -> dict:
    lines = options.bars.read_text(encoding="utf-8").splitlines()
    columns = lines[0].split("\t")
    fills, unfilled, equity, waiting, held, last = [], [], [], {}, {}, {}
    cash, before, bars, hits = options.cash, {}, 0, 0
    nap = find(rules, "sleep")
    for number, line in enumerate(lines[1:], 1):
        cells = line.split("\t")
        if len(cells) != len(columns):
            return broken(f"{number}번째 줄의 칸 수가 맞지 않아요.")
        bar = dict(zip(columns, cells, strict=True))
        code, t, opened, close = bar["stock.ticker"], int(bar["bar_close_time"]), int(bar["open"]), int(bar["close"])
        if t <= before.get(code, 0) or t < max(before.values(), default=0):
            return broken(f"{number}번째 줄의 시각이 뒤로 갔어요.")
        before[code], last[code] = t, close
        lot = held.get(code)
        if order := waiting.pop(code, None):
            price = order["limit_price"] or opened
            amount = price * order["shares"]
            fee = int(amount * options.fee / 100)
            if order["side"] == "buy" and amount + fee > cash:
                unfilled.append(order | {"bar_close_time": iso(t), "reason": "no_cash", "order_reason": order["reason"]})
            elif order["side"] == "buy":
                cash -= amount + fee
                held[code] = [order["shares"], amount, fee]
                fills.append(order | {"bar_close_time": iso(t), "price": price, "fee": fee, "tax": 0, "profit": None})
            else:
                tax, shares = int(amount * options.tax / 100), order["shares"]
                cost, buy_fee = lot[1] * shares // lot[0], lot[2] * shares // lot[0]
                cash += amount - fee - tax
                profit = amount - fee - tax - cost - buy_fee
                held[code] = [lot[0] - shares, lot[1] - cost, lot[2] - buy_fee]
                if not held[code][0]:
                    del held[code]
                fills.append(order | {"bar_close_time": iso(t), "price": price, "fee": fee, "tax": tax, "profit": profit})
        lot = held.get(code)
        if t >= options.trade_from:
            bars += 1
            order = None
            if lot and is_stopped(rules, close, lot[1] / lot[0]):
                order = {"side": "sell", "shares": lot[0], "reason": "stop_loss", "limit_price": None, "conditions": []}
            order = order or decide(rules, t, close, lot[0] if lot else 0)
            if order:
                hits += 1
                kind = "limit" if order["limit_price"] else "market"
                expires = iso(t + 300) if order["limit_price"] else None
                waiting[code] = order | {"code": code, "ordered_at": iso(t), "signal_price": close, "order_type": kind, "expires_t": expires}
        value = cash + sum(shares * last[name] for name, (shares, _, _) in held.items())
        equity.append({"bar_close_time": iso(t), "value": value})
        if options.progress and number % max(1, len(lines) // 20) == 0:
            print(f"progress {number / len(lines):.2f}", file=sys.stderr, flush=True)
            if nap:
                time.sleep(float(nap[0]))
    unfilled += [
        order | {"bar_close_time": order["ordered_at"], "reason": "end_of_data", "order_reason": order["reason"]} for order in waiting.values()
    ]
    if (reason := find(rules, "fail")) is not None:
        return broken(" ".join(reason))
    if find(rules, "crash") is not None:
        print("thread 'main' panicked", file=sys.stderr)
        sys.exit(101)
    return {
        "ok": True, "errors": [], "kind": "trade", "code": None, "interval": "1m", "return_pct": None, "trade_count": 0, "plots": [], "markers": [],
        "hlines": [], "signals": [], "fills": fills, "unfilled": unfilled, "equity": equity,
        "condition_hits": {"bars": bars, "conditions": [{"text": "close > open", "hits": hits}]},
    }


def broken(message: str) -> dict:
    return {
        "ok": False, "errors": [{"line": None, "column": None, "type": "E_RUN", "message": message}], "kind": None, "code": None, "interval": None,
        "return_pct": None, "trade_count": None, "fills": [], "unfilled": [], "equity": [],
    }


# --- 장중 모드 ---


class Stream:
    """--stream --external-fills. 체결을 흉내 내지 않고 주문 의도만 낸다."""

    def __init__(self, rules: list[list[str]], trade_from: int) -> None:
        self.rules, self.trade_from = rules, trade_from
        self.columns: list[str] = []
        self.held: dict[str, list[float]] = {}  # 종목 → [수량, 평균 단가]
        self.waiting: dict[str, dict] = {}  # 종목 → 기다리는 주문
        self.stopping: set[str] = set()  # 다른 주문을 거둔 뒤에 손절할 종목
        self.last: dict[str, int] = {}
        self.volume: dict[str, int] = {}
        self.number = 0

    def run(self) -> None:
        for line in sys.stdin:
            line = line.rstrip("\n")
            if not self.columns:
                self.columns = line.split("\t")
                self.answer()
            elif line.startswith("{"):
                self.take(json.loads(line))
            else:
                self.bar(dict(zip(self.columns, line.split("\t"), strict=True)))

    def answer(self, **parts: object) -> None:
        print(json.dumps({
            "ok": True, "errors": [], "kind": "trade", "fills": [], "unfilled": [], "equity": [], "signals": [], "plots": [], "markers": [],
            "hlines": [], "intents": [], "cancels": [],
        } | parts), flush=True)

    def order(self, code: str, order: dict, t: int) -> list[dict]:
        intent = order | {
            "order_id": str(self.number), "code": code, "order_type": "limit" if order["limit_price"] else "market",
            "expires_t": t + 300 if order["limit_price"] else None, "ordered_at": t, "signal_price": self.last.get(code),
        }
        self.waiting[code] = intent | {"left": order["shares"]}
        return [intent]

    def stop(self, code: str, t: int) -> dict[str, list[dict]]:
        """가진 것을 모두 판다. 기다리던 주문이 있으면 그것부터 거둬 달라고 한다."""
        order = self.waiting.get(code)
        if order and order["reason"] == "stop_loss":
            return {}
        if order:
            self.stopping.add(code)
            return {"cancels": [{"order_id": order["order_id"], "code": code, "reason": "stop_loss"}]}
        self.stopping.discard(code)
        self.number += 1
        sell = {"side": "sell", "shares": self.held[code][0], "reason": "stop_loss", "limit_price": None, "conditions": []}
        return {"intents": self.order(code, sell, t)}

    def take(self, message: dict) -> None:
        kind, code = message["type"], message.get("code")
        if kind == "position":
            if message["shares"]:
                self.held[code] = [message["shares"], message["avg_entry_price"]]
            else:
                self.held.pop(code, None)
            return self.answer()
        if kind == "tick":
            if message["cum_volume"] <= self.volume.get(code, 0):
                return self.answer(rejected="이미 처리했거나 더 앞선 체결입니다.")
            self.volume[code] = message["cum_volume"]
            lot = self.held.get(code)
            return self.answer(**self.stop(code, message["t"]) if lot and is_stopped(self.rules, message["price"], lot[1]) else {})
        code = next((code for code, order in self.waiting.items() if order["order_id"] == message["order_id"]), None)
        if code is None:
            return self.answer(rejected="기다리는 주문 가운데 이 번호가 없습니다.")
        order = self.waiting[code]
        if message["status"] == "filled":
            held, average = self.held.get(code, [0, 0.0])
            shares = message["shares"]
            if not 0 < shares <= (order["left"] if order["side"] == "buy" else min(order["left"], held)):
                return self.answer(rejected="남은 수량보다 많이 체결됐다고 왔습니다.")
            if order["side"] == "buy":
                self.held[code] = [held + shares, (held * average + shares * message["price"]) / (held + shares)]
            elif held - shares:
                self.held[code] = [held - shares, average]
            else:
                del self.held[code]
            order["left"] -= shares
        if message["status"] == "closed" or not order["left"]:
            del self.waiting[code]
            if code in self.stopping and code in self.held:
                return self.answer(**self.stop(code, message["t"]))
        return self.answer()

    def bar(self, bar: dict[str, str]) -> None:
        code, t, close = bar["stock.ticker"], int(bar["bar_close_time"]), int(bar["close"])
        self.last[code] = close
        if [clock_of(t)] in [rule[1:] for rule in self.rules if rule[0] == "crash"]:
            print("thread 'main' panicked", file=sys.stderr)
            sys.exit(101)
        broken_at = find(self.rules, "broken")
        if broken_at and broken_at[0] == clock_of(t):
            print(json.dumps(broken(" ".join(broken_at[1:]))), flush=True)
            sys.exit(1)
        lot = self.held.get(code)
        parts: dict[str, object] = {}
        if lot and is_stopped(self.rules, close, lot[1]):
            parts = self.stop(code, t)
        elif t >= self.trade_from and code not in self.waiting and (order := decide(self.rules, t, close, int(lot[0]) if lot else 0)):
            self.number += 1
            parts = self.unplaced(code, order, t) or {"intents": self.order(code, order, t)}
        self.answer(conditions=[{"text": "close > open", "left": close, "right": int(bar["open"]), "unit": "원", "passed": close > int(bar["open"])}], **parts)

    def unplaced(self, code: str, order: dict, t: int) -> dict[str, object] | None:
        """VM이 스스로 내지 않는 주문. 호가 단위는 100원으로만 본다."""
        limit = order["limit_price"]
        item = {
            "code": code, "bar_close_time": iso(t), "side": order["side"], "shares": order["shares"], "order_reason": order["reason"],
            "order_type": "limit" if limit else "market", "limit_price": limit, "expires_t": iso(t + 300) if limit else None, "ordered_at": iso(t),
            "signal_price": self.last[code], "conditions": order["conditions"],
        }
        if ["first", clock_of(t)] in self.rules:
            return {"unfilled": [item | {"reason": "first_bar"}]}
        if limit and limit % 100:
            return {"unfilled": [item | {"reason": "invalid_price", "near_prices": [limit // 100 * 100, limit // 100 * 100 + 100]}]}
        return None


if __name__ == "__main__":
    main()
