use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::fmt::{self, Display, Formatter, Write as _};
use std::sync::Arc;

pub type Result<T> = std::result::Result<T, String>;

// 저장된 모듈로도 한도를 우회할 수 없도록 컴파일러와 로더가 함께 쓴다.
pub const MAX_STOP_LOSS: i64 = 300_000; // 30%
pub const MAX_ORDER_SHARES: i64 = 10_000;
pub const MAX_INDICATORS: usize = 100;

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Value {
    Number(i64),
    Bool(bool),
    Text(String),
    /// 같은 봉에서 여러 조건이 참조해도 종목 목록을 복사하지 않는다.
    StockSet(Arc<BTreeSet<String>>),
    Missing,
}

impl Value {
    /// 관계 서버가 돌려준 종목 코드 목록. 모름(None)과 확인한 빈 집합을 구분한다.
    pub fn stock_set(codes: Option<Vec<String>>) -> Self {
        match codes {
            Some(codes) => Self::StockSet(Arc::new(codes.into_iter().collect())),
            None => Self::Missing,
        }
    }
}

pub fn is_stock_set_field(name: &str) -> bool {
    matches!(name, "leader.suppliers" | "leader.customers")
}

/// 봉 하나의 길이. 0초이거나 65535분보다 긴 봉은 만들 수 없다.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Period {
    seconds: u32,
}

impl Period {
    const MAX_SECONDS: u32 = u16::MAX as u32 * 60;

    pub fn from_seconds(seconds: u32) -> Option<Self> {
        (1..=Self::MAX_SECONDS)
            .contains(&seconds)
            .then_some(Self { seconds })
    }

    pub fn seconds(self) -> i64 {
        i64::from(self.seconds)
    }

    /// 예전 `.albc`는 분을 단위 없이 적었다. 그 파일도 읽도록 분은 그대로 두고 초에만 `s`를 붙인다.
    fn to_operand(self) -> String {
        self.to_string().trim_end_matches('m').into()
    }

    fn from_operand(text: &str) -> Result<Self> {
        let seconds = match text.strip_suffix('s') {
            Some(seconds) => Some(parse::<u32>(seconds)?),
            None => parse::<u32>(text)?.checked_mul(60),
        };
        seconds
            .and_then(Self::from_seconds)
            .ok_or_else(|| "유효하지 않은 주기".into())
    }
}

/// 분으로 나누어떨어지면 `1m`, 아니면 `10s`처럼 적는다.
impl Display for Period {
    fn fmt(&self, output: &mut Formatter<'_>) -> fmt::Result {
        match (self.seconds / 60, self.seconds % 60) {
            (minutes, 0) => write!(output, "{minutes}m"),
            _ => write!(output, "{}s", self.seconds),
        }
    }
}

/// 화면에 보여 줄 값의 단위. 계산에는 쓰지 않는다.
#[derive(Clone, Copy, Default, PartialEq, Eq)]
pub enum Unit {
    #[default]
    Plain,
    Won,
    Percent,
    Shares,
    Time,
}

impl Unit {
    fn opcode(self) -> &'static str {
        match self {
            Unit::Plain => "PLAIN",
            Unit::Won => "WON",
            Unit::Percent => "PERCENT",
            Unit::Shares => "SHARES",
            Unit::Time => "TIME",
        }
    }

    fn from_opcode(opcode: &str) -> Result<Self> {
        Ok(match opcode {
            "PLAIN" => Unit::Plain,
            "WON" => Unit::Won,
            "PERCENT" => Unit::Percent,
            "SHARES" => Unit::Shares,
            "TIME" => Unit::Time,
            _ => return Err(format!("지원하지 않는 단위: {opcode}")),
        })
    }
}

/// 노드를 화면에 설명할 때만 쓰는 정보. 없어도 전략은 똑같이 실행된다.
#[derive(Clone, Default)]
pub struct Label {
    pub unit: Unit,
    /// 조건을 적은 코드. 선과 기준선은 비어 있다.
    pub text: String,
}

#[derive(Clone, Copy)]
pub enum Unary {
    Neg,
    Not,
}

#[derive(Clone, Copy)]
pub enum Binary {
    Add,
    Sub,
    Mul,
    Div,
    Eq,
    Ne,
    Lt,
    Le,
    Gt,
    Ge,
    And,
    Or,
}

#[derive(Clone, Copy)]
pub enum Window {
    Average,
    Highest,
    Lowest,
    Exponential,
    Strength,
}

#[derive(Clone)]
pub enum Node {
    Const(Value),
    Field(String),
    /// 집합 노드 번호와 평가 대상 종목 노드 번호
    ContainsStock(usize, usize),
    StockCount(usize),
    Unary(Unary, usize),
    Binary(Binary, usize, usize),
    Lag(usize, usize),
    Window(Window, usize, usize),
    Cross(bool, usize, usize),
    /// 사건 노드와 돌아볼 시간(분)
    Within(usize, usize),
}

impl Node {
    /// 봉마다 상태를 갱신해야 하는 노드인지 알려 준다.
    pub fn is_indicator(&self) -> bool {
        matches!(self, Node::Window(..) | Node::Cross(..) | Node::Within(..))
    }

    /// 두 값을 견주는 노드면 왼쪽과 오른쪽 노드를 준다.
    pub fn compared(&self) -> Option<(usize, usize)> {
        use Binary::{Eq, Ge, Gt, Le, Lt, Ne};
        match self {
            Node::Binary(Eq | Ne | Lt | Le | Gt | Ge, left, right)
            | Node::Cross(_, left, right) => Some((*left, *right)),
            _ => None,
        }
    }
}

pub struct Plot {
    pub name: String,
    pub node: usize,
    /// `#RRGGBB`. 비어 있으면 화면의 기본색을 쓴다.
    pub color: String,
    /// 비어 있으면 가격과 같은 칸에 그린다.
    pub panel: String,
}

pub struct Marker {
    pub when: usize,
    pub label: String,
    pub color: String,
    pub shape: String,
    /// 표식을 그릴 가격. 없으면 화면이 봉 가까이에 자리를 정한다.
    pub price: Option<usize>,
}

/// 가로 기준선. 봉마다 바뀌지 않으므로 첫 봉에서 한 번만 내보낸다.
pub struct Level {
    pub node: usize,
    pub color: String,
    pub panel: String,
}

pub enum Output {
    Eval(usize),
    Signal(String, usize),
    Plot(Plot),
    Marker(Marker),
    Level(Level),
    Order(bool, usize, i64),
    /// 두 값 모두 노드 번호다. SELL의 마지막 인자는 고정 주 수다.
    SellExpr {
        test: usize,
        quantity: usize,
    },
}

pub struct Module {
    pub period: Period,
    pub stop_loss: Option<i64>,
    pub nodes: Vec<Node>,
    pub outputs: Vec<Output>,
    pub history: HashMap<usize, usize>,
    pub labels: BTreeMap<usize, Label>,
}

fn parse<T: std::str::FromStr>(text: &str) -> Result<T> {
    text.parse().map_err(|_| format!("잘못된 피연산자: {text}"))
}

fn decode(text: &str) -> Result<String> {
    let hex = text.strip_prefix('x').ok_or("문자열 태그가 필요합니다.")?;
    if !hex.is_ascii() || hex.len() % 2 != 0 {
        return Err("잘못된 문자열 인코딩".into());
    }
    let bytes = (0..hex.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&hex[i..i + 2], 16).map_err(|e| e.to_string()))
        .collect::<Result<Vec<_>>>()?;
    String::from_utf8(bytes).map_err(|e| e.to_string())
}

fn encode(text: &str) -> String {
    let mut output = String::with_capacity(1 + text.len() * 2);
    output.push('x');
    for byte in text.bytes() {
        write!(output, "{byte:02x}").expect("writing to a String cannot fail");
    }
    output
}

impl Module {
    pub fn to_text(&self) -> Result<String> {
        use Binary::*;
        let mut text = format!(
            "ALCHEMY 1 {} {}\n",
            self.period.to_operand(),
            self.stop_loss.unwrap_or(0)
        );
        for node in &self.nodes {
            match node {
                Node::Const(Value::Number(value)) => writeln!(text, "NUM {value}"),
                Node::Const(Value::Bool(value)) => writeln!(text, "FLAG {value}"),
                Node::Const(Value::Text(value)) => writeln!(text, "TEXT {}", encode(value)),
                Node::Const(Value::Missing) => {
                    return Err("값없음은 상수 명령으로 저장할 수 없습니다.".into())
                }
                Node::Const(Value::StockSet(_)) => {
                    return Err("관계 목록은 상수 명령으로 저장할 수 없습니다.".into())
                }
                Node::Field(name) => writeln!(text, "FIELD {name}"),
                Node::ContainsStock(set, stock) => writeln!(text, "CONTAINS_STOCK {set} {stock}"),
                Node::StockCount(set) => writeln!(text, "STOCK_COUNT {set}"),
                Node::Unary(op, arg) => {
                    let opcode = match op {
                        Unary::Neg => "NEG",
                        Unary::Not => "NOT",
                    };
                    writeln!(text, "{opcode} {arg}")
                }
                Node::Binary(op, a, b) => {
                    let opcode = match op {
                        Add => "ADD",
                        Sub => "SUB",
                        Mul => "MUL",
                        Div => "DIV",
                        Eq => "EQ",
                        Ne => "NE",
                        Lt => "LT",
                        Le => "LE",
                        Gt => "GT",
                        Ge => "GE",
                        And => "AND",
                        Or => "OR",
                    };
                    writeln!(text, "{opcode} {a} {b}")
                }
                Node::Lag(arg, lag) => writeln!(text, "LAG {arg} {lag}"),
                Node::Window(op, arg, size) => {
                    let opcode = match op {
                        Window::Average => "SMA",
                        Window::Highest => "HIGHEST",
                        Window::Lowest => "LOWEST",
                        Window::Exponential => "EMA",
                        Window::Strength => "RSI",
                    };
                    writeln!(text, "{opcode} {arg} {size}")
                }
                Node::Within(event, minutes) => writeln!(text, "WITHIN {event} {minutes}"),
                Node::Cross(above, a, b) => {
                    let opcode = if *above {
                        "CROSSES_ABOVE"
                    } else {
                        "CROSSES_BELOW"
                    };
                    writeln!(text, "{opcode} {a} {b}")
                }
            }
            .expect("writing to a String cannot fail");
        }
        text.push_str("OUTPUTS\n");
        for output in &self.outputs {
            match output {
                Output::Eval(node) => writeln!(text, "EVAL {node}"),
                Output::Signal(name, node) => writeln!(text, "SIGNAL {} {node}", encode(name)),
                Output::Plot(plot) => {
                    write!(text, "PLOT {} {}", encode(&plot.name), plot.node)
                        .expect("writing to a String cannot fail");
                    if plot.color.is_empty() && plot.panel.is_empty() {
                        writeln!(text)
                    } else {
                        writeln!(text, " {} {}", encode(&plot.color), encode(&plot.panel))
                    }
                }
                Output::Marker(marker) => {
                    write!(
                        text,
                        "MARKER {} {} {} {}",
                        marker.when,
                        encode(&marker.label),
                        encode(&marker.color),
                        encode(&marker.shape)
                    )
                    .expect("writing to a String cannot fail");
                    match marker.price {
                        Some(price) => writeln!(text, " {price}"),
                        None => writeln!(text),
                    }
                }
                Output::Level(level) => writeln!(
                    text,
                    "HLINE {} {} {}",
                    level.node,
                    encode(&level.color),
                    encode(&level.panel)
                ),
                Output::Order(buy, test, shares) => {
                    let opcode = if *buy { "BUY" } else { "SELL" };
                    writeln!(text, "{opcode} {test} {shares}")
                }
                Output::SellExpr { test, quantity } => {
                    writeln!(text, "SELL_EXPR {test} {quantity}")
                }
            }
            .expect("writing to a String cannot fail");
        }
        for (node, label) in &self.labels {
            let unit = label.unit.opcode();
            writeln!(text, "LABEL {node} {unit} {}", encode(&label.text))
                .expect("writing to a String cannot fail");
        }
        Ok(text)
    }

    pub fn unit(&self, node: usize) -> Unit {
        self.labels
            .get(&node)
            .map_or(Unit::Plain, |label| label.unit)
    }

    /// `and`와 `or`로 묶인 조건을 코드에 적힌 순서대로 하나씩 나눈다.
    pub fn split_conditions(&self, test: usize) -> Vec<usize> {
        let mut conditions = Vec::new();
        let mut visited = HashSet::new();
        let mut remaining = vec![test];
        while let Some(index) = remaining.pop() {
            // 저장된 모듈은 같은 노드를 여러 번 가리킬 수 있어 한 번만 따라간다.
            if !visited.insert(index) {
                continue;
            }
            match self.nodes[index] {
                Node::Binary(Binary::And | Binary::Or, left, right) => {
                    remaining.extend([right, left]);
                }
                _ => conditions.push(index),
            }
        }
        conditions
    }

    pub fn load(text: &str) -> Result<Self> {
        let mut lines = text.lines();
        let header = lines
            .next()
            .unwrap_or("")
            .split_whitespace()
            .collect::<Vec<_>>();
        let ["ALCHEMY", "1", period, guard] = header.as_slice() else {
            return Err("지원하지 않는 Alchemy 모듈".into());
        };
        let period = Period::from_operand(period)?;
        let guard = parse::<i64>(guard)?;
        if !(0..=MAX_STOP_LOSS).contains(&guard) {
            return Err("유효하지 않은 손절 규칙".into());
        }
        let mut module = Self {
            period,
            stop_loss: (guard > 0).then_some(guard),
            nodes: Vec::new(),
            outputs: Vec::new(),
            history: HashMap::new(),
            labels: BTreeMap::new(),
        };
        let mut reached_outputs = false;
        for (i, line) in lines.enumerate() {
            if !reached_outputs && line == "OUTPUTS" {
                reached_outputs = true;
                continue;
            }
            let fields = line.split_whitespace().collect::<Vec<_>>();
            let result = if reached_outputs {
                module.read_output(&fields)
            } else {
                module.read_node(&fields)
            };
            result.map_err(|error| format!("모듈 {}행: {error}", i + 2))?;
        }
        if !reached_outputs {
            return Err("출력 구역이 없습니다.".into());
        }
        Ok(module)
    }

    fn reference(&self, text: &str) -> Result<usize> {
        let index = parse::<usize>(text)?;
        if index >= self.nodes.len() {
            return Err(format!("유효하지 않은 명령 참조: {index}"));
        }
        Ok(index)
    }

    pub(crate) fn has_too_many_indicators(&self) -> bool {
        let indicators = self.nodes.iter().filter(|node| node.is_indicator());
        indicators.count() > MAX_INDICATORS
    }

    pub(crate) fn save_history(&mut self, index: usize, lag: usize) {
        if lag > 0 {
            let limit = self.history.entry(index).or_default();
            *limit = (*limit).max(lag);
        }
    }

    fn stock_set_reference(&self, text: &str) -> Result<usize> {
        let index = self.reference(text)?;
        match &self.nodes[index] {
            Node::Field(name) if is_stock_set_field(name) => Ok(index),
            _ => Err("종목 집합 노드가 필요합니다.".into()),
        }
    }

    fn read_node(&mut self, fields: &[&str]) -> Result<()> {
        use Binary::*;
        let node = match fields {
            ["NUM", value] => Node::Const(Value::Number(parse(value)?)),
            ["TEXT", value] => Node::Const(Value::Text(decode(value)?)),
            ["FLAG", flag] => Node::Const(Value::Bool(parse(flag)?)),
            ["FIELD", name] => Node::Field((*name).into()),
            ["CONTAINS_STOCK", set, member] => {
                let set = self.stock_set_reference(set)?;
                let member = self.reference(member)?;
                if !matches!(&self.nodes[member], Node::Field(name) if name == "stock") {
                    return Err("평가 대상 종목 노드가 필요합니다.".into());
                }
                Node::ContainsStock(set, member)
            }
            ["STOCK_COUNT", set] => Node::StockCount(self.stock_set_reference(set)?),
            [op @ ("NEG" | "NOT"), arg] => Node::Unary(
                if *op == "NEG" { Unary::Neg } else { Unary::Not },
                self.reference(arg)?,
            ),
            ["LAG", arg, lag] => {
                let arg = self.reference(arg)?;
                let lag = usize::from(parse::<u16>(lag)?);
                self.save_history(arg, lag);
                Node::Lag(arg, lag)
            }
            [op @ ("SMA" | "HIGHEST" | "LOWEST" | "EMA" | "RSI"), arg, size] => {
                let size = usize::from(parse::<u16>(size)?);
                if size == 0 {
                    return Err("창 크기는 양수여야 합니다.".into());
                }
                let operation = match *op {
                    "SMA" => Window::Average,
                    "HIGHEST" => Window::Highest,
                    "EMA" => Window::Exponential,
                    "RSI" => Window::Strength,
                    _ => Window::Lowest,
                };
                Node::Window(operation, self.reference(arg)?, size)
            }
            ["WITHIN", event, minutes] => {
                let minutes = usize::from(parse::<u16>(minutes)?);
                if minutes == 0 {
                    return Err("돌아볼 시간은 양수여야 합니다.".into());
                }
                Node::Within(self.reference(event)?, minutes)
            }
            [op @ ("CROSSES_ABOVE" | "CROSSES_BELOW"), a, b] => {
                let (a, b) = (self.reference(a)?, self.reference(b)?);
                self.save_history(a, 1);
                self.save_history(b, 1);
                Node::Cross(*op == "CROSSES_ABOVE", a, b)
            }
            [op, a, b] => {
                let operation = match *op {
                    "ADD" => Add,
                    "SUB" => Sub,
                    "MUL" => Mul,
                    "DIV" => Div,
                    "EQ" => Eq,
                    "NE" => Ne,
                    "LT" => Lt,
                    "LE" => Le,
                    "GT" => Gt,
                    "GE" => Ge,
                    "AND" => And,
                    "OR" => Or,
                    _ => return Err(format!("알 수 없는 명령: {op}")),
                };
                Node::Binary(operation, self.reference(a)?, self.reference(b)?)
            }
            _ => return Err(format!("올바르지 않은 명령: {}", fields.join(" "))),
        };
        self.nodes.push(node);
        if self.has_too_many_indicators() {
            return Err(format!("지표는 {MAX_INDICATORS}개까지 쓸 수 있습니다."));
        }
        Ok(())
    }

    fn read_output(&mut self, fields: &[&str]) -> Result<()> {
        let output = match fields {
            ["LABEL", node, unit, text] => {
                let label = Label {
                    unit: Unit::from_opcode(unit)?,
                    text: decode(text)?,
                };
                self.labels.insert(self.reference(node)?, label);
                return Ok(());
            }
            ["EVAL", node] => Output::Eval(self.reference(node)?),
            ["SIGNAL", name, node] => Output::Signal(decode(name)?, self.reference(node)?),
            ["PLOT", name, node] => Output::Plot(Plot {
                name: decode(name)?,
                node: self.reference(node)?,
                color: String::new(),
                panel: String::new(),
            }),
            ["PLOT", name, node, color, panel] => Output::Plot(Plot {
                name: decode(name)?,
                node: self.reference(node)?,
                color: decode(color)?,
                panel: decode(panel)?,
            }),
            ["MARKER", when, label, color, shape, price @ ..] if price.len() <= 1 => {
                Output::Marker(Marker {
                    when: self.reference(when)?,
                    label: decode(label)?,
                    color: decode(color)?,
                    shape: decode(shape)?,
                    price: price
                        .first()
                        .map(|price| self.reference(price))
                        .transpose()?,
                })
            }
            ["HLINE", node, color, panel] => Output::Level(Level {
                node: self.reference(node)?,
                color: decode(color)?,
                panel: decode(panel)?,
            }),
            ["SELL_EXPR", test, quantity] => Output::SellExpr {
                test: self.reference(test)?,
                quantity: self.reference(quantity)?,
            },
            [op @ ("BUY" | "SELL"), test, shares] => {
                let shares = parse::<i64>(shares)?;
                if shares <= 0
                    || shares > MAX_ORDER_SHARES
                    || (*op == "BUY" && self.stop_loss.is_none())
                {
                    return Err("수량 또는 매수 손절 규칙이 올바르지 않습니다.".into());
                }
                Output::Order(*op == "BUY", self.reference(test)?, shares)
            }
            _ => return Err("지원하지 않는 출력 명령".into()),
        };
        self.outputs.push(output);
        Ok(())
    }
}
