"""주문과 청산 문장을 검사한다(데모 문법 6절).

문장 하나씩 보는 검사는 order 와 exit 가, 문장끼리 견주는 검사(중복 매수, 빠진 손절)는 finish 가 맡는다.
"""
from __future__ import annotations

from collections import Counter

from ..contracts import MICRO, ExitRule, Fix, Guards, Limits, TextEdit
from . import functions
from .arguments import likely, match
from .expressions import Expressions
from .guesses import as_percent, closest, is_written, with_unit
from .korean import josa, listed, money, percent, price, shares
from .nodes import Action, Argument, Expr, Handler, Name, Unary
from .report import change, replace, wrap
from .source import show
from .stocks import as_stock
from .trim import without_statements
from .units import BOOL, KRW, LABELS, MONEY, NUMBER, QUANTITY, RATIO, STOCK, STOCKS, THEME, UNKNOWN, mismatch
from .values import Exit, Order, Value, base, most, possible_symbols
from .words import ACTIONS, UNFILLED

_BUY_SLIP, _SELL_SLIP = 5_000, 10_000  # max_slip 을 안 썼을 때. 0.5% 와 1%
_MAX_SLIP = 300_000  # 하루에 움직일 수 있는 가격 폭이 30% 다
_VERBS = {"buy": "살", "sell": "팔"}


class Orders:
    def __init__(self, x: Expressions, limits: Limits, guards: Guards):
        self._x = x
        self._count: Counter[str] = Counter()
        self._buys: list[Order] = []
        self._exits: list[Exit] = []
        self._costs: list[int] = []  # 매수 문장마다 지금 가격으로 계산한 가장 큰 금액
        self._inside: list[Action] = []  # if 안에 쓴 청산 문장
        self.unread: set[str] = set()  # 틀려서 읽지 못한 문장의 이름
        # 주문 한 건이 넘을 수 없는 금액
        self._cap, name = min(
            (amount, name) for amount, name in (
                (limits.max_order_amount, "거래 헌법의 주문 한 건 한도"), (limits.daily_buy_limit, "거래 헌법의 하루 매수 한도"),
                (guards.max_order_amount, "guard로 정한 주문 한 건 한도"), (guards.daily_buy_limit, "guard로 정한 하루 매수 한도"),
            ) if amount is not None
        )
        self._over_cap = f"{name} {josa(money(self._cap * MICRO), '을/를')} 넘어"  # 안내 문장의 가운데에 넣는 말

    # ---- 문장 하나 -------------------------------------------------------------

    def order(self, node: Action, inside: bool) -> Order | None:
        """buy 와 sell. inside 는 if 블록 안인지."""
        side = node.call.function
        found = self._arguments(node)
        if found is None:
            return None
        if not inside:
            self._outside_if(node, found["target"])
        target = self._target(found["target"], side)
        size = self._size(side, found["amount"]) if "amount" in found else ()
        slip, unfilled = self._options(side, found)
        if None in (target, size, slip, unfilled):
            self.unread.add(side)
            return None
        value, kind, amount = size or (None, "fraction_micro", MICRO)
        self._count[side] += 1
        order = Order(f"{side}{self._count[side]}", side, target, value, slip[1], unfilled, node, slip=slip[0],
                      **{kind: amount})
        if side == "buy":
            if self._few_enough(order, found["target"]):
                self._check_amount(order, found["amount"].value)
            self._buys.append(order)
        return order

    def exit(self, node: Action, inside: bool) -> Exit | None:
        """take_profit, stop_loss, max_hold. inside 는 if 블록 안인지."""
        kind = node.call.function
        found = self._arguments(node)
        if found is None:
            return None
        if inside:
            self._inside.append(node)
        target = self._target(found["target"], kind)
        if kind == "max_hold":
            size = functions.duration(self._x, found["time"], "max_hold의 두 번째 자리에는")
        else:
            size = self._rate(kind, found["rate"])
        slip, unfilled = self._options(kind, found)
        if None in (target, size, slip, unfilled):
            self.unread.add(kind)
            return None
        self._count[kind] += 1
        rule = ExitRule(f"{kind}{self._count[kind]}", kind, frozenset(possible_symbols(target)), size.const, unfilled,
                        slip[1], node.span.line)
        out = Exit(rule, target, size, node, slip[0])
        self._exits.append(out)
        return out

    def _arguments(self, node: Action) -> dict[str, Argument] | None:
        name = node.call.function
        found = match(self._x, node.call, *ACTIONS[name])
        if found is None:
            self.unread.add(name)
        return found

    def _target(self, argument: Argument, action: str) -> Value | None:
        """사거나 팔 종목 또는 묶음."""
        x, value = self._x, self._x.check(argument.value)
        if value.type in (STOCK, STOCKS):
            return value
        if value.type != UNKNOWN:
            end = argument.value.span.end
            fixes = [Fix(".members 붙이기", (TextEdit(end, end, ".members"),))] if value.type == THEME else as_stock(value)
            x.error("E_TYPE", argument, f"{action}의 첫 번째 자리에는 종목이 와야 해요. {x.what(value, argument.value)}",
                    f"{action}({likely(x, 'target') or 'target'}, …)처럼 쓰세요.", fixes=fixes)
        return None

    def _size(self, side: str, argument: Argument) -> tuple[Value, str, int] | None:
        """얼마나 사고팔지. (적은 값, Order 의 어느 칸인지, 그 칸에 넣을 수)."""
        x, node = self._x, argument.value
        value = x.check(node)
        if value.type == UNKNOWN:
            return None
        if value.type not in ((QUANTITY, KRW, MONEY) if side == "buy" else (QUANTITY, RATIO)):
            fixes = with_unit(x, node, "shares") if value.whole else []
            right = "10shares나 500000KRW" if side == "buy" else "5shares나 50%"
            x.error(mismatch(value.type), argument,
                    f"{josa(LABELS[value.type], '으로/로')}는 {_VERBS[side]} 양을 정할 수 없어요.",
                    f"{right}처럼 쓰세요.", fixes=fixes)
        elif value.const is None:
            x.error("E_ARGUMENT", argument, f"얼마나 {_VERBS[side]}지는 정해진 값으로 써야 해요.",
                    "봉마다 달라지는 값은 쓸 수 없어요. 10shares처럼 쓰세요.")
        elif value.const <= 0:
            fixes = [replace("1주로 바꾸기", node.span, "1shares")] if value.type == QUANTITY else []
            much = {QUANTITY: shares, RATIO: percent}.get(value.type, money)(value.const)
            x.error("E_ORDER_LIMIT", argument, f"{josa(much, '은/는')} 주문할 수 없어요.", "0보다 큰 양을 쓰세요.", fixes=fixes)
        elif value.type == QUANTITY and value.const % MICRO:
            x.error("E_ARGUMENT", argument, f"{josa(shares(value.const), '은/는')} 주문할 수 없어요.", "수량은 1주 단위로만 정할 수 있어요.")
        elif value.type == RATIO and value.const > MICRO:
            x.error("E_ARGUMENT", argument, "가진 것의 100%까지만 팔 수 있어요.", "모두 팔려면 sell(target)처럼 종목만 쓰세요.")
        else:
            kind = {QUANTITY: "quantity", RATIO: "fraction_micro"}.get(value.type, "amount")
            return value, kind, value.const if value.type == RATIO else value.const // MICRO
        return None

    def _ratio(self, argument: Argument, place: str, example: str) -> Value | None:
        """정해진 비율. 아니면 오류를 적고 None."""
        x, node = self._x, argument.value
        value = x.check(node)
        if value.type == UNKNOWN:
            return None
        if value.type != RATIO:
            written = value.type == NUMBER and is_written(node)
            fixes = [change(node.span, text) for text in as_percent(value)] if written else []
            x.error(mismatch(value.type), argument,
                    f"{place} 비율이 와야 해요. {x.what(value, node)}", f"{example}처럼 쓰세요.", fixes=fixes)
        elif value.const is None:
            x.error("E_ARGUMENT", argument, f"{place} 정해진 비율이 와야 해요.", f"봉마다 달라지는 값은 쓸 수 없어요. {example}처럼 쓰세요.")
        else:
            return value
        return None

    def _rate(self, kind: str, argument: Argument) -> Value | None:
        value = self._ratio(argument, f"{kind}의 두 번째 자리에는", "3%")
        if value is None or 0 < value.const and (kind == "take_profit" or value.const < MICRO):
            return value
        node, fixes = argument.value, []
        if value.const <= 0:
            message, hint = f"{kind}의 비율은 0보다 커야 해요.", "내린 비율도 1.5%처럼 빼기 없이 써요." if kind == "stop_loss" else "3%처럼 쓰세요."
            if value.const and isinstance(node, Unary):
                right = self._x.report.source.cut(node.operand.span)
                fixes = [change(node.span, right)]
        else:
            message = f"{kind}의 비율은 100%보다 작아야 해요."
            hint = "가격이 0원이 되어야 파는 손절은 없는 것과 같아요. 1.5%처럼 쓰세요."
        self._x.error("E_ARGUMENT", argument, message, hint, fixes=fixes)
        return None

    def _options(self, action: str, found: dict[str, Argument]) -> tuple[tuple[Value | None, int] | None, str | None]:
        """(max_slip 을 적은 값과 그 비율, if_unfilled). 틀린 것은 오류를 적고 None."""
        slip, unfilled = (None, _BUY_SLIP if action == "buy" else _SELL_SLIP), "alert"
        if given := found.get("max_slip"):
            value = self._ratio(given, "max_slip에는", "0.5%")
            slip = value and (value, value.const)
            if value and not 0 <= value.const <= _MAX_SLIP:
                self._x.error("E_ARGUMENT", given, "max_slip은 0%부터 30%까지만 쓸 수 있어요.", "0.5%처럼 쓰세요.")
                slip = None
        if given := found.get("if_unfilled"):
            unfilled = self._unfilled(given.value)
        return slip, unfilled

    def _unfilled(self, node: Expr) -> str | None:
        """alert 나 reprice. 변수처럼 생겼지만 이 자리에서는 언제나 정해진 말이다."""
        x, text = self._x, self._x.report.source.cut(node.span)
        if isinstance(node, Name) and text in UNFILLED:
            return text
        meant = closest(x, text.strip('"'), UNFILLED)
        fixes = [change(node.span, meant)] if meant else []
        x.error("E_ARGUMENT", node, "if_unfilled에는 alert나 reprice만 쓸 수 있어요.",
                "alert는 알리기만 하고, reprice는 가격을 고쳐 다시 주문해요.", fixes=fixes)
        return None

    def _outside_if(self, node: Action, target: Argument) -> None:
        """조건 없이 봉마다 내는 주문. 바로 앞에서 정한 조건으로 감싸도록 고쳐 준다."""
        x, name, fixes = self._x, node.call.function, []
        conditions, stock = x.names_of(BOOL), x.text(target.value)
        if conditions or stock in x.names_of(STOCK):
            condition = conditions[-1] if conditions else f"{'not ' if name == 'buy' else ''}holding({stock})"
            source = x.report.source
            indent = source.indent(source.index(node.span.start))
            label = f"if {josa(condition, '으로/로')} 감싸기"
            fixes = [wrap(label, node.span, f"if {condition} {{\n{indent}    ", f"\n{indent}}}")]
        x.error("E_DUPLICATE_ORDER", node, f"{josa(name, '이/가')} if 밖에 있어 봉마다 주문이 나가요.",
                f"if 조건 {{ }} 안에 {josa(name, '을/를')} 쓰세요.", fixes=fixes)

    # ---- 한도 ----------------------------------------------------------------

    def _few_enough(self, order: Order, argument: Argument) -> bool:
        """많아야 몇 종목을 살지 정해져 있는지."""
        if most(order.target) is not None:
            return True
        x, node = self._x, argument.value
        text = x.report.source.cut(node.span)
        fix = replace("거래량이 많은 2종목까지만 사기", node.span, f"top({text}, 2, by=volume)")
        many = len(possible_symbols(order.target))
        x.error("E_ORDER_LIMIT", argument, f"몇 종목까지 살지 정하지 않아서 {many}종목을 한꺼번에 살 수도 있어요.",
                f"top({show(text)}, 2, by=volume)처럼 가장 많이 살 종목 수를 정하세요.", fixes=[fix])
        return False

    def _check_amount(self, order: Order, node: Expr) -> None:
        """지금 가격으로 계산해 한도를 넘는 주문을 막는다. 종목마다 가격이 다른 묶음은 모두 넘을 때만 막고, 일부만 넘으면 알린다."""
        prices = {s: p for s in possible_symbols(order.target) if (p := self._x.env.price_of(s))}
        if order.amount is not None:
            self._check_money(order.amount, node, prices)
            return
        q, slip, warn = order.quantity, order.max_slip_micro, self._x.report.warn
        over = [s for s, p in prices.items() if p * q > self._cap]
        close = [s for s, p in prices.items() if s not in over and p * q * (MICRO + slip) > self._cap * MICRO]
        if not over and not close:
            self._costs += [p * q for p in prices.values()]
            return
        fits = min(self._cap * MICRO // (p * (MICRO + slip)) for p in prices.values())
        hint = f"{fits:,}주까지 살 수 있어요." if fits else "1주 가격이 한도를 넘어요."
        fixes = [replace(f"{fits:,}주로 바꾸기", node.span, f"{fits}shares")] if fits else []
        names = listed([self._x.env.universe.name(s) for s in over or close], 3)
        if over and len(over) == len(prices):
            cost = f"지금 가격으로 {money(prices[over[0]] * q * MICRO)}이라" if len(over) == 1 else "지금 가격으로 모두"
            self._x.error("E_ORDER_LIMIT", node, f"{names} {q:,}주는 {cost} {self._over_cap}요.", hint, fixes=fixes)
        elif over:
            warn("W_ORDER_LIMIT", node.span, f"{names} {q:,}주는 지금 가격으로 {self._over_cap}서 주문이 막혀요.", hint, fixes=fixes)
        else:
            message = f"{names} {q:,}주는 {percent(slip)} 비싸게 사면 {self._over_cap}서 주문이 막힐 수 있어요."
            warn("W_ORDER_LIMIT", node.span, message, hint, fixes=fixes)

    def _check_money(self, amount: int, node: Expr, prices: dict[str, int]) -> None:
        if amount > self._cap:
            fix = replace(f"{money(self._cap * MICRO)}으로 바꾸기", node.span, f"{self._cap}KRW")
            message = f"{josa(money(amount * MICRO), '은/는')} {self._over_cap}요."
            self._x.error("E_ORDER_LIMIT", node, message, "금액을 줄이세요.", fixes=[fix])
            return
        self._costs.append(amount)
        if poor := [s for s, p in prices.items() if p > amount]:
            names = listed([self._x.env.universe.name(s) for s in poor], 3)
            hint = f"1주에 {price(prices[poor[0]] * MICRO)}이에요." if len(poor) == 1 else "금액을 늘리거나 다른 종목을 고르세요."
            self._x.report.warn("W_ORDER_LIMIT", node.span,
                                f"{josa(money(amount * MICRO), '으로/로')}는 {josa(names, '을/를')} 1주도 살 수 없어요.", hint)

    # ---- 문장끼리 --------------------------------------------------------------

    def finish(self, handler: Handler) -> None:
        """모든 문장을 읽은 뒤에 한 번 부른다."""
        report = self._x.report
        for node in self._inside:
            self._inside_if(handler, node)
        if "buy" in self.unread:
            report.cannot_judge("order", "duplicate", "stop_loss")
        self._check_repeated()
        if "stop_loss" in self.unread:
            report.cannot_judge("stop_loss")
        else:
            self._check_stop_loss(handler)
        if not self._buys and "buy" not in self.unread:
            report.facts |= {"order": "사는 주문이 없어요.", "duplicate": "사는 주문이 없어요.", "stop_loss": "사는 주문이 없어요."}
        elif self._costs:
            report.facts["order"] = f"한 번에 {money(max(self._costs) * MICRO)}까지 사요. 한도는 {money(self._cap * MICRO)}이에요."

    def _inside_if(self, handler: Handler, node: Action) -> None:
        report = self._x.report
        if report.blocks_guessed:  # if 가 어디에서 끝나는지 분명하지 않다. { } 를 고치면 다시 본다
            return
        moved = self._new_line(handler, report.source.cut(node.span))
        self._x.error("E_SYNTAX", node, f"{josa(node.call.function, '은/는')} if 안에 쓸 수 없어요.",
                      "조건과 상관없이 늘 지켜야 하는 규칙이에요. if 블록 밖으로 옮기세요.",
                      fixes=[Fix("if 밖으로 옮기기", (*without_statements(report.source, [node.span]), moved))])

    def _check_repeated(self) -> None:
        for at, later in enumerate(self._buys):
            for earlier in self._buys[:at]:
                if same := [s for s in possible_symbols(later.target) if s in possible_symbols(earlier.target)]:
                    names = listed([self._x.env.universe.name(s) for s in same], 3)
                    self._x.error("E_DUPLICATE_ORDER", later.node, f"{josa(names, '을/를')} 사는 문장이 두 개예요.",
                                  "조건을 or로 이어 buy를 한 번만 쓰세요.",
                                  related=(("먼저 사는 자리", earlier.node.span),))
                    break

    def _check_stop_loss(self, handler: Handler) -> None:
        rules = [e for e in self._exits if e.rule.kind == "stop_loss"]
        covered = {s for e in rules for s in e.rule.symbols}
        for order in self._buys:
            missing = [s for s in possible_symbols(order.target) if s not in covered]
            if not missing:
                continue
            covered.update(missing)
            name = self._name_of(base(order.target))
            names = listed([self._x.env.universe.name(s) for s in missing], 3)
            line = f"stop_loss({name}, 1.5%)"
            self._x.error("E_STOP_LOSS", order.node, f"{names}에 손절 조건이 없어요.", f"on 블록 안에 {line}처럼 쓰세요.",
                          fixes=[Fix("손절 1.5% 넣기", (self._new_line(handler, line),))])
        if rules and self._buys:
            self._x.report.facts["stop_loss"] = f"산 가격보다 {percent(max(e.rule.value_micro for e in rules))} 내리면 팔아요."

    def _name_of(self, value: Value) -> str:
        """이 종목이나 묶음을 on 블록에서 부르는 이름. 이름이 없으면 소스에 적힌 식."""
        for scope in self._x.scopes:
            for name, binding in scope.items():
                if binding.value is value:
                    return name
        return self._x.report.source.cut(value.span)

    def _new_line(self, handler: Handler, text: str) -> TextEdit:
        """on 블록의 마지막 줄 다음에 문장을 넣는 편집."""
        source = self._x.report.source
        first, end = source.index(handler.body[0].span.start), source.index(handler.span.end)
        start_line = source.line_start(source.index(handler.span.start))
        indent = source.indent(first) if source.line_start(first) != start_line else source.indent(start_line) + "    "
        if source.text[end - 1 : end] != "}":  # 콜론으로 쓴 블록은 닫는 괄호가 없다
            at = source.utf16(source.line_end(end))
            return TextEdit(at, at, f"\n{indent}{text}")
        line = source.line_start(end)
        if source.text[line : end - 1].strip():  # on bar_close(1m) { … } 를 한 줄에 썼다
            return TextEdit(handler.span.end - 1, handler.span.end - 1, f"\n{indent}{text}\n")
        at = source.utf16(line)
        return TextEdit(at, at, f"{indent}{text}\n")
