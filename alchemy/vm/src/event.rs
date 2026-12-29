//! VM이 봉마다 내보내는 사건. `to_string()`은 시험용 탭 출력 모양이다.

use std::fmt::{Display, Formatter, Result};

use crate::engine::SCALE;
use crate::module::{Unit, Value};

// ---------------------------------------------------------------------------
// 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
// ---------------------------------------------------------------------------

#[derive(Clone, Copy)]
pub enum Side {
    Buy,
    Sell,
}

impl Side {
    pub fn name(self) -> &'static str {
        match self {
            Side::Buy => "buy",
            Side::Sell => "sell",
        }
    }
}

pub enum Event {
    Signal {
        name: String,
    },
    Plot {
        name: String,
        value: Value,
        color: String,
        panel: String,
        unit: Unit,
    },
    Marker {
        label: String,
        color: String,
        shape: String,
        /// 전략이 가격을 적지 않았으면 `None`, 적었지만 값을 모르면 `Missing`이다.
        price: Option<Value>,
    },
    Hline {
        value: Value,
        color: String,
        panel: String,
        unit: Unit,
    },
    Intent {
        side: Side,
        shares: i64,
        reason: &'static str,
        /// 주문을 낸 봉의 종가. 탭 출력에는 나오지 않는다.
        signal_price: Option<i64>,
        /// 탭 출력에는 나오지 않는다.
        conditions: Vec<Condition>,
    },
    Fill {
        side: Side,
        shares: i64,
        price: i64,
        /// 수수료와 세금(원). 탭 출력에는 나오지 않는다.
        fee: i64,
        tax: i64,
        /// 매도에만 있다. 수수료와 세금을 뺀 값이다.
        profit: Option<i64>,
        /// 주문을 낸 이유. 탭 출력에서는 같은 주문의 `intent` 줄에 있다.
        reason: &'static str,
    },
    Unfilled {
        side: Side,
        shares: i64,
        reason: &'static str,
    },
    /// 주문이 없어도 남기는 봉 하나의 조건 값과, 그 봉이 끝났을 때 가진 주식.
    Trace {
        conditions: Vec<Condition>,
        shares: i64,
        entry: Option<i64>,
        return_pct: Value,
    },
}

/// 한 봉에서 조건 하나가 가졌던 값.
pub struct Condition {
    pub text: String,
    pub unit: Unit,
    /// 왼쪽과 오른쪽 값. 두 값을 견주는 조건이 아니면 없다.
    pub compared: Option<(Value, Value)>,
    pub passed: Value,
}

impl Event {
    /// 차트에 그리기만 하는 사건인지. 사고파는 결과와는 상관없다.
    pub fn is_drawing(&self) -> bool {
        matches!(
            self,
            Event::Plot { .. } | Event::Marker { .. } | Event::Hline { .. }
        )
    }
}

impl Display for Event {
    fn fmt(&self, output: &mut Formatter<'_>) -> Result {
        match self {
            Event::Signal { name } => write!(output, "signal\t{name}"),
            Event::Plot {
                name,
                value,
                color,
                panel,
                ..
            } => {
                write!(output, "plot\t{name}\t{}", format_value(value))?;
                if color.is_empty() && panel.is_empty() {
                    return Ok(());
                }
                write!(output, "\t{color}\t{panel}")
            }
            Event::Marker {
                label,
                color,
                shape,
                price,
            } => {
                write!(output, "marker\t{label}\t{color}\t{shape}")?;
                write_optional(output, price.as_ref())
            }
            Event::Hline {
                value,
                color,
                panel,
                ..
            } => write!(output, "hline\t{}\t{color}\t{panel}", format_value(value)),
            Event::Intent {
                side,
                shares,
                reason,
                ..
            } => write!(output, "intent\t{}\t{shares}\t{reason}", side.name()),
            Event::Fill {
                side,
                shares,
                price,
                profit,
                ..
            } => {
                let price = format_value(&Value::Number(*price));
                write!(output, "fill\t{}\t{shares}\t{price}", side.name())?;
                write_optional(output, profit.map(Value::Number).as_ref())
            }
            Event::Unfilled {
                side,
                shares,
                reason,
            } => write!(output, "unfilled\t{}\t{shares}\t{reason}", side.name()),
            Event::Trace { shares, .. } => write!(output, "trace\t{shares}"),
        }
    }
}

pub(crate) fn format_value(value: &Value) -> String {
    let number = match value {
        Value::Missing => return "null".into(),
        Value::Bool(value) => return value.to_string(),
        Value::Text(value) => return value.clone(),
        Value::StockSet(codes) => return serde_json::json!(codes.as_ref()).to_string(),
        Value::Number(number) => *number,
    };
    let magnitude = i128::from(number).abs();
    let sign = if number < 0 { "-" } else { "" };
    let whole = magnitude / SCALE;
    if magnitude % SCALE == 0 {
        return format!("{sign}{whole}");
    }
    let fraction = format!("{:06}", magnitude % SCALE);
    format!("{sign}{whole}.{}", fraction.trim_end_matches('0'))
}

// ---------------------------------------------------------------------------
// 도우미: 이 파일 안에서만 쓴다. pub을 붙이지 않는다.
// ---------------------------------------------------------------------------

fn write_optional(output: &mut Formatter<'_>, value: Option<&Value>) -> Result {
    match value {
        Some(value) => write!(output, "\t{}", format_value(value)),
        None => Ok(()),
    }
}
