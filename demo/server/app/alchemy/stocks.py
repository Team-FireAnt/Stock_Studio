"""종목, 종목 묶음, 지식 그래프의 관계를 검사한다(데모 문법 3절)."""
from __future__ import annotations

from collections.abc import Iterable
from difflib import get_close_matches
from typing import TYPE_CHECKING

from ..contracts import MICRO, Fix, Member, TextEdit
from . import functions
from .guesses import no_attribute
from .korean import josa, listed, named
from .nodes import Argument, Attribute, Call, Expr, ListOf, Where
from .report import change, replace, wrap
from .source import quoted, show
from .units import BOOL, LABELS, MARKET, MEASURED, NUMBER, POSITION, RATIO, STOCK, STOCKS, STRING, THEME, UNKNOWN
from .values import StockList, Value, possible_symbols
from .words import FIELDS, MARKET_FIELD, POSITION_FIELDS, STOCK_TEXTS

if TYPE_CHECKING:
    from .expressions import Expressions

MAX_LIST = 30

# ---- 종목 하나 ---------------------------------------------------------------


def by_name(x: Expressions, node: Call, name: Argument) -> Value:
    """`stock("한미반도체")`"""
    given = functions.constant_text(x, name, "stock에는 종목명이나 종목코드를 큰따옴표로 감싸 넣어요.", 'stock("SK하이닉스")처럼 쓰세요.')
    if given is None:
        return x.bad(node)
    universe = x.env.universe
    if stock := universe.find(given.const):
        x.declared.add(stock.symbol)
        return _stock(x, stock.symbol, node, given)
    similar = [] if x.report.full else similar_names(given.const, universe.by_name)
    hint = f"비슷한 이름: {listed(similar)}" if similar else "종목명이나 여섯 자리 종목코드를 확인하세요."
    fixes = [replace(f"{josa(n, '으로/로')} 바꾸기", given.span, quoted(n)) for n in similar]
    written = quoted(show(given.const))
    return x.error("E_STOCK", name, f"{josa(written, '이라는/라는')} 종목을 찾을 수 없어요.", hint, fixes=fixes)


def _stock(x: Expressions, symbol: str, node: Expr, *given: Value) -> Value:
    if not x.env.has_data(symbol):
        return x.error("E_STOCK", node, f"{josa(x.env.universe.name(symbol), '은/는')} 쓸 수 있는 시세가 없는 종목이에요.", "다른 종목을 고르세요.")
    if symbol not in x.found:
        x.found.append(symbol)
    return x.make("stock", STOCK, node, data=symbol, given=given, symbols=(symbol,))


def similar_names(text: str, names: Iterable[str], limit: int = 3) -> list[str]:
    """비슷한 종목명이나 테마 이름. 적은 글자가 그대로 든 이름을 먼저 보고, 모자라면 철자가 가까운 것을 더한다."""
    key = _squeezed(text)
    if not key:
        return []
    known = {_squeezed(n): n for n in names}
    inside = [k for k in known if key in k or len(k) >= 3 and k in key]
    inside.sort(key=lambda k: (not k.startswith(key), abs(len(k) - len(key)), k))
    near = get_close_matches(key, known, n=limit, cutoff=0.5) if len(inside) < limit else []
    return [known[k] for k in dict.fromkeys([*inside, *near])][:limit]


def _squeezed(text: str) -> str:
    return "".join(text.split()).lower()


def own_stock(x: Expressions, node: Expr) -> Value:
    """`stock`: where 안에서는 살펴보는 종목, 밖에서는 차트에 띄운 종목."""
    if x.members:
        return x.make("stock", STOCK, node, member=True)
    if x.declares_stock:
        return _which_stock(x, node, "stock", "")
    return chart_stock(x, node)


def own_field(x: Expressions, name: str, node: Expr) -> Value:
    """`close` 처럼 종목을 붙이지 않고 쓴 값."""
    if x.members:
        return _field(x, name, None, node)
    if x.declares_stock:
        return _which_stock(x, node, name, f".{name}")
    stock = chart_stock(x, node)
    return stock if stock.type == UNKNOWN else _field(x, name, stock.data, node)


def chart_stock(x: Expressions, node: Expr) -> Value:
    """차트에 띄운 종목. 쓸 수 없는 까닭은 처음 읽은 자리에서 한 번만 알린다."""
    if x.chart_missing:
        return x.bad(node)
    if x.env.symbol is None:
        stock = x.error("E_STOCK", node, "어느 종목의 봉을 볼지 정해지지 않았어요.",
                        '차트에 종목을 띄우거나 target = stock("SK하이닉스")처럼 종목을 정하세요.')
    elif x.env.symbol not in x.env.universe:
        stock = x.error("E_STOCK", node, "차트에 띄운 종목을 종목 목록에서 찾을 수 없어요.", "다른 종목을 띄우세요.")
    else:
        stock = _stock(x, x.env.symbol, node)
    x.chart_missing = stock.type == UNKNOWN
    return stock


def _which_stock(x: Expressions, node: Expr, name: str, suffix: str) -> Value:
    names = x.names_of(STOCK)[-3:]
    hint = f"{names[0]}{suffix}처럼 종목을 붙여 쓰세요." if names else (
        f'target = stock("SK하이닉스")처럼 종목에 먼저 이름을 붙이고, 여기에는 target{josa(suffix, "을/를")} 쓰세요.')
    return x.error("E_NAME", node, f"종목을 정해 쓰는 코드에서는 {josa(name, '이/가')} 어느 종목의 것인지 알 수 없어요.", hint,
                   fixes=[replace(f"{n}{suffix} 쓰기", node.span, n + suffix) for n in names])


def _field(x: Expressions, name: str, symbol: str | None, node: Expr) -> Value:
    return x.make("field", FIELDS[name], node, data=(symbol, name, 0), symbols=(symbol,) if symbol else (),
                  member=symbol is None, warmup=1)


def _text(x: Expressions, name: str, symbol: str | None, node: Expr) -> Value:
    return x.make("text", STRING, node, data=(symbol, name), symbols=(symbol,) if symbol else (), member=symbol is None)


def held(x: Expressions, node: Call, stock: Argument) -> Value:
    """`holding(종목)` 과 `position(종목)`."""
    name, value = node.function, x.check(stock.value)
    if value.type in (STOCK, UNKNOWN):
        return x.make(name, BOOL if name == "holding" else POSITION, node, (value,), value.data)
    hint = f"종목마다 보려면 묶음 where not {name}(stock)처럼 쓰세요." if value.type == STOCKS else f"{name}(target)처럼 쓰세요."
    return x.error("E_TYPE", stock, f"{name}에는 종목 하나가 와야 해요. {x.what(value, stock.value)}", hint,
                   fixes=as_stock(value))


def as_stock(value: Value) -> list[Fix]:
    """종목이 올 자리에 글자로 적은 종목명을 stock( ) 으로 감싸는 고칠 방법."""
    return [wrap("stock( )으로 감싸기", value.span, "stock(", ")")] if value.type == STRING else []


# ---- 점 뒤의 이름 ------------------------------------------------------------


def attribute(x: Expressions, node: Attribute, target: Value) -> Value:
    """`target.close`, `leader.suppliers`, `kospi.change_from_prev_close_pct`."""
    name, type_ = node.name, target.type
    if type_ == STOCK:
        return _of_stock(x, node, target)
    if type_ == MARKET:
        return _of_market(x, node, target)
    if type_ == POSITION:
        if name in POSITION_FIELDS:
            return x.make("position", POSITION_FIELDS[name], node, data=(target.data, name), symbols=target.symbols,
                          member=target.member, warmup=1 if name == "return_pct" else 0)
        return no_attribute(x, node, POSITION_FIELDS, "보유 상태에는", "position")
    if type_ == THEME:
        if name == "members":
            return x.make("stocks", STOCKS, node, data=target.data, given=target.given, symbols=target.symbols)
        return no_attribute(x, node, ["members"], "테마에는")
    if type_ == STOCKS and name in (*FIELDS, *STOCK_TEXTS):
        return x.error("E_TYPE", node, f"묶음에는 종목이 여럿이라 {josa(name, '을/를')} 하나로 읽을 수 없어요.",
                       f"종목마다 비교하려면 {x.text(node.target)} where {name} …처럼 쓰세요.")
    return no_attribute(x, node, (), f"{LABELS[type_]}에는")


def _of_stock(x: Expressions, node: Attribute, stock: Value) -> Value:
    name = node.name
    if name in FIELDS:
        return _field(x, name, stock.data, node)
    if name in STOCK_TEXTS:
        return _text(x, name, stock.data, node)
    if name == "suppliers":
        return _suppliers(x, node, stock)
    if name in POSITION_FIELDS:
        right = f"position({x.report.source.cut(node.target.span)}).{name}"
        return x.error("E_NAME", node, f"{named(name, '은/는')} 종목이 아니라 보유 상태의 값이에요.", f"{show(right)}처럼 쓰세요.",
                       fixes=[change(node.span, right)])
    return no_attribute(x, node, [*FIELDS, *STOCK_TEXTS, "suppliers"], "종목에는", "stock")


def _of_market(x: Expressions, node: Attribute, market: Value) -> Value:
    name = node.name
    if market.op == "index":
        if name == MARKET_FIELD:
            x.uses_index = True
            if not x.env.has_index:
                x.report.warn("W_NO_INDEX", node.span, "지금 읽는 시세에는 지수가 없어서, 지수를 보는 조건은 맞는 일이 없어요.")
            return x.make("index", RATIO, node, data=market.data)
        return no_attribute(x, node, [MARKET_FIELD], "지수에는", "index")
    if name != "name":
        return no_attribute(x, node, ["name"], "market에는", "market")
    if x.members:
        return _text(x, "market", None, node)
    if x.declares_stock:
        return x.error("E_NAME", node, "종목을 정해 쓰는 코드에서는 market이 어느 종목의 시장인지 알 수 없어요.",
                       "시장의 움직임은 kospi나 kosdaq으로 읽으세요.")
    stock = chart_stock(x, node)
    return stock if stock.type == UNKNOWN else _text(x, "market", stock.data, node)


# ---- 종목 묶음 ---------------------------------------------------------------


def listed_stocks(x: Expressions, node: ListOf) -> Value:
    """`[stock("SK하이닉스"), stock("한미반도체")]`"""
    items = [x.check(item) for item in node.items]
    seen: dict[str, Expr] = {}
    for item, value in zip(node.items, items, strict=True):
        if value.type == UNKNOWN:
            return x.bad(node)
        if value.type != STOCK or value.member:
            return x.error("E_TYPE", item, f"목록에는 정해진 종목만 넣을 수 있어요. {x.what(value, item)}",
                           '[stock("SK하이닉스"), stock("한미반도체")]처럼 쓰세요.')
        if value.data in seen:
            return x.error("E_STOCK", item, f"{josa(x.env.universe.name(value.data), '이/가')} 목록에 두 번 들어 있어요.",
                           "하나를 지우세요.", related=(("먼저 넣은 자리", seen[value.data].span),))
        seen[value.data] = item
    if len(seen) > MAX_LIST:
        return x.error("E_ARGUMENT", node, f"목록에는 종목을 {MAX_LIST}개까지 넣을 수 있어요.", f"지금은 {len(seen)}개예요.")
    return x.make("stocks", STOCKS, node, data=StockList("list", tuple((s, None) for s in seen)), given=tuple(items),
                  symbols=tuple(seen))


def _suppliers(x: Expressions, node: Attribute, stock: Value) -> Value:
    if stock.member:
        return x.error("E_UNSUPPORTED", node, "where 안에서는 공급사를 찾을 수 없어요.",
                       "on 블록 밖에서 targets = leader.suppliers로 먼저 정하세요.", check="stock")
    found = x.env.relations.suppliers(stock.data)
    if not found:
        name = x.env.universe.name(stock.data)
        return x.error("E_GRAPH", node, f"지식 그래프에 {name}에 납품하는 회사가 없어요.",
                       '종목을 직접 고르려면 [stock("SK하이닉스"), stock("한미반도체")]처럼 쓰세요.')
    return _related(x, node, "suppliers", STOCKS, found, stock.data, stock)


def theme(x: Expressions, node: Call, name: Argument) -> Value:
    """`theme("HBM")`. 종목들은 .members 로 읽는다."""
    given = functions.constant_text(x, name, "theme에는 테마의 이름을 큰따옴표로 감싸 넣어요.", 'theme("HBM")처럼 쓰세요.')
    if given is None:
        return x.bad(node)
    found, names = x.env.relations.theme(given.const), list(x.env.relations.theme_names())
    if found:
        return _related(x, node, "theme", THEME, found, given.const, given)
    written = quoted(show(given.const))
    message = f"{josa(written, '이라는/라는')} 테마가 없어요." if found is None else f"{written} 테마에 든 종목이 없어요."
    similar = [] if x.report.full else similar_names(given.const, [n for n in names if n != given.const])
    return x.error("E_GRAPH", name, message, f"있는 테마: {listed(names, 12, '개')}" if names else "지식 그래프에 테마가 아직 없어요.",
                   fixes=[replace(f"{josa(n, '으로/로')} 바꾸기", given.span, quoted(n)) for n in similar])


def _related(x: Expressions, node: Expr, kind: str, type_: str, found: Iterable[Member], of: str,
             given: Value) -> Value:
    """관계로 찾은 묶음. 시세가 없는 종목은 빼고 알린다."""
    members = tuple((m.symbol, m.since) for m in found if x.env.has_data(m.symbol))
    missing = [x.env.universe.name(m.symbol) for m in found if not x.env.has_data(m.symbol)]
    if not members:
        return x.error("E_GRAPH", node, "이 묶음에는 시세가 있는 종목이 하나도 없어요.", "다른 묶음을 고르세요.")
    if missing:
        x.report.warn("W_NO_DATA", node.span, f"{josa(listed(missing), '은/는')} 쓸 수 있는 시세가 없어서 묶음에서 뺐어요.")
    for symbol, since in members:
        x.since[symbol] = min(since, x.since.get(symbol, since))
        if symbol not in x.found:
            x.found.append(symbol)
    return x.make("stocks", type_, node, data=StockList(kind, members, of), given=(given,),
                  symbols=tuple(s for s, _ in members))


def several(x: Expressions, node: Expr, place: str) -> Value:
    """종목 묶음이 와야 하는 자리."""
    value = x.check(node)
    if value.type in (STOCKS, UNKNOWN):
        return value
    fixes = []
    if value.type == THEME:
        fixes = [Fix(".members 붙이기", (TextEdit(node.span.end, node.span.end, ".members"),))]
    elif value.type == STOCK:
        fixes = [wrap("목록으로 감싸기", node.span, "[", "]")]
    return x.error("E_TYPE", node, f"{place} 종목 묶음이 와야 해요. {x.what(value, node)}",
                   'targets = leader.suppliers나 theme("HBM").members를 쓰세요.', fixes=fixes)


def per_member(x: Expressions, stocks: Value, node: Expr, place: str = "") -> Value:
    """묶음의 종목마다 따로 계산하는 식. place 를 주면 조건이어야 한다."""
    outer, x.members = x.members, len(possible_symbols(stocks))
    try:
        return x.condition(node, place) if place else x.check(node)
    finally:
        x.members = outer


def _nested(x: Expressions, node: Expr, word: str) -> bool:
    """종목마다 보는 조건 안에 또 묶음을 고르는 식이 있는지. close 가 안쪽과 바깥쪽 가운데 어느 종목의 것인지 헷갈려서 막는다."""
    if x.members:
        x.error("E_UNSUPPORTED", node, f"종목마다 보는 조건 안에는 {josa(word, '을/를')} 쓸 수 없어요.",
                "안쪽 묶음에 먼저 이름을 붙이고, 조건에는 그 이름을 쓰세요.", check="type")
    return x.members > 0


def where(x: Expressions, node: Where) -> Value:
    if _nested(x, node, "where"):
        return x.bad(node)
    base = several(x, node.base, "where 앞에는")
    if base.type == UNKNOWN:
        return x.bad(node)
    return x.make("where", STOCKS, node, (base, per_member(x, base, node.condition, "where 뒤에는")))


def top(x: Expressions, node: Call, stocks: Argument, count: Argument, by: Argument) -> Value:
    if _nested(x, node, "top"):
        return x.bad(node)
    base, limit = several(x, stocks.value, "top의 첫 번째 자리에는"), x.check(count.value)
    if UNKNOWN in (base.type, limit.type):
        return x.bad(node)
    if limit.type != NUMBER:
        return x.not_bars(count.value, limit, "top의 두 번째 자리에는")
    if limit.const is None or not limit.whole or limit.const < MICRO:
        return x.error("E_ARGUMENT", count, "몇 종목을 고를지는 1 이상의 정수로 써야 해요.", "top(picks, 2, by=volume)처럼 쓰세요.")
    order = per_member(x, base, by.value)
    if order.type == UNKNOWN:
        return x.bad(node)
    if order.type not in MEASURED or not order.member:
        return x.error("E_TYPE", by, "by에는 종목마다 다른 숫자가 와야 해요.", "by=volume처럼 쓰세요.")
    return x.make("top", STOCKS, node, (base, order), limit.const // MICRO, given=(limit,))
