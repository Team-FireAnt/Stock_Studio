use std::collections::HashMap;
use std::fmt::Write as _;

pub type Result<T> = std::result::Result<T, String>;

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Value {
    Number(i64),
    Bool(bool),
    Text(String),
    Missing,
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
}

#[derive(Clone)]
pub enum Node {
    Const(Value),
    Field(String),
    Unary(Unary, usize),
    Binary(Binary, usize, usize),
    Lag(usize, usize),
    Window(Window, usize, usize),
    Cross(bool, usize, usize),
}

pub enum Output {
    Eval(usize),
    Signal(String, usize),
    Plot(String, usize),
    Order(bool, usize, i64),
}

pub struct Module {
    pub minutes: u16,
    pub stop_loss: Option<i64>,
    pub nodes: Vec<Node>,
    pub outputs: Vec<Output>,
    pub history: HashMap<usize, usize>,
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
            self.minutes,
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
                Node::Field(name) => writeln!(text, "FIELD {name}"),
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
                    };
                    writeln!(text, "{opcode} {arg} {size}")
                }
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
                Output::Plot(name, node) => writeln!(text, "PLOT {} {node}", encode(name)),
                Output::Order(buy, test, shares) => {
                    let opcode = if *buy { "BUY" } else { "SELL" };
                    writeln!(text, "{opcode} {test} {shares}")
                }
            }
            .expect("writing to a String cannot fail");
        }
        Ok(text)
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
        let minutes = parse::<u16>(period)?;
        let guard = parse::<i64>(guard)?;
        if minutes == 0 || !(0..1_000_000).contains(&guard) {
            return Err("유효하지 않은 주기 또는 손절 규칙".into());
        }
        let mut module = Self {
            minutes,
            stop_loss: (guard > 0).then_some(guard),
            nodes: Vec::new(),
            outputs: Vec::new(),
            history: HashMap::new(),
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

    pub(crate) fn save_history(&mut self, index: usize, lag: usize) {
        if lag > 0 {
            let limit = self.history.entry(index).or_default();
            *limit = (*limit).max(lag);
        }
    }

    fn read_node(&mut self, fields: &[&str]) -> Result<()> {
        use Binary::*;
        let node = match fields {
            ["NUM", value] => Node::Const(Value::Number(parse(value)?)),
            ["TEXT", value] => Node::Const(Value::Text(decode(value)?)),
            ["FLAG", flag] => Node::Const(Value::Bool(parse(flag)?)),
            ["FIELD", name] => Node::Field((*name).into()),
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
            [op @ ("SMA" | "HIGHEST" | "LOWEST"), arg, size] => {
                let size = usize::from(parse::<u16>(size)?);
                if size == 0 {
                    return Err("창 크기는 양수여야 합니다.".into());
                }
                let operation = match *op {
                    "SMA" => Window::Average,
                    "HIGHEST" => Window::Highest,
                    _ => Window::Lowest,
                };
                Node::Window(operation, self.reference(arg)?, size)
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
        Ok(())
    }

    fn read_output(&mut self, fields: &[&str]) -> Result<()> {
        let output = match fields {
            ["EVAL", node] => Output::Eval(self.reference(node)?),
            ["SIGNAL", name, node] => Output::Signal(decode(name)?, self.reference(node)?),
            ["PLOT", name, node] => Output::Plot(decode(name)?, self.reference(node)?),
            [op @ ("BUY" | "SELL"), test, shares] => {
                let shares = parse::<i64>(shares)?;
                if shares <= 0
                    || shares > i64::MAX / 1_000_000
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
