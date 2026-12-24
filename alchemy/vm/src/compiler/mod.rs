//! Compiler for the Alchemy v1 text module consumed by the Rust VM.

mod lexer;
mod parser;

use std::borrow::Cow;
use std::collections::{HashMap, HashSet};
use std::fmt;

use crate::engine::{rounded, SCALE};
use crate::module::{Binary, Module, Node, Output, Unary, Value, Window};

use lexer::{is_keyword, korean_unit, Token};
use parser::{Expr, ExprId, ExprKind, Statement};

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
        }
    }
}

fn field(name: &str) -> Option<Kind> {
    Some(match name {
        "open"
        | "high"
        | "low"
        | "close"
        | "prev_day_close"
        | "reference_price"
        | "day_open"
        | "day_high"
        | "day_low"
        | "position.avg_entry_price" => Price,
        "volume" | "day_volume" | "position.shares" => Quantity,
        "traded_value" | "day_traded_value" => Money,
        "stock.ticker" | "stock.exchange" | "market.name" => Text,
        "bar_open_time" | "bar_close_time" => Timestamp,
        "change_from_prev_close_pct" | "position.return_pct" => Ratio,
        _ => return None,
    })
}

fn window(name: &str) -> Option<Window> {
    Some(match name {
        "sma" => Window::Average,
        "highest" => Window::Highest,
        "lowest" => Window::Lowest,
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
            "stock"
                | "market"
                | "position"
                | "bar_close"
                | "candle"
                | "stop_loss"
                | "plot"
                | "plot_marker"
                | "buy"
                | "sell"
        )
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
    if matches!(suffix, "shares" | "m") && raw.contains('.') {
        return Err(token.error("E_LITERAL", "분과 주 수량은 정수여야 합니다."));
    }
    let (kind, multiplier) = match suffix {
        "" => (Number, SCALE),
        "shares" => (Quantity, SCALE),
        "KRW" => (Krw, SCALE),
        "m" => (Duration, SCALE),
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
    let value = decimal_integer(raw, multiplier)
        .ok_or_else(|| token.error("E_LITERAL", "소수 6자리 또는 수치 범위를 초과했습니다."))?;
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
        Eq | Ne if a == b => Bool,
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
        result
    }

    fn expression(&mut self, id: ExprId, depth: usize) -> Result<Typed> {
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
                    self.push(Node::Field(name.to_string()), kind, true, None)
                } else {
                    return Err(token.error("E_NAME", format!("정의되지 않은 변수: {name}")));
                }
            }
            ExprKind::History(input, lag) => {
                let value = self.expression(*input, depth)?;
                let lag = self
                    .expression(*lag, depth)?
                    .integer(token, 0, "E_HISTORY")?;
                if !value.series {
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

    fn function(&mut self, token: &Token<'_>, args: &[ExprId], depth: usize) -> Result<Typed> {
        let name = token.text.as_ref();
        let window = window(name);
        if window.is_none() && !is_cross(name) {
            return Err(token.error("E_NAME", format!("지원하지 않는 값 반환 함수: {name}")));
        }
        let [a, b] = args else {
            return Err(token.error("E_ARITY", format!("{name}에는 인자 두 개가 필요합니다.")));
        };
        let a = self.expression(*a, depth)?;
        let b = self.expression(*b, depth)?;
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
            if !a.series || !matches!(a.kind, Price | Quantity) {
                return Err(token.error("E_TYPE", "가격 또는 거래량 시계열이 필요합니다."));
            }
            return Ok(self.push(Node::Window(op, a.node, size), a.kind, true, None));
        }
        if !a.series || !b.series || a.kind != b.kind || !a.kind.numeric() {
            return Err(token.error("E_UNIT", "단위가 같은 두 수치 시계열이 필요합니다."));
        }
        self.module.save_history(a.node, 1);
        self.module.save_history(b.node, 1);
        Ok(self.push(
            Node::Cross(name == "crosses_above", a.node, b.node),
            Bool,
            true,
            None,
        ))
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
            Statement::Call(expr) => return self.action(*expr, condition),
            Statement::Bind(token, value) => (token, *value, false),
            Statement::Signal(token, value) => (token, *value, true),
        };
        let name = token.text.as_ref();
        if is_reserved(name) || self.names.contains(name) {
            return Err(token.error("E_NAME", format!("이미 사용 중인 이름: {name}")));
        }
        let mut value = self.expression(value, 0)?;
        self.names.insert(name);
        if signal {
            if value.kind != Bool {
                return Err(token.error("E_TYPE", "신호에는 논리식이 필요합니다."));
            }
            self.module
                .outputs
                .push(Output::Signal(name.into(), value.node));
        } else {
            if value.kind == Krw {
                value.kind = Money;
            }
            self.locals.insert(name, value);
            self.module.outputs.push(Output::Eval(value.node));
        }
        Ok(())
    }

    fn action(&mut self, id: ExprId, condition: Option<usize>) -> Result<()> {
        let expr = &self.expressions[id];
        let token = &expr.token;
        let ExprKind::Call(args) = &expr.kind else {
            unreachable!()
        };
        let name = token.text.as_ref();
        let output = match (name, condition, args.as_slice()) {
            ("plot", None, [arg]) => {
                let value = self.expression(*arg, 0)?;
                if !value.kind.numeric() || !value.series {
                    return Err(token.error("E_TYPE", "plot에는 수치 시계열이 필요합니다."));
                }
                let label = match &self.expressions[*arg].kind {
                    ExprKind::Name(name) => name.to_string(),
                    _ => format!("plot_{}_{}", token.location.line, token.location.column),
                };
                Output::Plot(label, value.node)
            }
            ("buy" | "sell", Some(test), [arg]) => {
                let value = self.expression(*arg, 0)?;
                let quantity = value
                    .fixed
                    .filter(|v| value.kind == Quantity && *v >= SCALE && *v % SCALE == 0)
                    .ok_or_else(|| {
                        token.error("E_UNIT", "주문 수량은 1주 이상의 정수 상수여야 합니다.")
                    })?;
                if name == "buy" && self.module.stop_loss.is_none() {
                    return Err(
                        token.error("E_GUARD", "매수에는 guard { stop_loss = 3% }가 필요합니다.")
                    );
                }
                Output::Order(name == "buy", test, (quantity / SCALE) as i64)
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
    let minutes = u16::try_from(i128::from(period) / SCALE)
        .ok()
        .filter(|&minutes| kind == Duration && minutes != 0)
        .ok_or_else(|| {
            program
                .period
                .error("E_TYPE", "양의 정수 분 주기가 필요합니다.")
        })?;
    let mut compiler = Compiler {
        expressions: &program.expressions,
        locals: HashMap::new(),
        names: HashSet::new(),
        module: Module {
            minutes,
            stop_loss: None,
            nodes: Vec::new(),
            outputs: Vec::new(),
            history: HashMap::new(),
        },
    };
    if let Some(guard) = program.guard {
        let value = compiler.expression(guard, 0)?;
        let limit = value
            .fixed
            .filter(|v| value.kind == Ratio && (1..SCALE).contains(v))
            .ok_or_else(|| {
                program.expressions[guard]
                    .token
                    .error("E_GUARD", "손절은 0% 초과, 100% 미만의 상수여야 합니다.")
            })?;
        compiler.module.stop_loss = Some(limit as i64);
    }
    for stmt in &program.statements {
        compiler.statement(stmt, None)?;
    }
    Ok(compiler.module)
}
