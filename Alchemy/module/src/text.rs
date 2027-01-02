//! 실행 계획을 글자로 저장하고 다시 읽는다(명세 4.3, 4.9).
//!
//! 새 기능을 쓰지 않는 계획은 버전 1로, 쓰는 계획은 버전 2로 적는다. 버전 1로 적을 수 없는 것을 말없이 빼지 않는다.
//! 버전 2는 `END` 줄로 끝난다. 줄 사이에서 잘려 주문 하나가 빠진 모듈을 온전한 것으로 읽지 않는다.
//! 읽을 때는 소스와 같은 한도와 피연산자의 종류를 다시 검사한다. 손으로 고친 모듈이 VM을 멈추게 할 수 없다.

use std::collections::BTreeMap;
use std::fmt::Write;
use std::str::FromStr;

use crate::field::Field;
use crate::limits::{
    MAX_BUYS, MAX_INDICATORS, MAX_MEMORIES, MAX_ORDER_SHARES, MAX_STOP_LOSS, MIN_STDEV_WINDOW,
};
use crate::plan::{
    BinaryOp, Class, Label, Limit, Module, Node, Order, Output, Quantity, Side, Start,
    StrategyKind, Unit, WindowOp,
};

type Result<T> = std::result::Result<T, String>;

const BINARY_NAMES: [(BinaryOp, &str); 12] = [
    (BinaryOp::Add, "ADD"),
    (BinaryOp::Sub, "SUB"),
    (BinaryOp::Mul, "MUL"),
    (BinaryOp::Div, "DIV"),
    (BinaryOp::Eq, "EQ"),
    (BinaryOp::Ne, "NE"),
    (BinaryOp::Lt, "LT"),
    (BinaryOp::Le, "LE"),
    (BinaryOp::Gt, "GT"),
    (BinaryOp::Ge, "GE"),
    (BinaryOp::And, "AND"),
    (BinaryOp::Or, "OR"),
];
const WINDOW_NAMES: [(WindowOp, &str); 6] = [
    (WindowOp::Sma, "SMA"),
    (WindowOp::Highest, "HIGHEST"),
    (WindowOp::Lowest, "LOWEST"),
    (WindowOp::Ema, "EMA"),
    (WindowOp::Rsi, "RSI"),
    (WindowOp::Stdev, "STDEV"),
];
const UNIT_NAMES: [(Unit, &str); 5] = [
    (Unit::Plain, "PLAIN"),
    (Unit::Won, "WON"),
    (Unit::Percent, "PERCENT"),
    (Unit::Shares, "SHARES"),
    (Unit::Time, "TIME"),
];

/// 버전 2의 마지막 줄.
const END: &str = "END";
const CUT: &str = "모듈이 중간에서 잘렸습니다. 소스를 다시 컴파일하세요.";

fn name_of<T: Copy + PartialEq>(names: &[(T, &'static str)], value: T) -> &'static str {
    names
        .iter()
        .find(|(candidate, _)| *candidate == value)
        .map_or("", |(_, name)| name)
}

fn value_of<T: Copy>(names: &[(T, &'static str)], text: &str) -> Option<T> {
    names
        .iter()
        .find(|(_, name)| *name == text)
        .map(|(value, _)| *value)
}

impl Module {
    pub fn to_text(&self) -> String {
        let mut text = String::new();
        // 글자에 적는 일은 실패하지 않는다.
        let _ = self.write_text(&mut text);
        text
    }

    fn write_text(&self, text: &mut String) -> std::fmt::Result {
        let guard = self.stop_loss.unwrap_or(0);
        if self.version == 1 {
            writeln!(text, "ALCHEMY 1 {} {guard}", self.minutes)?;
        } else {
            let kind = self.kind.name();
            writeln!(
                text,
                "ALCHEMY 2 {kind} {} {guard} {}",
                self.minutes, self.max_buys
            )?;
        }
        if let Some(leader) = &self.leader {
            writeln!(text, "LEADER {}", encode(leader))?;
        }
        for node in &self.nodes {
            write_node(text, node)?;
        }
        text.push_str("OUTPUTS\n");
        for output in &self.outputs {
            write_output(text, output)?;
        }
        for (node, label) in &self.labels {
            let unit = name_of(&UNIT_NAMES, label.unit);
            writeln!(text, "LABEL {node} {unit} {}", encode(&label.text))?;
        }
        if self.version > 1 {
            text.push_str(END);
            text.push('\n');
        }
        Ok(())
    }

    pub fn load(text: &str) -> Result<Self> {
        Loader::load(text)
    }
}

fn write_node(text: &mut String, node: &Node) -> std::fmt::Result {
    match node {
        Node::Number(value) => writeln!(text, "NUM {value}"),
        Node::Flag(value) => writeln!(text, "FLAG {value}"),
        Node::Text(value) => writeln!(text, "TEXT {}", encode(value)),
        Node::Field(field) => writeln!(text, "FIELD {}", field.name()),
        Node::ContainsStock(set, stock) => writeln!(text, "CONTAINS_STOCK {set} {stock}"),
        Node::StockCount(set) => writeln!(text, "STOCK_COUNT {set}"),
        Node::Negate(input) => writeln!(text, "NEG {input}"),
        Node::Not(input) => writeln!(text, "NOT {input}"),
        Node::Binary(op, a, b) => writeln!(text, "{} {a} {b}", name_of(&BINARY_NAMES, *op)),
        Node::Lag(input, bars) => writeln!(text, "LAG {input} {bars}"),
        Node::Window(op, input, size) => {
            writeln!(text, "{} {input} {size}", name_of(&WINDOW_NAMES, *op))
        }
        Node::Within(event, minutes) => writeln!(text, "WITHIN {event} {minutes}"),
        Node::Cross(true, a, b) => writeln!(text, "CROSSES_ABOVE {a} {b}"),
        Node::Cross(false, a, b) => writeln!(text, "CROSSES_BELOW {a} {b}"),
        Node::Memory {
            slot,
            start,
            is_daily,
        } => {
            let span = if *is_daily { "DAY" } else { "RUN" };
            match start {
                Start::Number(value) => writeln!(text, "MEMORY {slot} {span} NUM {value}"),
                Start::Flag(value) => writeln!(text, "MEMORY {slot} {span} FLAG {value}"),
            }
        }
        Node::Assign {
            test,
            value,
            before,
        } => writeln!(text, "ASSIGN {test} {value} {before}"),
    }
}

fn write_output(text: &mut String, output: &Output) -> std::fmt::Result {
    match output {
        Output::Eval(node) => writeln!(text, "EVAL {node}"),
        Output::Signal { name, test } => writeln!(text, "SIGNAL {} {test}", encode(name)),
        Output::Plot {
            name,
            node,
            color,
            panel,
        } => {
            write!(text, "PLOT {} {node}", encode(name))?;
            if !color.is_empty() || !panel.is_empty() {
                write!(text, " {} {}", encode(color), encode(panel))?;
            }
            writeln!(text)
        }
        Output::Marker {
            test,
            label,
            color,
            shape,
            price,
        } => {
            let (label, color, shape) = (encode(label), encode(color), encode(shape));
            write!(text, "MARKER {test} {label} {color} {shape}")?;
            if let Some(price) = price {
                write!(text, " {price}")?;
            }
            writeln!(text)
        }
        Output::Hline { node, color, panel } => {
            writeln!(text, "HLINE {node} {} {}", encode(color), encode(panel))
        }
        Output::Remember { memory, value } => writeln!(text, "REMEMBER {memory} {value}"),
        Output::Order(order) => {
            let test = order.test;
            match (order.side, order.quantity) {
                (Side::Buy, Quantity::Fixed(shares)) => write!(text, "BUY {test} {shares}")?,
                (Side::Sell, Quantity::Fixed(shares)) => write!(text, "SELL {test} {shares}")?,
                (_, Quantity::Node(node)) => write!(text, "SELL_EXPR {test} {node}")?,
            }
            if let Some(limit) = order.limit {
                write!(text, " {}", limit.price)?;
                if let Some(minutes) = limit.minutes {
                    write!(text, " {minutes}")?;
                }
            }
            writeln!(text)
        }
    }
}

/// 문자열은 `x` 뒤에 UTF-8 바이트를 16진수로 적는다. 공백과 줄바꿈이 있어도 한 칸이 된다.
fn encode(text: &str) -> String {
    let mut output = String::with_capacity(1 + text.len() * 2);
    output.push('x');
    for byte in text.bytes() {
        let _ = write!(output, "{byte:02x}");
    }
    output
}

fn decode(text: &str) -> Result<String> {
    let error = || format!("문자열은 x 뒤에 소문자 16진수로 적습니다: {text}");
    let digits = text.strip_prefix('x').ok_or_else(error)?.as_bytes();
    let (pairs, rest) = digits.as_chunks::<2>();
    if !rest.is_empty() {
        return Err(error());
    }
    let bytes = pairs
        .iter()
        .map(|[high, low]| Some(read_hex(*high)? << 4 | read_hex(*low)?))
        .collect::<Option<Vec<_>>>()
        .ok_or_else(error)?;
    String::from_utf8(bytes).map_err(|_| "문자열이 UTF-8이 아닙니다.".into())
}

fn read_hex(digit: u8) -> Option<u8> {
    match digit {
        b'0'..=b'9' => Some(digit - b'0'),
        b'a'..=b'f' => Some(digit - b'a' + 10),
        _ => None,
    }
}

fn parse<T: FromStr>(text: &str) -> Result<T> {
    // `+5`도 Rust는 읽지만 저장 형식에는 없는 모양이다.
    let is_plain = text.starts_with(|first: char| first.is_ascii_digit() || first == '-');
    text.parse()
        .ok()
        .filter(|_| is_plain)
        .ok_or_else(|| format!("올바르지 않은 피연산자: {text}"))
}

fn parse_window(text: &str) -> Result<u16> {
    match parse::<u16>(text)? {
        0 => Err("봉 수와 분은 1~65535여야 합니다.".into()),
        size => Ok(size),
    }
}

/// 종목 코드의 모양(결정 R20). 앞자리는 숫자이고 여섯 글자다. 실제로 있는 종목인지는 부르는 쪽이 확인한다.
pub fn is_stock_code(text: &str) -> bool {
    let bytes = text.as_bytes();
    bytes.len() == 6
        && bytes[0].is_ascii_digit()
        && bytes
            .iter()
            .all(|byte| byte.is_ascii_digit() || byte.is_ascii_uppercase())
}

struct Loader {
    module: Module,
    /// 노드마다의 구분. `module.nodes`와 순서가 같다.
    classes: Vec<Class>,
}

impl Loader {
    fn load(text: &str) -> Result<Module> {
        let mut lines = text.lines().enumerate().peekable();
        let header = lines.next().map_or("", |(_, line)| line);
        let mut loader = Self::read_header(header)?;
        if !text.ends_with('\n') {
            return Err(CUT.into());
        }
        if loader.module.version == 2 {
            if let Some((_, line)) = lines.next_if(|(_, line)| line.starts_with("LEADER ")) {
                loader.read_leader(line)?;
            }
        }
        let mut has_outputs = false;
        let mut has_ended = false;
        for (index, line) in lines {
            if !has_outputs && line == "OUTPUTS" {
                has_outputs = true;
                continue;
            }
            let words = line.split(' ').collect::<Vec<_>>();
            let result = if has_ended {
                Err(format!("{END} 뒤에는 아무것도 적지 않습니다."))
            } else if has_outputs && line == END && loader.module.version > 1 {
                has_ended = true;
                Ok(())
            } else if has_outputs {
                loader.read_output(&words)
            } else {
                loader.read_node(&words)
            };
            result.map_err(|error| format!("모듈 {}행: {error}", index + 1))?;
        }
        if !has_outputs || (loader.module.version > 1 && !has_ended) {
            return Err(CUT.into());
        }
        loader.finish()
    }

    fn read_header(line: &str) -> Result<Self> {
        let words = line.split(' ').collect::<Vec<_>>();
        let (version, kind, minutes, guard, max_buys) = match words[..] {
            ["ALCHEMY", "1", minutes, guard] => (1, None, minutes, guard, 1),
            ["ALCHEMY", "2", kind, minutes, guard, buys] => {
                let kind = match kind {
                    "chart" => StrategyKind::Chart,
                    "trade" => StrategyKind::Trade,
                    _ => return Err(format!("전략 종류는 chart 또는 trade입니다: {kind}")),
                };
                let max_buys = parse::<u32>(buys)?;
                if !(1..=MAX_BUYS).contains(&max_buys) {
                    return Err(format!("max_buys는 1~{MAX_BUYS}이어야 합니다: {buys}"));
                }
                (2, Some(kind), minutes, guard, max_buys)
            }
            ["ALCHEMY", version, ..] if version != "1" && version != "2" => {
                return Err(format!(
                    "모르는 모듈 버전입니다: {version}. 소스를 이 컴파일러로 다시 컴파일하세요."
                ));
            }
            _ => return Err("Alchemy 모듈이 아닙니다. 첫 줄이 ALCHEMY로 시작해야 합니다.".into()),
        };
        let minutes = parse_window(minutes)?;
        let guard = parse::<i64>(guard)?;
        if !(0..=MAX_STOP_LOSS).contains(&guard) {
            return Err("손절은 0 또는 0% 초과 30% 이하여야 합니다.".into());
        }
        Ok(Self {
            module: Module {
                version,
                // 버전 1에는 종류가 없다. 다 읽은 뒤에 정한다.
                kind: kind.unwrap_or(StrategyKind::Chart),
                minutes,
                stop_loss: (guard > 0).then_some(guard),
                max_buys,
                leader: None,
                nodes: Vec::new(),
                outputs: Vec::new(),
                labels: BTreeMap::new(),
            },
            classes: Vec::new(),
        })
    }

    fn read_leader(&mut self, line: &str) -> Result<()> {
        let code = decode(line.trim_start_matches("LEADER "))?;
        if !is_stock_code(&code) {
            return Err(format!(
                "기준 종목은 여섯 글자 종목 코드여야 합니다: {code}"
            ));
        }
        self.module.leader = Some(code);
        Ok(())
    }

    fn finish(mut self) -> Result<Module> {
        let detected = self.module.detect_kind();
        if self.module.version == 1 {
            self.module.kind = detected;
        }
        let fields = self.module.fields();
        if self.module.kind == StrategyKind::Chart && detected == StrategyKind::Trade {
            return Err("차트 전략 모듈에는 주문, 손절, 보유 상태를 쓸 수 없습니다.".into());
        }
        if self.module.kind == StrategyKind::Trade && fields.iter().any(|field| field.is_fill()) {
            return Err("매매 전략 모듈에서는 fill을 읽을 수 없습니다.".into());
        }
        if self.module.leader.is_none() && fields.iter().any(|field| field.is_leader()) {
            return Err(
                "기준 종목이 없는 모듈이 leader를 읽습니다. 소스에 leader = \"종목 코드\" 줄을 더해 다시 컴파일하세요."
                    .into(),
            );
        }
        Ok(self.module)
    }

    fn reference(&self, text: &str) -> Result<(usize, Class)> {
        let index = parse::<usize>(text)?;
        match self.classes.get(index) {
            Some(class) => Ok((index, *class)),
            None => Err(format!("아직 나오지 않은 노드를 가리킵니다: {index}")),
        }
    }

    fn operand(&self, text: &str, expected: Class) -> Result<usize> {
        let (index, class) = self.reference(text)?;
        if class != expected {
            return Err(format!(
                "{index}번 노드는 {}입니다. {}이 필요합니다.",
                name_class(class),
                name_class(expected)
            ));
        }
        Ok(index)
    }

    fn number(&self, text: &str) -> Result<usize> {
        self.operand(text, Class::Number)
    }

    fn test(&self, text: &str) -> Result<usize> {
        self.operand(text, Class::Bool)
    }

    fn read_node(&mut self, words: &[&str]) -> Result<()> {
        let (node, class) = match *words {
            ["NUM", value] => (Node::Number(parse(value)?), Class::Number),
            ["FLAG", "true"] => (Node::Flag(true), Class::Bool),
            ["FLAG", "false"] => (Node::Flag(false), Class::Bool),
            ["TEXT", value] => (Node::Text(decode(value)?), Class::Text),
            ["FIELD", name] => {
                let field = Field::find(name).ok_or_else(|| format!("모르는 필드: {name}"))?;
                if self.module.version == 1 && field.is_fill() {
                    return Err("버전 1 모듈에는 fill이 없습니다.".into());
                }
                (Node::Field(field), field.kind().class())
            }
            ["CONTAINS_STOCK", set, stock] => (
                Node::ContainsStock(
                    self.operand(set, Class::StockSet)?,
                    self.operand(stock, Class::Stock)?,
                ),
                Class::Bool,
            ),
            ["STOCK_COUNT", set] => (
                Node::StockCount(self.operand(set, Class::StockSet)?),
                Class::Number,
            ),
            ["NEG", input] => (Node::Negate(self.number(input)?), Class::Number),
            ["NOT", input] => (Node::Not(self.test(input)?), Class::Bool),
            ["LAG", input, bars] => {
                let (index, class) = self.reference(input)?;
                if matches!(class, Class::Event | Class::Stock | Class::StockSet) {
                    return Err(format!(
                        "{}의 과거 값은 읽을 수 없습니다.",
                        name_class(class)
                    ));
                }
                (Node::Lag(index, parse(bars)?), class)
            }
            ["WITHIN", event, minutes] => (
                Node::Within(self.operand(event, Class::Event)?, parse_window(minutes)?),
                Class::Bool,
            ),
            [op @ ("CROSSES_ABOVE" | "CROSSES_BELOW"), a, b] => (
                Node::Cross(op == "CROSSES_ABOVE", self.number(a)?, self.number(b)?),
                Class::Bool,
            ),
            ["MEMORY", slot, span, kind, start] => self.read_memory(slot, span, kind, start)?,
            ["ASSIGN", test, value, before] => {
                let (before, class) = self.reference(before)?;
                if !matches!(class, Class::Number | Class::Bool) {
                    return Err(format!("{}은 기억할 수 없습니다.", name_class(class)));
                }
                let node = Node::Assign {
                    test: self.test(test)?,
                    value: self.operand(value, class)?,
                    before,
                };
                (node, class)
            }
            [op, a, b] => match (value_of(&WINDOW_NAMES, op), value_of(&BINARY_NAMES, op)) {
                (Some(op), _) => (self.read_window(op, a, b)?, Class::Number),
                (_, Some(op)) => self.read_binary(op, a, b)?,
                _ => return Err(format!("모르는 명령: {op}")),
            },
            _ => return Err(format!("올바르지 않은 명령: {}", words.join(" "))),
        };
        self.module.nodes.push(node);
        self.classes.push(class);
        if self.module.has_too_many_indicators() {
            return Err(format!("지표는 {MAX_INDICATORS}개까지 쓸 수 있습니다."));
        }
        Ok(())
    }

    fn read_memory(
        &self,
        slot: &str,
        span: &str,
        kind: &str,
        start: &str,
    ) -> Result<(Node, Class)> {
        if self.module.version == 1 {
            return Err("버전 1 모듈에는 MEMORY가 없습니다.".into());
        }
        let slot = parse::<usize>(slot)?;
        let nodes = self.module.nodes.iter();
        let count = nodes
            .filter(|node| matches!(node, Node::Memory { .. }))
            .count();
        if slot != count {
            return Err(format!("기억의 번호는 나온 차례여야 합니다: {slot}"));
        }
        if count == MAX_MEMORIES {
            return Err(format!("값은 {MAX_MEMORIES}개까지 기억할 수 있습니다."));
        }
        let is_daily = match span {
            "RUN" => false,
            "DAY" => true,
            _ => return Err(format!("기억하는 동안은 RUN 또는 DAY입니다: {span}")),
        };
        let start = match (kind, start) {
            ("NUM", value) => Start::Number(parse(value)?),
            ("FLAG", "true") => Start::Flag(true),
            ("FLAG", "false") => Start::Flag(false),
            _ => return Err(format!("올바르지 않은 처음 값: {kind} {start}")),
        };
        let node = Node::Memory {
            slot,
            start,
            is_daily,
        };
        Ok((node, start.class()))
    }

    fn read_window(&self, op: WindowOp, input: &str, size: &str) -> Result<Node> {
        let size = parse_window(size)?;
        if op == WindowOp::Stdev {
            if self.module.version == 1 {
                return Err("버전 1 모듈에는 STDEV가 없습니다.".into());
            }
            if size < MIN_STDEV_WINDOW {
                return Err(format!(
                    "STDEV의 봉 수는 {MIN_STDEV_WINDOW} 이상이어야 합니다."
                ));
            }
        }
        Ok(Node::Window(op, self.number(input)?, size))
    }

    fn read_binary(&self, op: BinaryOp, a: &str, b: &str) -> Result<(Node, Class)> {
        let (left, class) = self.reference(a)?;
        let is_allowed = match op {
            BinaryOp::And | BinaryOp::Or => class == Class::Bool,
            BinaryOp::Eq | BinaryOp::Ne => {
                !matches!(class, Class::Event | Class::Stock | Class::StockSet)
            }
            BinaryOp::Lt | BinaryOp::Le | BinaryOp::Gt | BinaryOp::Ge => {
                matches!(class, Class::Number | Class::Time)
            }
            BinaryOp::Add | BinaryOp::Sub | BinaryOp::Mul | BinaryOp::Div => class == Class::Number,
        };
        if !is_allowed {
            return Err(format!("{}에는 쓸 수 없는 연산입니다.", name_class(class)));
        }
        let right = self.operand(b, class)?;
        let is_arithmetic = matches!(
            op,
            BinaryOp::Add | BinaryOp::Sub | BinaryOp::Mul | BinaryOp::Div
        );
        let result = if is_arithmetic {
            Class::Number
        } else {
            Class::Bool
        };
        Ok((Node::Binary(op, left, right), result))
    }

    fn read_output(&mut self, words: &[&str]) -> Result<()> {
        let output = match *words {
            ["LABEL", node, unit, text] => {
                let (node, _) = self.reference(node)?;
                let label = Label {
                    unit: value_of(&UNIT_NAMES, unit)
                        .ok_or_else(|| format!("모르는 표시 단위: {unit}"))?,
                    text: decode(text)?,
                };
                self.module.labels.insert(node, label);
                return Ok(());
            }
            ["EVAL", node] => Output::Eval(self.reference(node)?.0),
            ["SIGNAL", name, test] => Output::Signal {
                name: decode(name)?,
                test: self.test(test)?,
            },
            ["PLOT", name, node] => Output::Plot {
                name: decode(name)?,
                node: self.number(node)?,
                color: String::new(),
                panel: String::new(),
            },
            ["PLOT", name, node, color, panel] => Output::Plot {
                name: decode(name)?,
                node: self.number(node)?,
                color: decode(color)?,
                panel: decode(panel)?,
            },
            ["MARKER", test, label, color, shape] => {
                self.read_marker([test, label, color, shape], None)?
            }
            ["MARKER", test, label, color, shape, price] => {
                self.read_marker([test, label, color, shape], Some(price))?
            }
            ["HLINE", node, color, panel] => Output::Hline {
                node: self.number(node)?,
                color: decode(color)?,
                panel: decode(panel)?,
            },
            ["REMEMBER", memory, value] => self.read_remember(memory, value)?,
            [op @ ("BUY" | "SELL" | "SELL_EXPR"), test, amount, ref limit @ ..] => {
                self.read_order(op, test, amount, limit)?
            }
            _ => return Err(format!("올바르지 않은 출력 명령: {}", words.join(" "))),
        };
        self.module.outputs.push(output);
        Ok(())
    }

    fn read_remember(&self, memory: &str, value: &str) -> Result<Output> {
        let (memory, class) = self.reference(memory)?;
        if !matches!(self.module.nodes[memory], Node::Memory { .. }) {
            return Err(format!("{memory}번 노드는 기억이 아닙니다."));
        }
        let is_same = |output: &Output| matches!(output, Output::Remember { memory: known, .. } if *known == memory);
        if self.module.outputs.iter().any(is_same) {
            return Err(format!("{memory}번 기억에 두 번 적습니다."));
        }
        Ok(Output::Remember {
            memory,
            value: self.operand(value, class)?,
        })
    }

    fn read_marker(&self, words: [&str; 4], price: Option<&str>) -> Result<Output> {
        let [test, label, color, shape] = words;
        Ok(Output::Marker {
            test: self.test(test)?,
            label: decode(label)?,
            color: decode(color)?,
            shape: decode(shape)?,
            price: price.map(|price| self.number(price)).transpose()?,
        })
    }

    fn read_order(&self, op: &str, test: &str, amount: &str, limit: &[&str]) -> Result<Output> {
        let side = if op == "BUY" { Side::Buy } else { Side::Sell };
        let quantity = if op == "SELL_EXPR" {
            Quantity::Node(self.number(amount)?)
        } else {
            let shares = parse::<i64>(amount)?;
            if !(1..=MAX_ORDER_SHARES).contains(&shares) {
                return Err(format!("주문 수량은 1~{MAX_ORDER_SHARES}주여야 합니다."));
            }
            Quantity::Fixed(shares)
        };
        if side == Side::Buy && self.module.stop_loss.is_none() {
            return Err("매수가 있는 모듈에는 손절이 필요합니다.".into());
        }
        let limit = match *limit {
            [] => None,
            _ if self.module.version == 1 => {
                return Err("버전 1 모듈에는 지정가가 없습니다.".into())
            }
            [price] => Some(Limit {
                price: self.number(price)?,
                minutes: None,
            }),
            [price, minutes] => Some(Limit {
                price: self.number(price)?,
                minutes: Some(parse_window(minutes)?),
            }),
            _ => return Err("주문의 피연산자가 너무 많습니다.".into()),
        };
        Ok(Output::Order(Order {
            side,
            test: self.test(test)?,
            quantity,
            limit,
        }))
    }
}

fn name_class(class: Class) -> &'static str {
    match class {
        Class::Number => "수",
        Class::Bool => "참·거짓 값",
        Class::Text => "글자",
        Class::Time => "시각",
        Class::Event => "사건",
        Class::Stock => "종목",
        Class::StockSet => "종목 목록",
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const HEADER: &str = "ALCHEMY 1 1 30000
FIELD position.shares
NUM 2000000
DIV 0 1
FIELD close
FIELD open
LT 3 4
OUTPUTS
";

    const COUNT: &str = "MEMORY 0 RUN NUM 0";

    #[test]
    fn same_operand_means_shares_or_a_node() {
        let text = format!("{HEADER}BUY 5 5\nSELL 5 2\nSELL_EXPR 5 2\n");
        let module = Module::load(&text).unwrap();
        let quantities = module
            .orders()
            .map(|order| order.quantity)
            .collect::<Vec<_>>();
        assert_eq!(
            quantities,
            [Quantity::Fixed(5), Quantity::Fixed(2), Quantity::Node(2)]
        );
        assert_eq!(module.to_text(), text);
    }

    #[test]
    fn version_2_keeps_the_new_features() {
        let text = "ALCHEMY 2 trade 5 30000 1
LEADER x393930303130
FIELD leader.close
FIELD close
STDEV 1 20
GT 1 2
OUTPUTS
EVAL 0
BUY 3 10 1 5
SELL 3 10 1
SELL_EXPR 3 2 1 30
END
";
        let module = Module::load(text).unwrap();
        assert_eq!(module.leader.as_deref(), Some("990010"));
        assert_eq!(module.to_text(), text);
        let limits = module
            .orders()
            .map(|order| order.limit.unwrap().minutes)
            .collect::<Vec<_>>();
        assert_eq!(limits, [Some(5), None, Some(30)]);
    }

    #[test]
    fn memories_are_saved_as_they_are() {
        let text = "ALCHEMY 2 chart 1 0 1
MEMORY 0 RUN NUM -5000000
MEMORY 1 DAY FLAG false
NUM 1000000
ADD 0 2
ASSIGN 1 3 0
NOT 1
OUTPUTS
REMEMBER 0 4
REMEMBER 1 5
END
";
        let module = Module::load(text).unwrap();
        assert_eq!(module.to_text(), text);
        assert!(module.needs_version_2());
        assert_eq!(
            [4, 1].map(|node| module.class(node)),
            [Class::Number, Class::Bool]
        );
    }

    #[test]
    fn broken_modules_are_rejected_with_a_reason() {
        let node =
            |line: &str| format!("ALCHEMY 1 1 0\nFIELD close\nFIELD stock\n{line}\nOUTPUTS\n");
        let output = |line: &str| format!("{HEADER}{line}\n");
        let memory = |node: &str, output: &str| {
            let lines = [
                "ALCHEMY 2 chart 1 0 1\nFIELD close\nFLAG true\nFIELD stock",
                node,
            ];
            let lines = lines.into_iter().chain(["OUTPUTS", output, "END"]);
            let lines = lines.filter(|line| !line.is_empty()).collect::<Vec<_>>();
            lines.join("\n") + "\n"
        };
        let cases = [
            ("", "Alchemy 모듈이 아닙니다"),
            ("ALCHEMY 3 1 0\nOUTPUTS\n", "모르는 모듈 버전"),
            ("ALCHEMY 1 0 0\nOUTPUTS\n", "1~65535"),
            ("ALCHEMY 1 1 300001\nOUTPUTS\n", "30%"),
            ("ALCHEMY 1 1 0\nFIELD close\n", "잘렸습니다"),
            ("ALCHEMY 1 1 0\nOUTPUTS", "잘렸습니다"),
            ("ALCHEMY 1 1 0\nOUTPUTS\nEND\n", "올바르지 않은 출력"),
            ("ALCHEMY 2 chart 1 0 1\nOUTPUTS\n", "잘렸습니다"),
            ("ALCHEMY 2 chart 1 0 1\nOUTPUTS\nEND\nEND\n", "END 뒤에는"),
            ("ALCHEMY 2 trade 1 0 0\nOUTPUTS\n", "max_buys"),
            ("ALCHEMY 2 trade 1 0 11\nOUTPUTS\n", "max_buys"),
            ("ALCHEMY 2 other 1 0 1\nOUTPUTS\n", "chart 또는 trade"),
            ("ALCHEMY 2 chart 1 30000 1\nOUTPUTS\nEND\n", "차트 전략"),
            (
                "ALCHEMY 2 trade 1 0 1\nFIELD fill.buy_shares\nOUTPUTS\nEND\n",
                "fill",
            ),
            ("ALCHEMY 1 1 0\nFIELD leader.close\nOUTPUTS\n", "leader"),
            (
                "ALCHEMY 2 chart 1 0 1\nLEADER x6162\nOUTPUTS\n",
                "종목 코드",
            ),
            (&node("ADD 0 2"), "아직 나오지 않은 노드"),
            (&node("ADD 0 -1"), "올바르지 않은 피연산자"),
            (&node("ADD 0 +0"), "올바르지 않은 피연산자"),
            (&node("ADD 0 1"), "종목입니다"),
            (&node("LAG 1 1"), "과거 값"),
            (&node("LAG 0 65536"), "올바르지 않은 피연산자"),
            (&node("SMA 0 0"), "1~65535"),
            (&node("STDEV 0 5"), "버전 1"),
            (&node("NOT 0"), "참·거짓"),
            (&node("FIELD tomorrow.close"), "모르는 필드"),
            (&node("JUMP 0 0"), "모르는 명령"),
            (&node(""), "올바르지 않은 명령"),
            (&node("TEXT xzz"), "16진수"),
            (&node("TEXT x한"), "16진수"),
            (&node("TEXT xff"), "UTF-8"),
            (&node("MEMORY 0 RUN NUM 0"), "버전 1"),
            (&memory("MEMORY 1 RUN NUM 0", ""), "나온 차례"),
            (&memory("MEMORY 0 WEEK NUM 0", ""), "RUN 또는 DAY"),
            (&memory("MEMORY 0 RUN FLAG 0", ""), "처음 값"),
            (&memory("ASSIGN 0 0 0", ""), "참·거짓"),
            (&memory("ASSIGN 1 1 0", ""), "수이 필요"),
            (&memory("ASSIGN 1 2 2", ""), "기억할 수 없습니다"),
            (&memory("", "REMEMBER 0 0"), "기억이 아닙니다"),
            (&memory(COUNT, "REMEMBER 3 1"), "수이 필요"),
            (
                &memory(COUNT, "REMEMBER 3 0\nREMEMBER 3 0"),
                "두 번 적습니다",
            ),
            (&output("SELL_EXPR 5 6"), "아직 나오지 않은 노드"),
            (&output("SELL_EXPR 5 5"), "참·거짓"),
            (&output("SELL_EXPR 5"), "올바르지 않은 출력"),
            (&output("BUY_EXPR 5 2"), "올바르지 않은 출력"),
            (&output("SELL 5 0"), "1~10000주"),
            (&output("SELL 5 10001"), "1~10000주"),
            (&output("SELL 5 2 3"), "버전 1"),
            (&output("SIGNAL x61 3"), "참·거짓"),
            (&output("LABEL 5 DOLLAR x"), "표시 단위"),
            (
                "ALCHEMY 1 1 0\nFLAG true\nOUTPUTS\nBUY 0 1\n",
                "손절이 필요",
            ),
        ];
        for (text, expected) in cases {
            let error = Module::load(text).expect_err(text);
            assert!(error.contains(expected), "{text}\n{error}");
        }
    }

    #[test]
    fn limits_apply_to_saved_modules() {
        let windows = |count: usize| {
            let lines = "SMA 0 5\n".repeat(count);
            format!("ALCHEMY 1 1 0\nFIELD close\n{lines}OUTPUTS\n")
        };
        assert!(Module::load(&windows(MAX_INDICATORS)).is_ok());
        let error = Module::load(&windows(MAX_INDICATORS + 1)).unwrap_err();
        assert!(error.contains("100개"), "{error}");
        let memories = |count: usize| {
            let lines = (0..count).map(|slot| format!("MEMORY {slot} RUN NUM 0\n"));
            let lines = lines.collect::<String>();
            format!("ALCHEMY 2 chart 1 0 1\n{lines}OUTPUTS\nEND\n")
        };
        assert!(Module::load(&memories(MAX_MEMORIES)).is_ok());
        let error = Module::load(&memories(MAX_MEMORIES + 1)).unwrap_err();
        assert!(error.contains("100개"), "{error}");
    }

    #[test]
    fn any_text_ends_with_an_answer() {
        // S-06: 올바른 모듈의 글자를 하나씩 바꿔도 멈추지 않는다.
        let text = format!("{HEADER}BUY 5 5\nLABEL 5 WON x61\n");
        for index in 0..text.len() {
            for byte in b" \n9-x" {
                let mut bytes = text.clone().into_bytes();
                bytes[index] = *byte;
                let _ = Module::load(&String::from_utf8(bytes).unwrap());
            }
        }
    }

    #[test]
    fn a_cut_module_is_never_taken_for_a_whole_one() {
        // V02
        let body =
            "FIELD close\nFIELD open\nGT 0 1\nOUTPUTS\nBUY 2 10\nBUY 2 5\nLABEL 2 WON x6162\n";
        let version_2 = format!("ALCHEMY 2 trade 1 30000 1\n{body}END\n");
        assert!(Module::load(&version_2).is_ok());
        for end in 0..version_2.len() {
            assert!(
                Module::load(&version_2[..end]).is_err(),
                "{}",
                &version_2[..end]
            );
        }
        // 버전 1에는 끝을 알리는 줄이 없어 줄 사이에서 잘린 것은 가리지 못한다.
        let version_1 = format!("ALCHEMY 1 1 30000\n{body}");
        assert!(Module::load(&version_1).is_ok());
        for end in (0..version_1.len()).filter(|end| !version_1[..*end].ends_with('\n')) {
            assert!(
                Module::load(&version_1[..end]).is_err(),
                "{}",
                &version_1[..end]
            );
        }
    }

    #[test]
    fn stock_codes_have_six_characters() {
        for code in ["990010", "9900K0", "99001K"] {
            assert!(is_stock_code(code), "{code}");
        }
        for code in [
            "",
            "99001",
            "9900100",
            "가상전자",
            "abc123",
            "A00010",
            "99 010",
            "9900k0",
        ] {
            assert!(!is_stock_code(code), "{code}");
        }
    }
}
