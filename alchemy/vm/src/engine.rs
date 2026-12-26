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
            Window::Exponential | Window::Strength => {
                return Err("EMA와 RSI는 이동창으로 계산하지 않습니다.".into())
            }
        }))
    }
}

/// 직전 값을 이어받아 계산하는 지표. 값이 빠지면 처음부터 다시 준비한다.
#[derive(Default)]
struct Smoothed {
    previous: Option<i64>,
    samples: usize,
    up: i128,
    down: i128,
}

impl Smoothed {
    fn push(&mut self, value: Value, size: usize, op: Window) -> Result<Value> {
        let price = match value {
            Number(price) => price,
            Missing => {
                *self = Self::default();
                return Ok(Missing);
            }
            _ => return Err("지표에 수치 입력이 필요합니다.".into()),
        };
        match op {
            Window::Exponential => self.exponential(price, size),
            _ => self.strength(price, size),
        }
    }

    /// 첫 값은 `size`개의 산술평균이다. 준비되기 전에는 `up`에 합을 모은다.
    fn exponential(&mut self, price: i64, size: usize) -> Result<Value> {
        let count = size as i128;
        if let Some(average) = self.previous {
            let weighted = i128::from(average) * (count - 1) + i128::from(price) * 2;
            self.previous = Some(rounded(weighted, count + 1)?);
        } else {
            self.up += i128::from(price);
            self.samples += 1;
            if self.samples == size {
                self.previous = Some(rounded(self.up, count)?);
            }
        }
        Ok(self.previous.map_or(Missing, Number))
    }

    /// `up`과 `down`은 준비 중에는 합, 준비된 뒤에는 평균 상승분과 평균 하락분이다.
    fn strength(&mut self, price: i64, size: usize) -> Result<Value> {
        let Some(previous) = self.previous.replace(price) else {
            return Ok(Missing);
        };
        let change = i128::from(price) - i128::from(previous);
        let (gain, loss) = (change.max(0), (-change).max(0));
        let count = size as i128;
        if self.samples < size {
            self.samples += 1;
            self.up += gain;
            self.down += loss;
            if self.samples < size {
                return Ok(Missing);
            }
            self.up = i128::from(rounded(self.up, count)?);
            self.down = i128::from(rounded(self.down, count)?);
        } else {
            self.up = i128::from(rounded(self.up * (count - 1) + gain, count)?);
            self.down = i128::from(rounded(self.down * (count - 1) + loss, count)?);
        }
        let total = self.up + self.down;
        if total == 0 {
            return Ok(Number(rounded(50 * SCALE, 1)?));
        }
        Ok(Number(rounded(100 * SCALE * self.up, total)?))
    }
}

/// 최근 사건을 찾는다. 확인하지 못한 시간이 있으면 "없었다"고 단정하지 않는다.
#[derive(Default)]
struct Occurrence {
    last_event: Option<i64>,
    unknown_until: Option<i64>,
}

impl Occurrence {
    fn push(&mut self, event: Value, time: i64, bar_start: i64, lookback: i64) -> Result<Value> {
        // 첫 봉보다 앞은 관측하지 않은 시간이다.
        self.unknown_until.get_or_insert(bar_start);
        match event {
            Bool(true) => self.last_event = Some(time),
            Bool(false) => {}
            Missing => self.unknown_until = Some(time),
            _ => return Err("사건 입력에는 true 또는 false가 필요합니다.".into()),
        }
        let window_start = time - lookback;
        if self.last_event.is_some_and(|event| event > window_start) {
            return Ok(Bool(true));
        }
        if self
            .unknown_until
            .is_some_and(|unknown| unknown > window_start)
        {
            return Ok(Missing);
        }
        Ok(Bool(false))
    }
}

#[derive(Clone, Copy)]
struct Order {
    buy: bool,
    shares: i64,
}

impl Order {
    fn unfilled(&self, reason: &str) -> String {
        format!("unfilled\t{}\t{}\t{reason}", side(self.buy), self.shares)
    }
}

fn side(buy: bool) -> &'static str {
    if buy {
        "buy"
    } else {
        "sell"
    }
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
            return Ok(Some(order.unfilled("no_price")));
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
    smoothed: HashMap<usize, Smoothed>,
    occurrences: HashMap<usize, Occurrence>,
    state_nodes: Vec<usize>,
    position: Position,
    is_first_bar: bool,
}

impl<'a> Engine<'a> {
    pub fn new(module: &'a Module) -> Self {
        let state_nodes = module
            .nodes
            .iter()
            .enumerate()
            .filter_map(|(index, node)| node.is_indicator().then_some(index))
            .collect();
        Self {
            module,
            cache: vec![None; module.nodes.len()],
            history: HashMap::new(),
            windows: HashMap::new(),
            smoothed: HashMap::new(),
            occurrences: HashMap::new(),
            state_nodes,
            position: Position::default(),
            is_first_bar: true,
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
            Node::Window(op @ (Window::Exponential | Window::Strength), arg, size) => {
                let value = self.eval(arg, bar, depth + 1)?;
                self.smoothed
                    .entry(index)
                    .or_default()
                    .push(value, size, op)?
            }
            Node::Within(arg, minutes) => {
                let event = self.eval(arg, bar, depth + 1)?;
                let Some(&Number(time)) = bar.get("bar_close_time") else {
                    return Err("사건을 찾으려면 봉의 마감 시각이 필요합니다.".into());
                };
                let bar_start = time - i64::from(self.module.minutes) * 60;
                self.occurrences.entry(index).or_default().push(
                    event,
                    time,
                    bar_start,
                    minutes as i64 * 60,
                )?
            }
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
                Output::Plot(plot) => {
                    let value = self.eval(plot.node, bar, 0)?;
                    let mut event = format!("plot\t{}\t{}", plot.name, display(&value));
                    if !plot.color.is_empty() || !plot.panel.is_empty() {
                        event.push_str(&format!("\t{}\t{}", plot.color, plot.panel));
                    }
                    events.push(event);
                }
                Output::Marker(marker) if self.eval(marker.when, bar, 0)? == Bool(true) => {
                    let mut event = format!(
                        "marker\t{}\t{}\t{}",
                        marker.label, marker.color, marker.shape
                    );
                    if let Some(price) = marker.price {
                        let price = self.eval(price, bar, 0)?;
                        event.push_str(&format!("\t{}", display(&price)));
                    }
                    events.push(event);
                }
                Output::Level(level) if self.is_first_bar => {
                    let value = self.eval(level.node, bar, 0)?;
                    events.push(format!(
                        "hline\t{}\t{}\t{}",
                        display(&value),
                        level.color,
                        level.panel
                    ));
                }
                Output::Order(buy, test, shares)
                    if !stop && self.eval(*test, bar, 0)? == Bool(true) =>
                {
                    self.queue(*buy, *shares, "strategy", &mut events);
                }
                _ => {}
            }
        }
        self.is_first_bar = false;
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
        events.push(format!("intent\t{}\t{shares}\t{reason}", side(buy)));
    }

    /// 더 처리할 봉이 없을 때 부른다. 체결할 다음 봉이 없는 주문을 취소하고 이유를 돌려준다.
    pub fn finish(&mut self) -> Option<String> {
        let order = self.position.pending.take()?;
        Some(order.unfilled("end_of_data"))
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
