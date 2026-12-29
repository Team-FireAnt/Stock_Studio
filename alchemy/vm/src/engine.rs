use std::cell::RefCell;
use std::collections::VecDeque;
use std::ops::RangeInclusive;
use std::rc::Rc;
use std::sync::Arc;

use crate::account::Account;
use crate::event::{format_value, Condition, Event, Side};
use crate::module::{
    Binary, Level, Marker, Module, Node, Output, Result, Unary, Unit, Value, Window,
};
use Value::{Bool, Missing, Number};

pub const SCALE: i128 = 1_000_000;

/// 봉 하나의 값. 열이 열 개쯤이라 해시로 찾는 것보다 앞에서부터 견주는 쪽이 빠르다.
#[derive(Clone, Default)]
pub struct Bar(Vec<(Arc<str>, Value)>);

impl Bar {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn with_capacity(count: usize) -> Self {
        Self(Vec::with_capacity(count))
    }

    pub fn get(&self, name: &str) -> Option<&Value> {
        self.0
            .iter()
            .find_map(|(other, value)| (other.as_ref() == name).then_some(value))
    }

    pub fn insert(&mut self, name: Arc<str>, value: Value) {
        match self.0.iter_mut().find(|(other, _)| *other == name) {
            Some((_, existing)) => *existing = value,
            None => self.0.push((name, value)),
        }
    }
}

impl<const COUNT: usize> From<[(String, Value); COUNT]> for Bar {
    fn from(values: [(String, Value); COUNT]) -> Self {
        let mut bar = Self::new();
        for (name, value) in values {
            bar.insert(name.into(), value);
        }
        bar
    }
}

/// 장이 열린 뒤 첫 봉이라서 사지 않은 주문의 이유. 쉬는 동안 벌어진 가격 때문에 사는 것을 막는다.
const FIRST_BAR: &str = "first_bar";
const SEOUL_OFFSET_SECONDS: i64 = 9 * 60 * 60;
const DAY_SECONDS: i64 = 24 * 60 * 60;
/// 정규장이 열리는 09:00.
const REGULAR_OPEN_SECONDS: i64 = 9 * 60 * 60;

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
    side: Side,
    shares: i64,
    reason: &'static str,
    /// 주문을 낸 봉의 종가. 체결 가격과의 차이가 슬리피지다.
    signal_price: Option<i64>,
}

impl Order {
    fn intent(self, conditions: Vec<Condition>) -> Event {
        Event::Intent {
            side: self.side,
            shares: self.shares,
            reason: self.reason,
            signal_price: self.signal_price,
            conditions,
        }
    }

    fn unfilled(self, reason: &'static str) -> Event {
        Event::Unfilled {
            side: self.side,
            shares: self.shares,
            reason,
        }
    }
}

#[derive(Default)]
struct Position {
    shares: i64,
    entry: Option<i64>,
    /// 들고 있는 주식을 살 때 낸 수수료. 팔 때마다 판 만큼 손익에서 뺀다.
    buy_fee: i64,
    /// 가장 최근 종가. 봉이 없는 동안에는 이 가격으로 평가한다.
    last_close: Option<i64>,
    pending: Option<Order>,
}

impl Position {
    fn fill(
        &mut self,
        open: &Value,
        is_first_of_session: bool,
        account: &mut Account,
    ) -> Result<Option<Event>> {
        let Some(order) = self.pending.take() else {
            return Ok(None);
        };
        if is_first_of_session && matches!(order.side, Side::Buy) {
            return Ok(Some(order.unfilled(FIRST_BAR)));
        }
        let &Number(price) = open else {
            return Ok(Some(order.unfilled("no_price")));
        };
        match order.side {
            Side::Buy if self.shares == 0 => self.buy(order, price, account).map(Some),
            Side::Sell if self.shares > 0 => self.sell(order, price, account).map(Some),
            _ => Ok(None),
        }
    }

    /// 돈이 모자라면 살 수 있는 만큼만 사지 않고 주문을 취소한다. 전략에 적힌 수량을 지키기 위해서다.
    fn buy(&mut self, order: Order, price: i64, account: &mut Account) -> Result<Event> {
        let Some(fee) = account.pay(i128::from(price) * i128::from(order.shares))? else {
            return Ok(order.unfilled("no_cash"));
        };
        self.entry = Some(price);
        self.shares = order.shares;
        self.buy_fee = fee;
        Ok(Event::Fill {
            side: Side::Buy,
            shares: order.shares,
            price,
            fee,
            tax: 0,
            profit: None,
            reason: order.reason,
        })
    }

    fn sell(&mut self, order: Order, price: i64, account: &mut Account) -> Result<Event> {
        let shares = self.shares.min(order.shares);
        let entry = self.entry.ok_or("보유분 매입가가 없습니다.")?;
        let (fee, tax) = account.receive(i128::from(price) * i128::from(shares))?;
        let costs = i128::from(self.take_buy_fee(shares)?) + i128::from(fee) + i128::from(tax);
        let profit = rounded(
            (i128::from(price) - i128::from(entry)) * i128::from(shares) - costs,
            1,
        )?;
        self.shares -= shares;
        if self.shares == 0 {
            self.entry = None;
        }
        Ok(Event::Fill {
            side: Side::Sell,
            shares,
            price,
            fee,
            tax,
            profit: Some(profit),
            reason: order.reason,
        })
    }

    /// 살 때 낸 수수료 중 파는 주식의 몫. 1원이 안 되는 나머지는 마지막에 팔 때 모두 뺀다.
    fn take_buy_fee(&mut self, sold_shares: i64) -> Result<i64> {
        let share = i128::from(self.buy_fee) * i128::from(sold_shares) / i128::from(self.shares);
        let fee = if sold_shares == self.shares {
            self.buy_fee
        } else {
            rounded(share / SCALE * SCALE, 1)?
        };
        self.buy_fee -= fee;
        Ok(fee)
    }

    fn market_value(&self) -> i128 {
        let price = self.last_close.or(self.entry).unwrap_or(0);
        i128::from(price) * i128::from(self.shares)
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

fn read_close_time(bar: &Bar) -> Option<i64> {
    match bar.get("bar_close_time") {
        Some(&Number(time)) => Some(time),
        _ => None,
    }
}

/// 봉이 속한 장. 프리장과 정규장은 따로 열리므로 첫 봉도 따로 있다.
#[derive(Clone, Copy, PartialEq)]
struct Session {
    /// 1970년부터 센 한국 날짜.
    day: i64,
    is_premarket: bool,
}

impl Session {
    fn new(open_time: i64) -> Self {
        let seoul_time = open_time + SEOUL_OFFSET_SECONDS;
        Self {
            day: seoul_time.div_euclid(DAY_SECONDS),
            is_premarket: seoul_time.rem_euclid(DAY_SECONDS) < REGULAR_OPEN_SECONDS,
        }
    }
}

/// 노드 하나가 앞의 봉에서 이어받는 것.
#[derive(Default)]
struct NodeState {
    history: VecDeque<Value>,
    window: Rolling,
    smoothed: Smoothed,
    occurrence: Occurrence,
}

pub struct Engine<'a> {
    module: &'a Module,
    cache: Vec<Option<Value>>,
    /// 노드 번호로 바로 찾는다. 상태가 없는 노드의 자리는 비어 있다.
    states: Vec<NodeState>,
    state_nodes: Vec<usize>,
    position: Position,
    account: Rc<RefCell<Account>>,
    is_first_bar: bool,
    last_session: Option<Session>,
    is_first_of_session: bool,
    /// 이 시각부터 끝난 봉에서만 주문한다. 없으면 처음부터 주문한다.
    trade_from: Option<i64>,
    /// 조건 값을 모두 남길 봉의 마감 시각.
    trace_times: Option<RangeInclusive<i64>>,
}

impl<'a> Engine<'a> {
    /// 돈을 따지지 않고 전략에 적힌 수량대로 사고판다.
    pub fn new(module: &'a Module) -> Self {
        Self::with_account(module, Rc::default())
    }

    /// 종목 하나를 맡는다. 여러 종목이 한 계좌를 쓰려면 같은 `account`를 넘긴다.
    pub fn with_account(module: &'a Module, account: Rc<RefCell<Account>>) -> Self {
        let state_nodes = module
            .nodes
            .iter()
            .enumerate()
            .filter_map(|(index, node)| node.is_indicator().then_some(index))
            .collect();
        Self {
            module,
            cache: vec![None; module.nodes.len()],
            states: module.nodes.iter().map(|_| NodeState::default()).collect(),
            state_nodes,
            position: Position::default(),
            account,
            is_first_bar: true,
            last_session: None,
            is_first_of_session: false,
            trade_from: None,
            trace_times: None,
        }
    }

    /// 그 전에 끝난 봉은 지표를 계산하는 데만 쓴다.
    pub fn set_trade_from(&mut self, close_time: i64) {
        self.trade_from = Some(close_time);
    }

    /// 마감 시각이 이 안에 있는 봉마다 `Event::Trace`를 낸다.
    pub fn set_trace_times(&mut self, close_times: RangeInclusive<i64>) {
        self.trace_times = Some(close_times);
    }

    fn prior(&self, index: usize, lag: usize) -> Value {
        self.states[index]
            .history
            .get(lag - 1)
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
        let module = self.module;
        let value = match module.nodes[index] {
            Node::Const(ref value) => value.clone(),
            Node::Field(ref name) => self.field(name, bar)?,
            Node::ContainsStock(set, stock) => {
                let set = self.eval(set, bar, depth + 1)?;
                let stock = self.eval(stock, bar, depth + 1)?;
                match (set, stock) {
                    (Missing, _) | (_, Missing) => Missing,
                    (Value::StockSet(codes), Value::Text(code)) => Bool(codes.contains(&code)),
                    _ => return Err("E_TYPE: 종목 집합과 평가 대상 종목이 필요합니다.".into()),
                }
            }
            Node::StockCount(set) => match self.eval(set, bar, depth + 1)? {
                Missing => Missing,
                Value::StockSet(codes) => Number(rounded(codes.len() as i128 * SCALE, 1)?),
                _ => return Err("E_TYPE: 종목 집합이 필요합니다.".into()),
            },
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
                self.states[index].smoothed.push(value, size, op)?
            }
            Node::Within(arg, minutes) => {
                let event = self.eval(arg, bar, depth + 1)?;
                let Some(&Number(time)) = bar.get("bar_close_time") else {
                    return Err("사건을 찾으려면 봉의 마감 시각이 필요합니다.".into());
                };
                let bar_start = time - i64::from(self.module.minutes) * 60;
                self.states[index]
                    .occurrence
                    .push(event, time, bar_start, minutes as i64 * 60)?
            }
            Node::Window(op, arg, size) => {
                let value = self.eval(arg, bar, depth + 1)?;
                self.states[index].window.push(value, size, op)?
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
            "stock" => bar.get("stock.ticker").cloned().unwrap_or(Missing),
            "position.shares" => Number(self.position.shares * SCALE as i64),
            "position.avg_entry_price" => self.position.entry.map_or(Missing, Number),
            "position.return_pct" => self.position.return_pct(close)?,
            "change_from_prev_close_pct" | "leader.change_from_prev_close_pct" => {
                let prices = if name.starts_with("leader.") {
                    (bar.get("leader.close"), bar.get("leader.prev_day_close"))
                } else {
                    (Some(close), bar.get("prev_day_close"))
                };
                match prices {
                    (Some(&Number(close)), Some(&Number(prev))) if prev > 0 => Number(rounded(
                        (i128::from(close) - i128::from(prev)) * SCALE,
                        i128::from(prev),
                    )?),
                    _ => Missing,
                }
            }
            _ => bar.get(name).cloned().unwrap_or(Missing),
        })
    }

    pub fn step(&mut self, bar: &Bar) -> Result<Vec<Event>> {
        self.cache.fill(None);
        self.check_session(bar);
        let mut events = Vec::new();
        let open = bar.get("open").unwrap_or(&Missing);
        let fill = self.position.fill(
            open,
            self.is_first_of_session,
            &mut self.account.borrow_mut(),
        )?;
        if let Some(fill) = fill {
            events.push(fill);
        }
        if let Some(&Number(close)) = bar.get("close") {
            self.position.last_close = Some(close);
        }
        for i in 0..self.state_nodes.len() {
            self.eval(self.state_nodes[i], bar, 0)?;
        }
        let stop = self.check_stop_loss(bar)?;
        let is_stopped = stop.is_some();
        if let Some(condition) = stop {
            if let Some(order) = self.queue(Side::Sell, self.position.shares, "stop_loss") {
                events.push(order.intent(vec![condition]));
            }
        }
        let module = self.module;
        for output in &module.outputs {
            events.extend(self.run_output(output, bar, is_stopped)?);
        }
        if self.is_first_of_session && self.has_pending_buy() {
            events.extend(self.cancel_order(FIRST_BAR));
        }
        // 이 봉을 history에 넣은 뒤에는 앞의 봉을 가리키는 조건의 값이 달라진다.
        if self.is_traced(bar) {
            events.push(self.create_trace(bar)?);
        }
        self.is_first_bar = false;
        self.save_history(bar)?;
        Ok(events)
    }

    fn can_trade(&self, bar: &Bar) -> bool {
        let Some(start) = self.trade_from else {
            return true;
        };
        read_close_time(bar).is_some_and(|time| time >= start)
    }

    fn is_traced(&self, bar: &Bar) -> bool {
        let Some(times) = &self.trace_times else {
            return false;
        };
        read_close_time(bar).is_some_and(|time| times.contains(&time))
    }

    fn create_trace(&mut self, bar: &Bar) -> Result<Event> {
        let conditions = self
            .module
            .find_conditions()
            .into_iter()
            .map(|node| self.read_condition(node, bar))
            .collect();
        let close = bar.get("close").unwrap_or(&Missing);
        Ok(Event::Trace {
            conditions,
            shares: self.position.shares,
            entry: self.position.entry,
            return_pct: self.position.return_pct(close)?,
        })
    }

    /// 봉의 시각을 모르거나 하루에 봉이 하나뿐이면 막지 않는다. 막으면 한 번도 살 수 없다.
    fn check_session(&mut self, bar: &Bar) {
        let bar_seconds = i64::from(self.module.minutes) * 60;
        let close_time = match read_close_time(bar) {
            Some(time) if bar_seconds < DAY_SECONDS => time,
            _ => return,
        };
        let open_time = close_time - bar_seconds;
        let session = Session::new(open_time);
        self.is_first_of_session = self.last_session.replace(session) != Some(session);
    }

    fn has_pending_buy(&self) -> bool {
        let pending = self.position.pending;
        pending.is_some_and(|order| matches!(order.side, Side::Buy))
    }

    /// 손절이 걸린 봉에서는 다른 주문을 내지 않는다.
    fn run_output(
        &mut self,
        output: &Output,
        bar: &Bar,
        is_stopped: bool,
    ) -> Result<Option<Event>> {
        match output {
            Output::Eval(index) => {
                self.eval(*index, bar, 0)?;
                Ok(None)
            }
            Output::Signal(name, index) => {
                let is_on = self.is_true(*index, bar)?;
                Ok(is_on.then(|| Event::Signal { name: name.clone() }))
            }
            Output::Plot(plot) => Ok(Some(Event::Plot {
                name: plot.name.clone(),
                value: self.eval(plot.node, bar, 0)?,
                color: plot.color.clone(),
                panel: plot.panel.clone(),
                unit: self.module.unit(plot.node),
            })),
            Output::Marker(marker) => self.create_marker(marker, bar),
            Output::Level(level) => self.create_hline(level, bar),
            Output::Order(..) | Output::SellExpr { .. } if is_stopped || !self.can_trade(bar) => {
                Ok(None)
            }
            Output::Order(buy, test, shares) => {
                let side = if *buy { Side::Buy } else { Side::Sell };
                if !self.is_true(*test, bar)? {
                    return Ok(None);
                }
                Ok(self.order(*test, side, *shares, bar))
            }
            Output::SellExpr { test, quantity } => self.sell_quantity(*test, *quantity, bar),
        }
    }

    fn is_true(&mut self, index: usize, bar: &Bar) -> Result<bool> {
        Ok(self.eval(index, bar, 0)? == Bool(true))
    }

    fn create_marker(&mut self, marker: &Marker, bar: &Bar) -> Result<Option<Event>> {
        if !self.is_true(marker.when, bar)? {
            return Ok(None);
        }
        let price = marker
            .price
            .map(|price| self.eval(price, bar, 0))
            .transpose()?;
        Ok(Some(Event::Marker {
            label: marker.label.clone(),
            color: marker.color.clone(),
            shape: marker.shape.clone(),
            price,
        }))
    }

    fn create_hline(&mut self, level: &Level, bar: &Bar) -> Result<Option<Event>> {
        if !self.is_first_bar {
            return Ok(None);
        }
        Ok(Some(Event::Hline {
            value: self.eval(level.node, bar, 0)?,
            color: level.color.clone(),
            panel: level.panel.clone(),
            unit: self.module.unit(level.node),
        }))
    }

    /// 수량은 주문을 판단한 봉의 보유량으로 정한다. 다음 봉에서 다시 계산하지 않는다.
    fn sell_quantity(&mut self, test: usize, quantity: usize, bar: &Bar) -> Result<Option<Event>> {
        if !self.is_true(test, bar)? {
            return Ok(None);
        }
        let shares = match self.eval(quantity, bar, 0)? {
            Number(value) => value / SCALE as i64,
            Missing => return Ok(None),
            _ => return Err("매도 수량식의 값은 수치여야 합니다.".into()),
        };
        // 1주가 안 되면 주문하지 않는다.
        if shares < 1 {
            return Ok(None);
        }
        Ok(self.order(test, Side::Sell, shares, bar))
    }

    fn order(&mut self, test: usize, side: Side, shares: i64, bar: &Bar) -> Option<Event> {
        let order = self.queue(side, shares, "strategy")?;
        Some(order.intent(self.read_conditions(test, bar)))
    }

    fn save_history(&mut self, bar: &Bar) -> Result<()> {
        let module = self.module;
        for &index in module.history.keys() {
            self.eval(index, bar, 0)?;
        }
        // 모두 계산한 뒤에 넣는다. 먼저 넣으면 뒤에 계산하는 값이 이 봉을 앞의 봉으로 본다.
        for (&index, &size) in &module.history {
            let value = self.cache[index].clone().unwrap_or(Missing);
            let history = &mut self.states[index].history;
            if history.len() == size {
                history.pop_back();
            }
            history.push_front(value);
        }
        Ok(())
    }

    /// 손절해야 하면 그 근거를 돌려준다.
    fn check_stop_loss(&self, bar: &Bar) -> Result<Option<Condition>> {
        let Some(limit) = self.module.stop_loss else {
            return Ok(None);
        };
        let close = bar.get("close").unwrap_or(&Missing);
        let return_pct = self.position.return_pct(close)?;
        if !matches!(return_pct, Number(value) if value <= -limit) {
            return Ok(None);
        }
        let limit_pct = format_value(&Number(-limit * 100));
        Ok(Some(Condition {
            text: format!("position.return_pct <= {limit_pct}%"),
            unit: Unit::Percent,
            compared: Some((return_pct, Number(-limit))),
            passed: Bool(true),
        }))
    }

    fn read_conditions(&mut self, test: usize, bar: &Bar) -> Vec<Condition> {
        let nodes = self.module.split_conditions(test);
        nodes
            .into_iter()
            .map(|node| self.read_condition(node, bar))
            .collect()
    }

    fn read_condition(&mut self, node: usize, bar: &Bar) -> Condition {
        let label = self.module.labels.get(&node).cloned().unwrap_or_default();
        let compared = self.module.nodes[node].compared();
        Condition {
            text: label.text,
            unit: label.unit,
            compared: compared
                .map(|(left, right)| (self.explain(left, bar), self.explain(right, bar))),
            passed: self.explain(node, bar),
        }
    }

    /// 앞 조건에서 이미 결정돼 계산하지 않은 값도 읽는다. 설명 때문에 실행이 멈추면 안 되므로
    /// 0으로 나누는 것처럼 계산할 수 없는 값은 모르는 값으로 둔다.
    fn explain(&mut self, node: usize, bar: &Bar) -> Value {
        self.eval(node, bar, 0).unwrap_or(Missing)
    }

    /// 주문을 낼 수 있으면 다음 봉에 체결하도록 예약한다.
    fn queue(&mut self, side: Side, ordered_shares: i64, reason: &'static str) -> Option<Order> {
        let held_shares = self.position.shares;
        let shares = match side {
            Side::Buy if held_shares == 0 => ordered_shares,
            Side::Sell if held_shares > 0 => ordered_shares.min(held_shares),
            _ => return None,
        };
        if self.position.pending.is_some() {
            return None;
        }
        let order = Order {
            side,
            shares,
            reason,
            signal_price: self.position.last_close,
        };
        self.position.pending = Some(order);
        Some(order)
    }

    /// 들고 있는 주식을 가장 최근 종가로 평가한 금액. 팔 때 낼 수수료와 세금은 빼지 않는다.
    pub fn market_value(&self) -> i128 {
        self.position.market_value()
    }

    /// 더 처리할 봉이 없을 때 부른다. 체결할 다음 봉이 없는 주문을 취소하고 이유를 돌려준다.
    pub fn finish(&mut self) -> Option<Event> {
        self.cancel_order("end_of_data")
    }

    /// 체결을 기다리는 주문이 있으면 취소하고 이유를 돌려준다.
    pub fn cancel_order(&mut self, reason: &'static str) -> Option<Event> {
        let order = self.position.pending.take()?;
        Some(order.unfilled(reason))
    }
}
