//! 두 값을 함께 계산할 수 있는지 정하는 표다(명세 3.4). 안 되면 무엇을 고칠지 알려 준다.

use alchemy_module::{BinaryOp, Kind};

/// 계산한 값의 종류. 함께 쓸 수 없으면 `None`이다.
pub fn combine(op: BinaryOp, left: Kind, right: Kind) -> Option<Kind> {
    use Kind::{
        Bool, Event, Krw, Money, Number, Price, Quantity, Ratio, Stock, StockSet, Timestamp,
    };
    let adapt = |kind: Kind, other: Kind| match (kind, other) {
        (Krw, Price | Money) => other,
        _ => kind,
    };
    let (a, b) = (adapt(left, right), adapt(right, left));
    let is_same = a == b;
    let is_ratio_and_number = matches!((a, b), (Number, Ratio) | (Ratio, Number));
    let has_unit = |kind: Kind| matches!(kind, Price | Money | Quantity | Krw);
    match op {
        BinaryOp::And | BinaryOp::Or => (is_same && a == Bool).then_some(Bool),
        BinaryOp::Eq | BinaryOp::Ne => {
            let is_equatable = is_same && !matches!(a, Event | Stock | StockSet);
            (is_equatable || is_ratio_and_number).then_some(Bool)
        }
        BinaryOp::Lt | BinaryOp::Le | BinaryOp::Gt | BinaryOp::Ge => {
            let is_ordered = is_same && (a.is_numeric() || a == Timestamp);
            (is_ordered || is_ratio_and_number).then_some(Bool)
        }
        BinaryOp::Add | BinaryOp::Sub => (is_same && a.is_numeric()).then_some(a),
        BinaryOp::Mul => match (a, b) {
            (Number, _) if b.is_numeric() => Some(b),
            (_, Number) if a.is_numeric() => Some(a),
            (Price, Quantity) | (Quantity, Price) => Some(Money),
            (Ratio, _) if has_unit(b) => Some(b),
            (_, Ratio) if has_unit(a) => Some(a),
            _ => None,
        },
        BinaryOp::Div => match (a, b) {
            (_, Number) if a.is_numeric() => Some(a),
            (Money, Quantity) => Some(Price),
            _ if is_same && has_unit(a) => Some(Ratio),
            _ => None,
        },
    }
}

pub fn explain_mismatch(symbol: &str, op: BinaryOp, left: Kind, right: Kind) -> String {
    format!(
        "'{symbol}'의 왼쪽은 {}, 오른쪽은 {}입니다. {}",
        left.name(),
        right.name(),
        advise(op, left, right)
    )
}

fn advise(op: BinaryOp, left: Kind, right: Kind) -> &'static str {
    let is_pair = |a: Kind, b: Kind| (left, right) == (a, b) || (left, right) == (b, a);
    let has = |kind: Kind| left == kind || right == kind;
    let is_won = |kind: Kind| matches!(kind, Kind::Price | Kind::Money | Kind::Krw);
    if matches!(op, BinaryOp::And | BinaryOp::Or) {
        return "and와 or의 양쪽에는 close > open 같은 조건을 적으세요.";
    }
    if has(Kind::Event) {
        return "사건은 within(stock.vi.started, 10m)처럼 within으로 확인하세요.";
    }
    if has(Kind::Stock) || has(Kind::StockSet) {
        return "종목 목록에 있는지는 contains_stock(leader.suppliers, stock)으로 확인하세요.";
    }
    if has(Kind::Bool) {
        return "조건끼리는 and나 or로 이으세요.";
    }
    if has(Kind::Text) {
        return "글자는 글자하고만 ==나 !=로 견줄 수 있습니다.";
    }
    if has(Kind::Number) && (is_won(left) || is_won(right)) {
        return "금액이면 숫자 뒤에 원을 붙여 10000원처럼 적으세요.";
    }
    if is_pair(Kind::Number, Kind::Quantity) {
        return "주식 수이면 숫자 뒤에 주를 붙여 10주처럼 적으세요.";
    }
    if is_pair(Kind::Number, Kind::Ratio) {
        return "비율이면 숫자 뒤에 %를 붙여 3%처럼 적으세요.";
    }
    if is_pair(Kind::Price, Kind::Money) {
        return "가격은 한 주의 값이고 총액은 거래한 금액 전체입니다. 총액을 수량으로 나누면 가격이 됩니다.";
    }
    if has(Kind::Ratio) && (is_won(left) || is_won(right)) {
        return "가격이 얼마나 움직였는지는 (close - open) / open이나 change_from_prev_close_pct 같은 비율로 견주세요.";
    }
    "단위가 같은 값끼리 계산하세요."
}

#[cfg(test)]
mod tests {
    use super::*;
    use Kind::*;

    const ALL: [Kind; 13] = [
        Number, Ratio, Price, Money, Krw, Quantity, Duration, Bool, Text, Timestamp, Event, Stock,
        StockSet,
    ];

    #[test]
    fn table_matches_the_specification() {
        for (op, left, right, expected) in [
            (BinaryOp::Add, Price, Price, Some(Price)),
            (BinaryOp::Add, Price, Krw, Some(Price)),
            (BinaryOp::Sub, Krw, Money, Some(Money)),
            (BinaryOp::Add, Price, Quantity, None),
            (BinaryOp::Add, Price, Money, None),
            (BinaryOp::Add, Number, Ratio, None),
            (BinaryOp::Mul, Number, Price, Some(Price)),
            (BinaryOp::Mul, Ratio, Number, Some(Ratio)),
            (BinaryOp::Mul, Price, Quantity, Some(Money)),
            (BinaryOp::Mul, Quantity, Krw, None),
            (BinaryOp::Mul, Ratio, Quantity, Some(Quantity)),
            (BinaryOp::Mul, Ratio, Ratio, None),
            (BinaryOp::Mul, Price, Price, None),
            (BinaryOp::Div, Money, Quantity, Some(Price)),
            (BinaryOp::Div, Krw, Quantity, None),
            (BinaryOp::Div, Price, Krw, Some(Ratio)),
            (BinaryOp::Div, Number, Price, None),
            (BinaryOp::Div, Number, Number, Some(Number)),
            (BinaryOp::Div, Ratio, Ratio, None),
            (BinaryOp::Eq, Ratio, Number, Some(Bool)),
            (BinaryOp::Eq, Text, Text, Some(Bool)),
            (BinaryOp::Ne, Bool, Bool, Some(Bool)),
            (BinaryOp::Eq, Stock, Stock, None),
            (BinaryOp::Lt, Text, Text, None),
            (BinaryOp::Lt, Timestamp, Timestamp, Some(Bool)),
            (BinaryOp::Gt, Price, Number, None),
            (BinaryOp::Gt, Price, Krw, Some(Bool)),
            (BinaryOp::And, Bool, Bool, Some(Bool)),
            (BinaryOp::Or, Bool, Number, None),
        ] {
            assert_eq!(
                combine(op, left, right),
                expected,
                "{op:?} {left:?} {right:?}"
            );
        }
    }

    #[test]
    fn every_mismatch_has_advice() {
        for op in [
            BinaryOp::Add,
            BinaryOp::Mul,
            BinaryOp::Div,
            BinaryOp::Eq,
            BinaryOp::Lt,
            BinaryOp::And,
        ] {
            for left in ALL {
                for right in ALL {
                    if combine(op, left, right).is_none() {
                        assert!(explain_mismatch("?", op, left, right).ends_with('.'));
                    }
                }
            }
        }
    }
}
