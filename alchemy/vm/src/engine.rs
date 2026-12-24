use std::collections::{HashMap, VecDeque};

use crate::module::{Binary, Module, Node, Output, Result, Unary, Value, Window};
use Value::{Bool, Missing, Number, Text};

pub const SCALE: i128 = 1_000_000;
pub type Bar = HashMap<String, Value>;

pub fn rounded(numerator: i128, denominator: i128) -> Result<i64> {
    if denominator == 0 {
        return Err("E_ZERO: 0으로 나눌 수 없습니다.".into());
    }
    let n = numerator.abs();
    let d = denominator.abs();
    let (quotient, remainder) = (n / d, n % d);
    let increment = remainder * 2 > d || (remainder * 2 == d && quotient % 2 == 1);
    let sign = if (numerator < 0) != (denominator < 0) {
        -1
    } else {
        1
    };
    i64::try_from(sign * (quotient + i128::from(increment)))
        .map_err(|_| "E_RANGE: 수치 범위를 초과했습니다.".into())
}

fn binary(op: Binary, a: Value, b: Value) -> Result<Value> {
    use Binary::*;
    match (op, &a, &b) {
        (And, Bool(false), _) | (And, _, Bool(false)) => return Ok(Bool(false)),
        (Or, Bool(true), _) | (Or, _, Bool(true)) => return Ok(Bool(true)),
        (_, Missing, _) | (_, _, Missing) => return Ok(Missing),
        (And, Bool(a), Bool(b)) => return Ok(Bool(*a && *b)),
        (Or, Bool(a), Bool(b)) => return Ok(Bool(*a || *b)),
        (Eq | Ne, _, _) if std::mem::discriminant(&a) == std::mem::discriminant(&b) => {
            return Ok(Bool((a == b) == matches!(op, Eq)));
        }
        _ => {}
    }
    let (Number(a), Number(b)) = (a, b) else {
        return Err("E_TYPE: 수치 피연산자가 필요합니다.".into());
    };
    let (a, b) = (i128::from(a), i128::from(b));
    Ok(match op {
        Add => Number(rounded(a + b, 1)?),
        Sub => Number(rounded(a - b, 1)?),
        Mul => Number(rounded(a * b, SCALE)?),
        Div => Number(rounded(a * SCALE, b)?),
        Lt => Bool(a < b),
        Le => Bool(a <= b),
        Gt => Bool(a > b),
        Ge => Bool(a >= b),
        _ => return Err("E_TYPE: 연산자와 값이 맞지 않습니다.".into()),
    })
}

#[derive(Default)]
struct Rolling {
    items: VecDeque<Option<i64>>,
    sum: i128,
    missing: usize,
}

impl Rolling {
    fn push(&mut self, value: Value, size: usize, op: Window) -> Result<Value> {
        if self.items.len() == size {
            match self.items.pop_front().unwrap() {
                Some(number) => self.sum -= i128::from(number),
                None => self.missing -= 1,
            }
        }
        match value {
            Number(number) => {
                self.items.push_back(Some(number));
                self.sum += i128::from(number);
            }
            Missing => {
                self.items.push_back(None);
                self.missing += 1;
            }
            _ => return Err("지표에 수치 입력이 필요합니다.".into()),
        }
        if self.items.len() < size || self.missing != 0 {
            return Ok(Missing);
        }
        Ok(Number(match op {
            Window::Average => rounded(self.sum, size as i128)?,
            Window::Highest => self.items.iter().flatten().copied().max().unwrap(),
            Window::Lowest => self.items.iter().flatten().copied().min().unwrap(),
        }))
    }
}

#[derive(Clone, Copy)]
struct Order {
    buy: bool,
    shares: i64,
}

#[derive(Default)]
struct Position {
    shares: i64,
    entry: Option<i64>,
    pending: Option<Order>,
}

impl Position {
    fn fill(&mut self, open: &Value) -> Result<Option<String>> {
        let Some(order) = self.pending.take() else {
            return Ok(None);
        };
        let &Number(price) = open else {
            return Ok(None);
        };
        if order.buy && self.shares == 0 {
            self.entry = Some(price);
            self.shares = order.shares;
            return Ok(Some(format!(
                "fill\tbuy\t{}\t{}",
                order.shares,
                display(&Number(price))
            )));
        }
        if !order.buy && self.shares > 0 {
            let shares = self.shares.min(order.shares);
            let entry = self.entry.ok_or("보유분 매입가가 없습니다.")?;
            let pnl = rounded(
                (i128::from(price) - i128::from(entry)) * i128::from(shares),
                1,
            )?;
            self.shares -= shares;
            if self.shares == 0 {
                self.entry = None;
            }
            return Ok(Some(format!(
                "fill\tsell\t{shares}\t{}\t{}",
                display(&Number(price)),
                display(&Number(pnl))
            )));
        }
        Ok(None)
    }

    fn return_pct(&self, close: &Value) -> Result<Value> {
        match (self.entry, close) {
            (Some(entry), &Number(close)) if entry > 0 => Ok(Number(rounded(
                (i128::from(close) - i128::from(entry)) * SCALE,
                i128::from(entry),
            )?)),
            _ => Ok(Missing),
        }
    }
}

pub struct Engine<'a> {
    module: &'a Module,
    cache: Vec<Option<Value>>,
    history: HashMap<usize, VecDeque<Value>>,
    windows: HashMap<usize, Rolling>,
    state_nodes: Vec<usize>,
    position: Position,
}

impl<'a> Engine<'a> {
    pub fn new(module: &'a Module) -> Self {
        let state_nodes = module
            .nodes
            .iter()
            .enumerate()
            .filter_map(|(index, node)| {
                matches!(node, Node::Window(..) | Node::Cross(..)).then_some(index)
            })
            .collect();
        Self {
            module,
            cache: vec![None; module.nodes.len()],
            history: HashMap::new(),
            windows: HashMap::new(),
            state_nodes,
            position: Position::default(),
        }
    }

    fn prior(&self, index: usize, lag: usize) -> Value {
        self.history
            .get(&index)
            .and_then(|values| values.get(lag - 1))
            .cloned()
            .unwrap_or(Missing)
    }

    fn eval(&mut self, index: usize, bar: &Bar, depth: usize) -> Result<Value> {
        if let Some(value) = &self.cache[index] {
            return Ok(value.clone());
        }
        if depth > 256 {
            return Err("평가 깊이 제한을 초과했습니다.".into());
        }
        let value = match self.module.nodes[index].clone() {
            Node::Const(value) => value,
            Node::Field(name) => self.field(&name, bar)?,
            Node::Unary(op, arg) => match (op, self.eval(arg, bar, depth + 1)?) {
                (_, Missing) => Missing,
                (Unary::Neg, Number(value)) => Number(rounded(-i128::from(value), 1)?),
                (Unary::Not, Bool(value)) => Bool(!value),
                _ => return Err("단항 연산 타입이 맞지 않습니다.".into()),
            },
            Node::Binary(op, a, b) => {
                let left = self.eval(a, bar, depth + 1)?;
                match (op, &left) {
                    (Binary::And, Bool(false)) | (Binary::Or, Bool(true)) => left,
                    _ => binary(op, left, self.eval(b, bar, depth + 1)?)?,
                }
            }
            Node::Lag(arg, 0) => self.eval(arg, bar, depth + 1)?,
            Node::Lag(arg, lag) => self.prior(arg, lag),
            Node::Window(op, arg, size) => {
                let value = self.eval(arg, bar, depth + 1)?;
                self.windows
                    .entry(index)
                    .or_default()
                    .push(value, size, op)?
            }
            Node::Cross(up, a, b) => {
                let (latest_a, latest_b) =
                    (self.eval(a, bar, depth + 1)?, self.eval(b, bar, depth + 1)?);
                match (self.prior(a, 1), self.prior(b, 1), latest_a, latest_b) {
                    (Number(old_a), Number(old_b), Number(a), Number(b)) => Bool(if up {
                        old_a <= old_b && a > b
                    } else {
                        old_a >= old_b && a < b
                    }),
                    _ => Missing,
                }
            }
        };
        self.cache[index] = Some(value.clone());
        Ok(value)
    }

    fn field(&self, name: &str, bar: &Bar) -> Result<Value> {
        let close = bar.get("close").unwrap_or(&Missing);
        Ok(match name {
            "position.shares" => Number(self.position.shares * SCALE as i64),
            "position.avg_entry_price" => self.position.entry.map_or(Missing, Number),
            "position.return_pct" => self.position.return_pct(close)?,
            "change_from_prev_close_pct" => match (close, bar.get("prev_day_close")) {
                (&Number(close), Some(&Number(prev))) if prev > 0 => Number(rounded(
                    (i128::from(close) - i128::from(prev)) * SCALE,
                    i128::from(prev),
                )?),
                _ => Missing,
            },
            _ => bar.get(name).cloned().unwrap_or(Missing),
        })
    }

    pub fn step(&mut self, bar: &Bar) -> Result<Vec<String>> {
        self.cache.fill(None);
        let mut events = Vec::new();
        if let Some(fill) = self.position.fill(bar.get("open").unwrap_or(&Missing))? {
            events.push(fill);
        }
        for i in 0..self.state_nodes.len() {
            self.eval(self.state_nodes[i], bar, 0)?;
        }
        let stop = match (
            self.module.stop_loss,
            self.position
                .return_pct(bar.get("close").unwrap_or(&Missing))?,
        ) {
            (Some(limit), Number(pct)) => pct <= -limit,
            _ => false,
        };
        if stop {
            self.queue(false, self.position.shares, "stop_loss", &mut events);
        }
        for output in &self.module.outputs {
            match output {
                Output::Eval(index) => {
                    self.eval(*index, bar, 0)?;
                }
                Output::Signal(name, index) if self.eval(*index, bar, 0)? == Bool(true) => {
                    events.push(format!("signal\t{name}"));
                }
                Output::Plot(name, index) => {
                    let value = self.eval(*index, bar, 0)?;
                    events.push(format!("plot\t{name}\t{}", display(&value)));
                }
                Output::Order(buy, test, shares)
                    if !stop && self.eval(*test, bar, 0)? == Bool(true) =>
                {
                    self.queue(*buy, *shares, "strategy", &mut events);
                }
                _ => {}
            }
        }
        let mut completed = Vec::new();
        for (&index, &size) in &self.module.history {
            completed.push((index, size, self.eval(index, bar, 0)?));
        }
        for (index, size, value) in completed {
            let history = self.history.entry(index).or_default();
            if history.len() == size {
                history.pop_back();
            }
            history.push_front(value);
        }
        Ok(events)
    }

    fn queue(&mut self, buy: bool, shares: i64, reason: &str, events: &mut Vec<String>) {
        if self.position.pending.is_some() || buy == (self.position.shares > 0) {
            return;
        }
        let shares = if buy {
            shares
        } else {
            shares.min(self.position.shares)
        };
        self.position.pending = Some(Order { buy, shares });
        let side = if buy { "buy" } else { "sell" };
        events.push(format!("intent\t{side}\t{shares}\t{reason}"));
    }
}

fn display(value: &Value) -> String {
    match value {
        Missing => "null".into(),
        Bool(value) => value.to_string(),
        Text(value) => value.clone(),
        Number(value) => {
            let magnitude = i128::from(*value).abs();
            let prefix = if *value < 0 { "-" } else { "" };
            let fraction = format!("{:06}", magnitude % SCALE);
            if magnitude % SCALE == 0 {
                format!("{prefix}{}", magnitude / SCALE)
            } else {
                format!(
                    "{prefix}{}.{}",
                    magnitude / SCALE,
                    fraction.trim_end_matches('0')
                )
            }
        }
    }
}
