//! Compiler for the Alchemy v1 text module consumed by the Rust VM.

mod lexer;
mod parser;
mod source_text;

use std::borrow::Cow;
use std::collections::{BTreeMap, HashMap, HashSet};
use std::fmt;

use crate::engine::{rounded, SCALE};
use crate::module::{
    is_stock_set_field, Binary, Label, Level, Marker, Module, Node, Output, Period, Plot, Unary,
    Unit, Value, Window, MAX_INDICATORS, MAX_ORDER_SHARES, MAX_STOP_LOSS,
};

use lexer::{is_keyword, korean_unit, Token};
use parser::{Expr, ExprId, ExprKind, Statement};
use source_text::format_expression;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Diagnostic {
    pub line: usize,
    pub column: usize,
    pub code: &'static str,
    pub message: String,
}

impl Diagnostic {
    fn new(line: usize, column: usize, code: &'static str, message: impl Into<String>) -> Self {
        Self {
            line,
            column,
            code,
            message: message.into(),
        }
    }
}

impl fmt::Display for Diagnostic {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(
            f,
            "{}:{} {} {}",
            self.line, self.column, self.code, self.message
        )
    }
}

impl std::error::Error for Diagnostic {}

type Result<T> = std::result::Result<T, Diagnostic>;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Kind {
    Number,
    Ratio,
    Price,
    Money,
    Quantity,
    Krw,
    Duration,
    Bool,
    Text,
    Timestamp,
    Event,
    Stock,
    StockSet,
}
use Kind::*;

impl Kind {
    fn numeric(self) -> bool {
        matches!(self, Number | Ratio | Price | Money | Quantity | Krw)
    }

    fn name(self) -> &'static str {
        match self {
            Number => "number",
            Ratio => "ratio",
            Price => "price",
            Money => "money",
            Quantity => "quantity",
            Krw => "krw",
            Duration => "duration",
            Bool => "bool",
            Text => "string",
            Timestamp => "timestamp",
            Event => "event",
            Stock => "stock",
            StockSet => "stock set",
        }
    }

    fn unit(self) -> Unit {
        match self {
            Price | Money | Krw => Unit::Won,
            Ratio => Unit::Percent,
            Quantity => Unit::Shares,
            Timestamp => Unit::Time,
            Number | Duration | Bool | Text | Event | Stock | StockSet => Unit::Plain,
        }
    }
}

fn field(name: &str) -> Option<Kind> {
    Some(match name {
        "stock" => Stock,
        _ if is_stock_set_field(name) => StockSet,
        "open"
        | "high"
        | "low"
        | "close"
        | "prev_day_close"
        | "reference_price"
        | "day_open"
        | "day_high"
        | "day_low"
        | "position.avg_entry_price"
        | "leader.close" => Price,
        "volume" | "day_volume" | "position.shares" => Quantity,
        "traded_value" | "day_traded_value" => Money,
        "stock.ticker"
        | "stock.exchange"
        | "leader.ticker"
        | "market.name"
        | "market.sidecar.direction" => Text,
        "stock.vi.active" => Bool,
        "stock.vi.started"
        | "stock.vi.ended"
        | "market.sidecar.started"
        | "market.sidecar.ended" => Event,
        "bar_open_time" | "bar_close_time" => Timestamp,
        "change_from_prev_close_pct"
        | "leader.change_from_prev_close_pct"
        | "position.return_pct" => Ratio,
        _ => return None,
    })
}

fn window(name: &str) -> Option<Window> {
    Some(match name {
        "sma" => Window::Average,
        "highest" => Window::Highest,
        "lowest" => Window::Lowest,
        "ema" => Window::Exponential,
        "rsi" => Window::Strength,
        _ => return None,
    })
}

fn is_cross(name: &str) -> bool {
    matches!(name, "crosses_above" | "crosses_below")
}

fn is_reserved(name: &str) -> bool {
    is_keyword(name)
        || field(name).is_some()
        || window(name).is_some()
        || is_cross(name)
        || matches!(
            name,
            "leader"
                | "contains_stock"
                | "stock_count"
                | "market"
                | "position"
                | "bar_close"
                | "candle"
                | "stop_loss"
                | "plot"
                | "marker"
                | "hline"
                | "panel"
                | "within"
                | "buy"
                | "sell"
        )
}

const SECONDS_PER_MINUTE: i64 = 60;
const PANEL_CONTENT: &str = "panel 안에는 plot과 hline만 쓸 수 있습니다.";

fn named_color(name: &str) -> Option<&'static str> {
    Some(match name {
        "빨강" | "red" => "#E53935",
        "주황" | "orange" => "#FB8C00",
        "노랑" | "yellow" => "#FDD835",
        "초록" | "green" => "#43A047",
        "파랑" | "blue" => "#1E88E5",
        "보라" | "purple" => "#8E24AA",
        "회색" | "gray" => "#757575",
        "검정" | "black" => "#212121",
        _ => return None,
    })
}

fn is_hex_color(text: &str) -> bool {
    text.strip_prefix('#')
        .is_some_and(|hex| hex.len() == 6 && hex.bytes().all(|b| b.is_ascii_hexdigit()))
}

fn marker_shape(name: &str) -> Option<&'static str> {
    Some(match name {
        "원" | "circle" => "circle",
        "별" | "star" => "star",
        "위" | "up" => "up",
        "아래" | "down" => "down",
        _ => return None,
    })
}

fn unescape_string(text: &str) -> String {
    let mut chars = text[1..text.len() - 1].chars();
    let mut decoded = String::new();
    while let Some(ch) = chars.next() {
        decoded.push(if ch == '\\' {
            chars.next().expect("lexer validates escapes")
        } else {
            ch
        });
    }
    decoded
}

// The accepted multipliers are all powers of ten. Move the decimal point
// exactly, avoiding both binary floating point and large intermediate fractions.
fn decimal_integer(raw: &str, factor: i128) -> Option<i64> {
    let fraction_len = raw
        .split_once('.')
        .map_or(0, |(_, fraction)| fraction.len());
    let digits = raw.replace('.', "");
    let digits = digits.trim_start_matches('0');
    if digits.is_empty() {
        return Some(0);
    }
    let factor_digits = factor.ilog10() as usize;
    if fraction_len > factor_digits {
        let discard = fraction_len - factor_digits;
        let partition = digits.len().checked_sub(discard)?;
        let (integer, below_precision) = digits.split_at(partition);
        if below_precision.bytes().any(|ch| ch != b'0') {
            return None;
        }
        return integer.parse().ok();
    }
    let zeroes = factor_digits - fraction_len;
    if digits.len() + zeroes > 19 {
        return None;
    }
    digits
        .parse::<i64>()
        .ok()?
        .checked_mul(10_i64.pow(zeroes as u32))
}

fn literal(token: &Token<'_>) -> Result<(Kind, Value)> {
    match token.kind {
        "true" | "false" => return Ok((Bool, Value::Bool(token.kind == "true"))),
        "string" => return Ok((Text, Value::Text(unescape_string(&token.text)))),
        _ => {}
    }
    let split = token
        .text
        .find(|ch: char| !ch.is_ascii_digit() && ch != '.')
        .unwrap_or(token.text.len());
    let (raw, suffix) = token.text.split_at(split);
    if matches!(suffix, "shares" | "m" | "s") && raw.contains('.') {
        return Err(token.error("E_LITERAL", "시간과 주 수량은 정수여야 합니다."));
    }
    let (kind, multiplier) = match suffix {
        "" => (Number, SCALE),
        "shares" => (Quantity, SCALE),
        "KRW" => (Krw, SCALE),
        "m" | "s" => (Duration, SCALE),
        "%" => (Ratio, SCALE / 100),
        _ => {
            let (shares, factor) = korean_unit(suffix);
            if shares {
                let extra = raw.split_once('.').map_or(0_i64, |(_, fraction)| {
                    fraction.trim_end_matches('0').len() as i64
                });
                if extra > i64::from(factor.ilog10()) {
                    return Err(token.error("E_LITERAL", "주 수량은 정수여야 합니다."));
                }
            }
            (
                if shares { Quantity } else { Krw },
                SCALE * i128::from(factor),
            )
        }
    };
    let create_range_error =
        || token.error("E_LITERAL", "소수 6자리 또는 수치 범위를 초과했습니다.");
    let value = decimal_integer(raw, multiplier).ok_or_else(create_range_error)?;
    // 시간은 초로 센다. decimal_integer는 10의 거듭제곱만 곱할 수 있어 여기서 바꾼다.
    let value = match suffix {
        "m" => value.checked_mul(SECONDS_PER_MINUTE),
        _ => Some(value),
    }
    .ok_or_else(create_range_error)?;
    Ok((kind, Value::Number(value)))
}

fn binary_kind(op: Binary, mut a: Kind, mut b: Kind, token: &Token<'_>) -> Result<Kind> {
    use Binary::*;
    if a == Krw && matches!(b, Price | Money) {
        a = b;
    }
    if b == Krw && matches!(a, Price | Money) {
        b = a;
    }
    Ok(match op {
        And | Or if a == Bool && b == Bool => Bool,
        Eq | Ne | Lt | Le | Gt | Ge if matches!((a, b), (Number, Ratio) | (Ratio, Number)) => Bool,
        Eq | Ne if a == b && !matches!(a, Event | Stock | StockSet) => Bool,
        Lt | Le | Gt | Ge if a == b && (a.numeric() || a == Timestamp) => Bool,
        Add | Sub if a == b && a.numeric() => a,
        Mul if a == Number && b.numeric() => b,
        Mul | Div if b == Number && a.numeric() => a,
        Mul if matches!((a, b), (Price, Quantity) | (Quantity, Price)) => Money,
        Mul if a == Ratio && matches!(b, Price | Money | Quantity | Krw) => b,
        Mul if b == Ratio && matches!(a, Price | Money | Quantity | Krw) => a,
        Div if a == Money && b == Quantity => Price,
        Div if a == b && matches!(a, Price | Money | Quantity | Krw) => Ratio,
        _ => {
            return Err(token.error(
                "E_UNIT",
                format!(
                    "{} {} {}: 호환되지 않는 타입입니다.",
                    a.name(),
                    token.text,
                    b.name()
                ),
            ))
        }
    })
}

#[derive(Clone, Copy)]
struct Typed {
    node: usize,
    kind: Kind,
    series: bool,
    fixed: Option<i128>,
}

impl Typed {
    fn integer(self, token: &Token<'_>, minimum: u16, code: &'static str) -> Result<usize> {
        if let Some(value) = self.fixed {
            let integer = value / SCALE;
            if self.kind == Number
                && value % SCALE == 0
                && (i128::from(minimum)..=i128::from(u16::MAX)).contains(&integer)
            {
                return Ok(integer as usize);
            }
        }
        Err(token.error(
            code,
            format!("{minimum}~65535 범위의 정수 상수가 필요합니다."),
        ))
    }
}

struct Compiler<'p, 'a> {
    expressions: &'p [Expr<'a>],
    module: Module,
    locals: HashMap<&'p str, Typed>,
    names: HashSet<&'p str>,
    /// 노드마다의 종류. `module.nodes`와 순서가 같다.
    kinds: Vec<Kind>,
    /// 노드를 처음 만든 수식. 변수로 쓴 조건도 원래 수식으로 보여 주려고 둔다.
    sources: HashMap<usize, ExprId>,
}

impl<'p, 'a> Compiler<'p, 'a> {
    fn push(&mut self, node: Node, kind: Kind, series: bool, fixed: Option<i128>) -> Typed {
        let result = Typed {
            node: self.module.nodes.len(),
            kind,
            series,
            fixed,
        };
        self.module.nodes.push(node);
        self.kinds.push(kind);
        result
    }

    fn expression(&mut self, id: ExprId, depth: usize) -> Result<Typed> {
        let value = self.build_nodes(id, depth)?;
        self.sources.entry(value.node).or_insert(id);
        Ok(value)
    }

    fn build_nodes(&mut self, id: ExprId, depth: usize) -> Result<Typed> {
        let expr = &self.expressions[id];
        let token = &expr.token;
        if depth > 256 {
            return Err(token.error("E_DEPTH", "수식 깊이 제한을 초과했습니다."));
        }
        let depth = depth + 1;
        Ok(match &expr.kind {
            ExprKind::Literal => {
                let (kind, literal) = literal(token)?;
                let fixed = match literal {
                    Value::Number(number) => Some(i128::from(number)),
                    _ => None,
                };
                self.push(Node::Const(literal), kind, false, fixed)
            }
            ExprKind::Name(name) => {
                if let Some(value) = self.locals.get(name.as_ref()) {
                    *value
                } else if let Some(kind) = field(name) {
                    // 관계는 평가 시점에 조회한다. 이력은 판정 결과나 개수에 적용한다.
                    let series = !matches!(kind, Stock | StockSet);
                    self.push(Node::Field(name.to_string()), kind, series, None)
                } else {
                    return Err(token.error("E_NAME", format!("정의되지 않은 변수: {name}")));
                }
            }
            ExprKind::History(input, lag) => {
                let value = self.expression(*input, depth)?;
                let lag = self
                    .expression(*lag, depth)?
                    .integer(token, 0, "E_HISTORY")?;
                if !value.series || value.kind == Event {
                    return Err(token.error("E_HISTORY", "시계열만 이력을 참조할 수 있습니다."));
                }
                self.module.save_history(value.node, lag);
                self.push(Node::Lag(value.node, lag), value.kind, true, None)
            }
            ExprKind::Call(args) => return self.function(token, args, depth),
            ExprKind::Unary(op, input) => {
                let value = self.expression(*input, depth)?;
                let fixed = match op {
                    Unary::Neg if value.kind.numeric() => value.fixed.map(|v| -v),
                    Unary::Not if value.kind == Bool => None,
                    _ => {
                        return Err(
                            token.error("E_TYPE", "단항 연산자의 인자 타입이 맞지 않습니다.")
                        )
                    }
                };
                self.push(
                    Node::Unary(*op, value.node),
                    value.kind,
                    value.series,
                    fixed,
                )
            }
            ExprKind::Binary(op, left, right) => {
                let a = self.expression(*left, depth)?;
                let b = self.expression(*right, depth)?;
                let kind = binary_kind(*op, a.kind, b.kind, token)?;
                if matches!(op, Binary::Div) && b.fixed == Some(0) {
                    return Err(token.error("E_ZERO", "0으로 나눌 수 없습니다."));
                }
                let range_error = || token.error("E_RANGE", "상수 연산의 범위를 초과했습니다.");
                let fixed = match (op, a.fixed, b.fixed) {
                    (Binary::Add, Some(a), Some(b)) => Some(a + b),
                    (Binary::Sub, Some(a), Some(b)) => Some(a - b),
                    (Binary::Mul, Some(a), Some(b)) => Some(i128::from(
                        rounded(a * b, SCALE).map_err(|_| range_error())?,
                    )),
                    _ => None,
                };
                if fixed.is_some_and(|n| i64::try_from(n).is_err()) {
                    return Err(range_error());
                }
                self.push(
                    Node::Binary(*op, a.node, b.node),
                    kind,
                    a.series || b.series,
                    fixed,
                )
            }
        })
    }

    fn push_indicator(&mut self, token: &Token<'_>, node: Node, kind: Kind) -> Result<Typed> {
        let result = self.push(node, kind, true, None);
        if self.module.has_too_many_indicators() {
            return Err(token.error(
                "E_RESOURCE",
                format!("지표는 {MAX_INDICATORS}개까지 쓸 수 있습니다."),
            ));
        }
        Ok(result)
    }

    fn function(&mut self, token: &Token<'_>, args: &[ExprId], depth: usize) -> Result<Typed> {
        let name = token.text.as_ref();
        if matches!(name, "contains_stock" | "stock_count") {
            return self.stock_function(token, args, depth);
        }
        let window = window(name);
        if window.is_none() && !is_cross(name) && name != "within" {
            return Err(token.error("E_NAME", format!("지원하지 않는 값 반환 함수: {name}")));
        }
        let [a, b] = args else {
            return Err(token.error("E_ARITY", format!("{name}에는 인자 두 개가 필요합니다.")));
        };
        let a = self.expression(*a, depth)?;
        let b = self.expression(*b, depth)?;
        if name == "within" {
            return self.within(token, a, b);
        }
        if let Some(op) = window {
            let size = b.integer(
                token,
                1,
                if b.kind == Number {
                    "E_WINDOW"
                } else {
                    "E_UNIT"
                },
            )?;
            let is_price_only = matches!(op, Window::Exponential | Window::Strength);
            if is_price_only && (!a.series || a.kind != Price) {
                return Err(token.error("E_TYPE", "가격 시계열이 필요합니다."));
            }
            if !a.series || !matches!(a.kind, Price | Quantity) {
                return Err(token.error("E_TYPE", "가격 또는 거래량 시계열이 필요합니다."));
            }
            let kind = match op {
                Window::Strength => Number,
                _ => a.kind,
            };
            return self.push_indicator(token, Node::Window(op, a.node, size), kind);
        }
        if !a.series || !b.series || a.kind != b.kind || !a.kind.numeric() {
            return Err(token.error("E_UNIT", "단위가 같은 두 수치 시계열이 필요합니다."));
        }
        self.module.save_history(a.node, 1);
        self.module.save_history(b.node, 1);
        self.push_indicator(
            token,
            Node::Cross(name == "crosses_above", a.node, b.node),
            Bool,
        )
    }

    fn stock_function(
        &mut self,
        token: &Token<'_>,
        args: &[ExprId],
        depth: usize,
    ) -> Result<Typed> {
        let name = token.text.as_ref();
        let (set, member) = match (name, args) {
            ("stock_count", [set]) => (*set, None),
            ("contains_stock", [set, member]) => (*set, Some(*member)),
            ("stock_count", _) => {
                return Err(token.error("E_ARITY", "stock_count에는 인자 한 개가 필요합니다."))
            }
            _ => return Err(token.error("E_ARITY", "contains_stock에는 인자 두 개가 필요합니다.")),
        };
        let stocks = self.expression(set, depth)?;
        if stocks.kind != StockSet {
            return Err(self.expressions[set].token.error(
                "E_TYPE",
                format!("{name}의 첫 인자는 종목 집합이어야 합니다."),
            ));
        }
        let Some(member) = member else {
            return Ok(self.push(Node::StockCount(stocks.node), Number, true, None));
        };
        let stock = self.expression(member, depth)?;
        if stock.kind != Stock {
            return Err(self.expressions[member].token.error(
                "E_TYPE",
                "contains_stock의 두 번째 인자는 평가 대상 종목(stock)이어야 합니다.",
            ));
        }
        Ok(self.push(
            Node::ContainsStock(stocks.node, stock.node),
            Bool,
            true,
            None,
        ))
    }

    fn within(&mut self, token: &Token<'_>, event: Typed, lookback: Typed) -> Result<Typed> {
        if event.kind != Event {
            return Err(token.error(
                "E_TYPE",
                "within의 첫 인자에는 stock.vi.started 같은 사건이 필요합니다.",
            ));
        }
        let scale = SCALE * i128::from(SECONDS_PER_MINUTE);
        let minutes = lookback
            .fixed
            .filter(|value| lookback.kind == Duration && *value > 0 && value % scale == 0)
            .and_then(|value| u16::try_from(value / scale).ok())
            .ok_or_else(|| {
                token.error("E_UNIT", "돌아볼 시간은 10m처럼 1~65535분으로 적으세요.")
            })?;
        self.push_indicator(token, Node::Within(event.node, usize::from(minutes)), Bool)
    }

    fn statement(&mut self, stmt: &'p Statement<'a>, condition: Option<usize>) -> Result<()> {
        let (token, value, signal) = match stmt {
            Statement::If(token, expr, body) => {
                if condition.is_some()
                    || body.is_empty()
                    || body.iter().any(|stmt| !matches!(stmt, Statement::Call(_)))
                {
                    return Err(token.error("E_SYNTAX", "if 본문에는 매수·매도만 쓸 수 있습니다."));
                }
                let test = self.expression(*expr, 0)?;
                if test.kind != Bool {
                    return Err(token.error("E_TYPE", "if 조건에는 논리식이 필요합니다."));
                }
                for action in body {
                    self.statement(action, Some(test.node))?;
                }
                return Ok(());
            }
            Statement::Panel(call, body) => return self.panel(*call, body),
            Statement::Call(expr) => return self.action(*expr, condition),
            Statement::Bind(token, value) => (token, *value, false),
            Statement::Signal(token, value) => (token, *value, true),
        };
        let name = token.text.as_ref();
        if is_reserved(name) || self.names.contains(name) {
            return Err(token.error("E_NAME", format!("이미 사용 중인 이름: {name}")));
        }
        let value = self.expression(value, 0)?;
        self.names.insert(name);
        if signal {
            if value.kind != Bool {
                return Err(token.error("E_TYPE", "신호에는 논리식이 필요합니다."));
            }
            self.module
                .outputs
                .push(Output::Signal(name.into(), value.node));
        } else {
            self.locals.insert(name, value);
            self.module.outputs.push(Output::Eval(value.node));
        }
        Ok(())
    }

    fn panel(&mut self, id: ExprId, body: &[Statement<'_>]) -> Result<()> {
        let expressions = self.expressions;
        let token = &expressions[id].token;
        let ExprKind::Call(args) = &expressions[id].kind else {
            unreachable!()
        };
        let [title] = args.as_slice() else {
            return Err(token.error("E_CALL", "panel에는 칸 이름 하나가 필요합니다."));
        };
        let title = self.text(*title)?;
        if title.is_empty() || body.is_empty() {
            return Err(token.error("E_SYNTAX", "panel에는 이름과 plot 또는 hline이 필요합니다."));
        }
        for statement in body {
            let Statement::Call(call) = statement else {
                return Err(token.error("E_SYNTAX", PANEL_CONTENT));
            };
            let ExprKind::Call(args) = &expressions[*call].kind else {
                unreachable!()
            };
            let token = &expressions[*call].token;
            let output = match token.text.as_ref() {
                "plot" => self.plot(token, args, &title)?,
                "hline" => self.hline(token, args, &title)?,
                _ => return Err(token.error("E_SYNTAX", PANEL_CONTENT)),
            };
            self.module.outputs.push(output);
        }
        Ok(())
    }

    fn plot(&mut self, token: &Token<'_>, args: &[ExprId], panel: &str) -> Result<Output> {
        let (value_id, color) = match args {
            [value] => (*value, String::new()),
            [value, color] => (*value, self.color(*color)?),
            _ => return Err(token.error("E_CALL", "plot 호출의 위치 또는 인자 수를 확인하세요.")),
        };
        let value = self.expression(value_id, 0)?;
        if !value.kind.numeric() || !value.series {
            return Err(token.error("E_TYPE", "plot에는 수치 시계열이 필요합니다."));
        }
        let name = match &self.expressions[value_id].kind {
            ExprKind::Name(name) => name.to_string(),
            _ => format!("plot_{}_{}", token.location.line, token.location.column),
        };
        self.label_unit(value);
        Ok(Output::Plot(Plot {
            name,
            node: value.node,
            color,
            panel: panel.into(),
        }))
    }

    fn marker(&mut self, token: &Token<'_>, args: &[ExprId]) -> Result<Output> {
        // 가격은 글자가 아니므로 색과 모양을 생략해도 마지막 인자로 구분할 수 있다.
        let (args, price) = match args {
            [rest @ .., last] if rest.len() >= 2 && !self.is_text(*last) => (rest, Some(*last)),
            _ => (args, None),
        };
        let (when, label, style) = match args {
            [when, label, style @ ..] if style.len() <= 2 => (*when, *label, style),
            _ => {
                return Err(token.error(
                    "E_CALL",
                    "marker(조건, \"글자\", \"색\", \"모양\", 가격) 순서로 적으세요. 색, 모양, 가격은 생략할 수 있습니다.",
                ))
            }
        };
        let test = self.expression(when, 0)?;
        if test.kind != Bool || !test.series {
            return Err(token.error("E_TYPE", "marker의 첫 인자에는 시계열 조건이 필요합니다."));
        }
        let label = self.text(label)?;
        let color = match style.first() {
            Some(color) => self.color(*color)?,
            None => String::new(),
        };
        let shape = match style.get(1) {
            Some(shape) => self.shape(*shape)?,
            None => "circle",
        };
        let price = price.map(|price| self.marker_price(price)).transpose()?;
        Ok(Output::Marker(Marker {
            when: test.node,
            label,
            color,
            shape: shape.into(),
            price,
        }))
    }

    fn marker_price(&mut self, id: ExprId) -> Result<usize> {
        let price = self.expression(id, 0)?;
        if !matches!(price.kind, Price | Krw) {
            return Err(self.expressions[id].token.error(
                "E_UNIT",
                "표식의 위치에는 low나 80000원 같은 가격이 필요합니다.",
            ));
        }
        Ok(price.node)
    }

    fn hline(&mut self, token: &Token<'_>, args: &[ExprId], panel: &str) -> Result<Output> {
        let (value, color) = match args {
            [value] => (*value, String::new()),
            [value, color] => (*value, self.color(*color)?),
            _ => return Err(token.error("E_CALL", "hline(값, \"색\") 순서로 적으세요.")),
        };
        let level = self.expression(value, 0)?;
        if level.fixed.is_none() {
            return Err(token.error(
                "E_TYPE",
                "hline에는 80000원이나 30처럼 고정된 값이 필요합니다. 움직이는 값은 plot으로 그리세요.",
            ));
        }
        if panel.is_empty() && level.kind != Krw {
            return Err(token.error(
                "E_UNIT",
                "가격 칸의 hline에는 80000원처럼 원 단위가 필요합니다.",
            ));
        }
        self.label_unit(level);
        Ok(Output::Level(Level {
            node: level.node,
            color,
            panel: panel.into(),
        }))
    }

    fn label_unit(&mut self, value: Typed) {
        let label = Label {
            unit: value.kind.unit(),
            text: String::new(),
        };
        self.module.labels.insert(value.node, label);
    }

    fn label_conditions(&mut self, test: usize) {
        for node in self.module.split_conditions(test) {
            let label = Label {
                unit: self.compared_unit(node),
                text: format_expression(self.expressions, self.sources[&node]),
            };
            self.module.labels.insert(node, label);
        }
    }

    /// 비율은 `0.03`처럼 단위 없는 수와도 견줄 수 있어 한쪽만 비율이어도 %로 본다.
    fn compared_unit(&self, node: usize) -> Unit {
        let Some((left, right)) = self.module.nodes[node].compared() else {
            return Unit::Plain;
        };
        let kinds = [self.kinds[left], self.kinds[right]];
        if kinds.contains(&Ratio) {
            return Unit::Percent;
        }
        kinds[0].unit()
    }

    fn is_text(&self, id: ExprId) -> bool {
        let expr = &self.expressions[id];
        matches!(expr.kind, ExprKind::Literal) && expr.token.kind == "string"
    }

    fn text(&self, id: ExprId) -> Result<String> {
        let expr = &self.expressions[id];
        if !self.is_text(id) {
            return Err(expr
                .token
                .error("E_TYPE", "큰따옴표로 감싼 글자가 필요합니다."));
        }
        let text = unescape_string(&expr.token.text);
        // 탭은 VM 출력의 칸을 나누는 문자라 글자에 들어가면 결과가 깨진다.
        if text.chars().any(char::is_control) {
            return Err(expr
                .token
                .error("E_LITERAL", "글자에 탭 같은 제어 문자를 쓸 수 없습니다."));
        }
        Ok(text)
    }

    fn color(&self, id: ExprId) -> Result<String> {
        let text = self.text(id)?;
        if is_hex_color(&text) {
            return Ok(text.to_ascii_uppercase());
        }
        named_color(&text).map(str::to_string).ok_or_else(|| {
            self.expressions[id].token.error(
                "E_COLOR",
                "색은 빨강, 주황, 노랑, 초록, 파랑, 보라, 회색, 검정 또는 #RRGGBB로 적으세요.",
            )
        })
    }

    fn shape(&self, id: ExprId) -> Result<&'static str> {
        marker_shape(&self.text(id)?).ok_or_else(|| {
            self.expressions[id]
                .token
                .error("E_SHAPE", "모양은 원, 별, 위, 아래 중 하나로 적으세요.")
        })
    }

    fn order(&self, token: &Token<'_>, test: usize, value: Typed) -> Result<Output> {
        let buy = token.text == "buy";
        // 상수 나눗셈도 fixed가 없을 수 있다. 실행 시점에 값이 정해지는 식만 구분한다.
        if !buy && value.series {
            if value.kind != Quantity {
                return Err(token.error("E_UNIT", "매도 수량식은 주 단위여야 합니다."));
            }
            return Ok(Output::SellExpr {
                test,
                quantity: value.node,
            });
        }

        let quantity = value
            .fixed
            .filter(|v| value.kind == Quantity && *v >= SCALE && *v % SCALE == 0)
            .ok_or_else(|| token.error("E_UNIT", "주문 수량은 1주 이상의 정수 상수여야 합니다."))?;
        if buy && self.module.stop_loss.is_none() {
            return Err(token.error("E_GUARD", "매수에는 guard { stop_loss = 3% }가 필요합니다."));
        }
        let shares = quantity / SCALE;
        if shares > i128::from(MAX_ORDER_SHARES) {
            return Err(token.error(
                "E_LIMIT",
                format!("한 번에 {MAX_ORDER_SHARES}주까지 주문할 수 있습니다."),
            ));
        }
        Ok(Output::Order(buy, test, shares as i64))
    }

    fn action(&mut self, id: ExprId, condition: Option<usize>) -> Result<()> {
        let expr = &self.expressions[id];
        let token = &expr.token;
        let ExprKind::Call(args) = &expr.kind else {
            unreachable!()
        };
        let name = token.text.as_ref();
        let output = match (name, condition, args.as_slice()) {
            ("plot", None, args) => self.plot(token, args, "")?,
            ("marker", None, args) => self.marker(token, args)?,
            ("hline", None, args) => self.hline(token, args, "")?,
            ("buy" | "sell", Some(test), [arg]) => {
                let value = self.expression(*arg, 0)?;
                let order = self.order(token, test, value)?;
                self.label_conditions(test);
                order
            }
            _ => {
                return Err(token.error(
                    "E_CALL",
                    format!("{name} 호출의 위치 또는 인자 수를 확인하세요."),
                ))
            }
        };
        self.module.outputs.push(output);
        Ok(())
    }
}

/// Compile UTF-8 Alchemy source to the same typed module that the VM runs.
pub fn compile(source: &str) -> Result<Module> {
    let source = source.strip_prefix('\u{feff}').unwrap_or(source);
    let source = if source.contains('\r') {
        Cow::Owned(source.replace("\r\n", "\n").replace('\r', "\n"))
    } else {
        Cow::Borrowed(source)
    };
    let program = parser::parse(&source)?;
    let (kind, Value::Number(period)) = literal(&program.period)? else {
        unreachable!()
    };
    let period = u32::try_from(i128::from(period) / SCALE)
        .ok()
        .filter(|_| kind == Duration)
        .and_then(Period::from_seconds)
        .ok_or_else(|| {
            program.period.error(
                "E_TYPE",
                "주기는 1m이나 10s처럼 양의 정수 분 또는 초로 적으세요.",
            )
        })?;
    let mut compiler = Compiler {
        expressions: &program.expressions,
        locals: HashMap::new(),
        names: HashSet::new(),
        kinds: Vec::new(),
        sources: HashMap::new(),
        module: Module {
            period,
            stop_loss: None,
            nodes: Vec::new(),
            outputs: Vec::new(),
            history: HashMap::new(),
            labels: BTreeMap::new(),
        },
    };
    if let Some(guard) = program.guard {
        let value = compiler.expression(guard, 0)?;
        let limit = value
            .fixed
            .filter(|v| value.kind == Ratio && (1..=i128::from(MAX_STOP_LOSS)).contains(v))
            .ok_or_else(|| {
                program.expressions[guard]
                    .token
                    .error("E_GUARD", "손절은 0% 초과, 30% 이하의 상수여야 합니다.")
            })?;
        compiler.module.stop_loss = Some(limit as i64);
    }
    for stmt in &program.statements {
        compiler.statement(stmt, None)?;
    }
    Ok(compiler.module)
}
