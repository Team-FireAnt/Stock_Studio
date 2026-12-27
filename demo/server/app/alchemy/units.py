"""값의 타입과 허용하는 연산(v0 명세 3장의 표).

`70000KRW` 처럼 적은 금액은 가격도 총액도 될 수 있어서 KRW 라는 타입으로 두고, 상대를 만나면 그쪽 타입이 된다.
이름을 붙여도 그대로다(v0 명세 6장, 2026-12-24에 바뀐 판정).
"""
from __future__ import annotations

NUMBER, RATIO, PRICE, MONEY, QUANTITY = "Number", "Ratio", "Price", "Money", "Quantity"
KRW = "KRW"
DURATION, BOOL, STRING, TIME = "Duration", "Bool", "String", "Timestamp"
STOCK, STOCKS, THEME, MARKET, POSITION = "Stock", "StockSet", "Theme", "Market", "Position"
UNKNOWN = "?"  # 앞에서 오류가 난 값. 다시 나무라지 않는다

NUMERIC = frozenset({NUMBER, RATIO, PRICE, MONEY, QUANTITY, KRW})
MEASURED = NUMERIC | {DURATION}  # 단위가 있는 값. 서로 섞으면 E_UNIT 이다

LABELS = {
    NUMBER: "숫자", RATIO: "비율", PRICE: "가격", MONEY: "금액", QUANTITY: "수량", KRW: "금액", DURATION: "시간", BOOL: "조건",
    STRING: "글자", TIME: "시각", STOCK: "종목", STOCKS: "종목 묶음", THEME: "테마", MARKET: "시장", POSITION: "보유 상태",
}


def common(a: str, b: str) -> str | None:
    """더하거나 견줄 수 있는 두 타입이 만나 되는 타입. 섞을 수 없으면 None."""
    if a == b:
        return a
    if KRW in (a, b):
        other = b if a == KRW else a
        return other if other in (PRICE, MONEY) else None
    return None


def arithmetic(operator: str, a: str, b: str) -> str | None:
    """사칙연산 결과의 타입. 표에 없는 조합이면 None."""
    if a not in NUMERIC or b not in NUMERIC:
        return None
    if operator in "+-":
        return common(a, b)
    if operator == "*":
        for x, y in ((a, b), (b, a)):
            if x == NUMBER:
                return y
            if x == RATIO and y in (PRICE, MONEY, QUANTITY, KRW):
                return y
            if x in (PRICE, KRW) and y == QUANTITY:
                return MONEY
        return None
    if b == NUMBER:
        return a
    if a in (MONEY, KRW) and b == QUANTITY:
        return PRICE
    return RATIO if common(a, b) in (PRICE, MONEY, QUANTITY, KRW) else None


def comparable(operator: str, a: str, b: str) -> bool:
    kind = common(a, b)
    return kind in MEASURED or kind == TIME or kind in (BOOL, STRING) and operator in ("==", "!=")


def mismatch(*types: str) -> str:
    """타입이 안 맞을 때의 오류 코드. 모두 숫자로 된 값이면 단위만 틀린 것이다."""
    return "E_UNIT" if MEASURED.issuperset(types) else "E_TYPE"
