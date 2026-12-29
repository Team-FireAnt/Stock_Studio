//! 읽은 봉을 전략에 차례로 넣고, 종목들이 한 계좌의 돈을 함께 쓰게 한다.

use std::cell::RefCell;
use std::collections::BTreeMap;
use std::ops::RangeInclusive;
use std::rc::Rc;

use crate::account::{Account, Costs};
use crate::bars::{parse_scaled, read_stock_code, InputBar};
use crate::engine::{Engine, SCALE};
use crate::event::Event;
use crate::halts::Halts;
use crate::module::{Module, Result};
use crate::report::Report;

/// 거래가 정지돼 체결되지 않은 주문의 이유.
const HALTED: &str = "halted";
const MAX_COST_PCT: i64 = 100 * SCALE as i64;

/// 계좌와 기간. 아무것도 정하지 않으면 돈을 따지지 않고 모든 봉에서 사고판다.
#[derive(Default)]
pub struct Settings {
    /// 처음에 가진 돈. 없으면 돈을 따지지 않고 종목 하나만 돌린다.
    pub cash: Option<i64>,
    pub costs: Costs,
    /// 이 시각부터 끝난 봉에서만 주문한다.
    pub trade_from: Option<i64>,
    pub trace: Option<TraceRequest>,
}

impl Settings {
    fn create_account(&self) -> Account {
        match self.cash {
            Some(cash) => Account::new(cash, self.costs),
            None => Account::default(),
        }
    }
}

/// 조건 값을 봉마다 볼 종목과 봉의 마감 시각.
pub struct TraceRequest {
    pub stock_code: String,
    pub close_times: RangeInclusive<i64>,
}

pub fn parse_cash(text: &str) -> Result<i64> {
    match parse_scaled(text)? {
        cash if cash > 0 => Ok(cash),
        _ => Err(format!("--cash에는 0보다 큰 금액이 필요합니다: {text}")),
    }
}

pub fn parse_cost(text: &str) -> Result<i64> {
    match parse_scaled(text)? {
        percent if (0..MAX_COST_PCT).contains(&percent) => Ok(percent),
        _ => Err(format!(
            "수수료와 세금은 0 이상 100 미만의 %여야 합니다: {text}"
        )),
    }
}

/// 봉 하나를 넣고 나온 결과.
pub struct BarResult {
    pub number: usize,
    pub close_time: i64,
    stock: Option<String>,
    /// 한 봉에서 나온 사건 전부여야 한다.
    pub events: Vec<Event>,
    /// 이 봉까지 넣은 뒤 계좌의 평가 금액. 처음 가진 돈을 정하지 않았으면 없다.
    equity: Option<i128>,
}

impl BarResult {
    pub fn add_to(self, report: &mut Report) -> Result<()> {
        report.set_stock(self.stock);
        report.add_bar(self.close_time, self.events)?;
        match self.equity {
            Some(value) => report.set_equity(self.close_time, value),
            None => Ok(()),
        }
    }
}

/// 한 계좌로 여러 종목을 돌린다. 종목마다 지표와 보유 주식은 따로이고 돈만 함께 쓴다.
pub struct Portfolio<'a> {
    module: &'a Module,
    /// 거래정지를 찾거나 종목을 나누려면 봉마다 종목 코드가 있어야 한다.
    requires_stock_code: bool,
    halts: Halts,
    bar_seconds: i64,
    account: Rc<RefCell<Account>>,
    traders: BTreeMap<Option<String>, Trader<'a>>,
    settings: &'a Settings,
}

/// 종목 하나를 맡는다.
struct Trader<'a> {
    engine: Engine<'a>,
    /// 마지막 봉의 번호와 마감 시각.
    last_bar: Option<(usize, i64)>,
}

impl<'a> Portfolio<'a> {
    pub fn new(module: &'a Module, halts: Option<Halts>, settings: &'a Settings) -> Self {
        Self {
            module,
            requires_stock_code: halts.is_some() || settings.cash.is_some(),
            halts: halts.unwrap_or_default(),
            bar_seconds: i64::from(module.minutes) * 60,
            account: Rc::new(RefCell::new(settings.create_account())),
            traders: BTreeMap::new(),
            settings,
        }
    }

    pub fn step(&mut self, input: InputBar) -> Result<BarResult> {
        if self.requires_stock_code {
            check_stock_code(&input)?;
        }
        let InputBar { row, time, bar } = input;
        let stock = read_stock_code(&bar).map(String::from);
        if !self.traders.contains_key(&stock) {
            let trader = self.create_trader(stock.as_deref());
            self.traders.insert(stock.clone(), trader);
        }
        let trader = self
            .traders
            .get_mut(&stock)
            .ok_or("종목을 찾지 못했습니다.")?;
        let mut events = Vec::new();
        if let Some((_, ordered_at)) = trader.last_bar {
            let next_open = Some(time - self.bar_seconds);
            if is_halted(&self.halts, &stock, ordered_at, self.bar_seconds, next_open) {
                events.extend(trader.engine.cancel_order(HALTED));
            }
        }
        let bar_events = trader
            .engine
            .step(&bar)
            .map_err(|error| format!("입력 {row}행, 마감 {time}: {error}"))?;
        events.extend(bar_events);
        let number = row - 1;
        trader.last_bar = Some((number, time));
        Ok(BarResult {
            number,
            close_time: time,
            stock,
            events,
            equity: self.calculate_equity(),
        })
    }

    fn create_trader(&self, stock: Option<&str>) -> Trader<'a> {
        let mut engine = Engine::with_account(self.module, Rc::clone(&self.account));
        if let Some(time) = self.settings.trade_from {
            engine.set_trade_from(time);
        }
        if let Some(trace) = &self.settings.trace {
            if stock == Some(trace.stock_code.as_str()) {
                engine.set_trace_times(trace.close_times.clone());
            }
        }
        Trader {
            engine,
            last_bar: None,
        }
    }

    /// 다음 봉이 없어 체결되지 못한 주문을 취소한다. 취소할 것이 없으면 비어 있다.
    pub fn finish(self) -> Vec<BarResult> {
        let mut results = Vec::new();
        for (stock, mut trader) in self.traders {
            let Some((number, close_time)) = trader.last_bar else {
                continue;
            };
            let cancelled = if is_halted(&self.halts, &stock, close_time, self.bar_seconds, None) {
                trader.engine.cancel_order(HALTED)
            } else {
                trader.engine.finish()
            };
            results.extend(cancelled.map(|event| BarResult {
                number,
                close_time,
                stock,
                events: vec![event],
                equity: None,
            }));
        }
        results
    }

    fn calculate_equity(&self) -> Option<i128> {
        let cash = self.account.borrow().cash()?;
        let traders = self.traders.values();
        Some(
            cash + traders
                .map(|trader| trader.engine.market_value())
                .sum::<i128>(),
        )
    }
}

/// 종목 코드를 모르면 정지 기록을 찾거나 종목을 나눌 수 없다. 그대로 두면 틀린 결과가 맞는 것처럼 나온다.
fn check_stock_code(input: &InputBar) -> Result<()> {
    if read_stock_code(&input.bar).is_some_and(|code| !code.trim().is_empty()) {
        return Ok(());
    }
    Err(format!(
        "입력 {}행: stock.ticker가 비어 있어 거래정지나 종목별 보유 주식을 확인할 수 없습니다.",
        input.row
    ))
}

fn is_halted(
    halts: &Halts,
    stock: &Option<String>,
    ordered_at: i64,
    bar_seconds: i64,
    next_open: Option<i64>,
) -> bool {
    stock.as_ref().is_some_and(|stock_code| {
        halts.has_blocked_order(stock_code, ordered_at, bar_seconds, next_open)
    })
}
