//! 전략 하나를 종목마다 돌린다(명세 5.2, 5.9). 파일 재생, 장중 실행, 브라우저가 모두 이것을 쓰므로 규칙이 하나다.
//!
//! 종목의 상태는 둘로 나눈다. `Calculator`는 지표와 이력이고, `Trading`은 보유와 주문이다. 입력 하나를 처리하는 규칙은 `turn`에 있다.

use std::sync::Arc;

use alchemy_module::time::DAY_SECONDS;
use alchemy_module::StrategyKind;

use crate::account::{Account, Costs, Holding, Sales};
use crate::bar::{Bar, Texts};
use crate::calculator::{Calculator, Cell};
use crate::events::{Cause, Event, UnfilledOrder, When};
use crate::halts::Halts;
use crate::orders::{Order, Unfilled};
use crate::plan::Plan;
use crate::turn::{Money, Trading, Turn};

/// 손절을 언제 판단하는지(명세 8.1).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum StopMode {
    /// 봉이 끝날 때 종가로 판단하고 다음 봉의 시가에 판다.
    #[default]
    BarClose,
    /// 시장 체결가로 바로 판단하고 다음 체결가에 판다. 봉이 끝나면 종가로도 한 번 더 본다.
    TradeTick,
    /// 저가가 손절가에 닿았으면 그 봉에서 판 것으로 어림한다. 직접 골랐을 때만 쓴다.
    BarLowEstimate,
}

impl StopMode {
    pub const ALL: [Self; 3] = [Self::BarClose, Self::TradeTick, Self::BarLowEstimate];

    pub fn name(self) -> &'static str {
        match self {
            Self::BarClose => "bar_close",
            Self::TradeTick => "trade_tick",
            Self::BarLowEstimate => "bar_low_estimate",
        }
    }

    pub fn find(name: &str) -> Option<Self> {
        Self::ALL.into_iter().find(|mode| mode.name() == name)
    }
}

/// 체결을 누가 정하는지.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Execution {
    /// 봉으로 체결을 흉내 낸다.
    #[default]
    Simulated,
    /// 주문 의도만 내고 체결은 계좌 쪽이 알려 준다.
    External,
    /// 밖에서 정해 준 보유로 조건만 계산한다. 주문을 내지 않는다.
    Frozen,
}

#[derive(Debug, Clone)]
pub struct TraceRequest {
    pub stock: String,
    /// 마감 시각의 양끝. 둘 다 포함한다.
    pub from: i64,
    pub to: i64,
}

#[derive(Debug, Clone)]
pub struct Settings {
    pub cash: Option<i64>,
    pub costs: Costs,
    /// 이 시각부터 끝난 봉에서만 일반 주문을 낸다.
    pub trade_from: Option<i64>,
    pub trace: Option<TraceRequest>,
    pub stop_mode: StopMode,
    pub execution: Execution,
    /// 거짓이면 선, 표식, 기준선을 내지 않는다. 계산은 그대로 한다.
    pub draws: bool,
    /// 거짓이면 `signal`이 맞은 봉을 내지 않는다.
    pub signals: bool,
    /// 참이면 조건마다 맞은 봉을 센다.
    pub counts_hits: bool,
    /// 하루보다 짧은 봉인지. 장의 첫 봉 규칙은 이런 봉에만 있다.
    pub is_intraday: bool,
}

impl Settings {
    pub fn new(plan: &Plan) -> Self {
        Self {
            cash: None,
            costs: Costs::default(),
            trade_from: None,
            trace: None,
            stop_mode: StopMode::default(),
            execution: Execution::default(),
            draws: true,
            signals: true,
            counts_hits: false,
            is_intraday: plan.bar_seconds() < DAY_SECONDS,
        }
    }
}

/// 시장에서 난 체결 하나.
#[derive(Debug, Clone, Copy)]
pub struct Trade {
    pub time: i64,
    pub price: i64,
    /// 그날의 누적 거래량. 같은 체결이 두 번 왔는지 가린다.
    pub cum_volume: Option<i64>,
}

/// 계좌 쪽이 알려 준 주문의 소식(명세 5.9의 `apply`).
#[derive(Debug, Clone)]
pub enum OrderUpdate {
    Filled {
        shares: i64,
        price: i64,
        fee: i64,
        tax: i64,
    },
    /// 남은 수량이 취소, 만료, 거절됐다.
    Closed { reason: String },
}

/// 입력 하나를 받은 결과.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Handled {
    Done,
    /// 이 입력만 받지 않았다. 상태는 그대로다.
    Rejected(&'static str),
}

/// 입력 하나를 처리한 결과가 담기는 곳. 봉마다 새로 만들지 않고 다시 쓴다.
#[derive(Debug, Clone, Default)]
pub struct View {
    pub cells: Vec<Cell>,
    pub events: Vec<Event>,
}

struct Stock {
    code: Box<str>,
    calculator: Calculator,
    trading: Trading,
    market_value: i128,
    is_traced: bool,
}

pub struct Runner {
    plan: Arc<Plan>,
    settings: Settings,
    halts: Option<Halts>,
    texts: Texts,
    money: Money,
    market_value: i128,
    stocks: Vec<Stock>,
    /// `plan.conditions`마다 맞은 봉의 수.
    hits: Vec<i64>,
    counted_bars: i64,
    /// 지표와 이력이 차지한 메모리.
    bytes: usize,
}

impl Runner {
    pub fn new(plan: Arc<Plan>, settings: Settings, halts: Option<Halts>) -> Self {
        Self {
            texts: plan.texts.clone(),
            money: Money::new(Account::new(settings.cash, settings.costs)),
            market_value: 0,
            stocks: Vec::new(),
            hits: vec![0; plan.conditions.len()],
            counted_bars: 0,
            bytes: 0,
            plan,
            settings,
            halts,
        }
    }

    pub fn plan(&self) -> &Arc<Plan> {
        &self.plan
    }

    pub fn settings(&self) -> &Settings {
        &self.settings
    }

    /// 글자 열을 읽을 때 쓰는 번호표.
    pub fn texts(&mut self) -> &mut Texts {
        &mut self.texts
    }

    /// 종목의 자리를 준다. 처음 보는 종목이면 만든다.
    pub fn stock(&mut self, code: &str) -> usize {
        if let Some(index) = self.find_stock(code) {
            return index;
        }
        let is_traced = self
            .settings
            .trace
            .as_ref()
            .is_some_and(|trace| trace.stock == code);
        self.stocks.push(Stock {
            code: code.into(),
            calculator: Calculator::new(&self.plan),
            trading: Trading::default(),
            market_value: 0,
            is_traced,
        });
        self.stocks.len() - 1
    }

    pub fn find_stock(&self, code: &str) -> Option<usize> {
        self.stocks.iter().position(|stock| &*stock.code == code)
    }

    pub fn code(&self, stock: usize) -> &str {
        &self.stocks[stock].code
    }

    pub fn codes(&self) -> impl Iterator<Item = &str> {
        self.stocks.iter().map(|stock| &*stock.code)
    }

    pub fn trading(&self, stock: usize) -> &Trading {
        &self.stocks[stock].trading
    }

    /// 이 종목의 마지막 봉이 끝난 시각.
    pub fn last_close_time(&self, stock: usize) -> Option<i64> {
        self.stocks[stock]
            .trading
            .last_bar
            .map(|(_, close_time)| close_time)
    }

    /// 밖에서 알려 준 보유로 바꾼다.
    pub fn set_holding(&mut self, stock: usize, holding: Holding) {
        let max_buys = self.plan.module.max_buys;
        self.stocks[stock].trading.set_holding(holding, max_buys);
    }

    pub fn sales(&self) -> &Sales {
        &self.money.sales
    }

    /// 현금과 가진 주식을 더한 금액. 현금을 따지지 않으면 `None`이다.
    pub fn equity(&self) -> Option<i128> {
        // 차트 전략에는 계좌가 없다(명세 4.10). 버전 1만 예전처럼 넣은 현금을 그대로 알린다.
        let module = &self.plan.module;
        if module.kind == StrategyKind::Chart && module.version > 1 {
            return None;
        }
        let cash = self.money.account.cash()?;
        Some(cash + self.market_value)
    }

    /// 센 봉의 수와, `plan.conditions`마다 맞은 수.
    pub fn hits(&self) -> (i64, &[i64]) {
        (self.counted_bars, &self.hits)
    }

    /// 지표와 이력이 차지한 메모리. 봉이 들어온 만큼 커진다.
    pub fn bytes(&self) -> usize {
        self.bytes
    }

    /// 끝난 봉 하나를 처리한다. 오류가 나면 이 실행은 더 쓸 수 없다.
    pub fn push(&mut self, stock: usize, bar: &Bar, view: &mut View) -> Result<(), String> {
        let plan = Arc::clone(&self.plan);
        let Stock {
            code,
            calculator,
            trading,
            is_traced,
            ..
        } = &mut self.stocks[stock];
        let turn = Turn {
            plan: &plan,
            settings: &self.settings,
            halts: self.halts.as_ref(),
            code,
            trading,
            money: &mut self.money,
            view,
        };
        turn.run_bar(calculator, bar, *is_traced)?;
        self.bytes += calculator.advance(&plan, bar, &view.cells);
        if self.settings.counts_hits && self.settings.allows_orders(bar) {
            self.counted_bars += 1;
            for (hits, node) in self.hits.iter_mut().zip(&plan.conditions) {
                *hits += i64::from(view.cells[plan.step(*node)].is_true());
            }
        }
        self.update_market_value(stock);
        Ok(())
    }

    /// 만들어지는 봉을 미리 본다. 상태를 바꾸지 않고, 이 봉이 지금 값으로 끝났을 때의 보유와 주문을 돌려준다.
    pub fn peek(&self, stock: usize, bar: &Bar, view: &mut View) -> Result<Trading, String> {
        let stock = &self.stocks[stock];
        let mut trading = stock.trading.clone();
        let turn = Turn {
            plan: &self.plan,
            settings: &self.settings,
            halts: self.halts.as_ref(),
            code: &stock.code,
            trading: &mut trading,
            money: &mut self.money.clone(),
            view,
        };
        turn.run_bar(&stock.calculator, bar, stock.is_traced)?;
        Ok(trading)
    }

    /// 만들어지는 봉으로 사고팔지 판단한다. `time`은 이 봉을 바꾼 체결의 시각이다.
    /// 사건을 내지 않았으면 상태가 그대로라서, 다시 켤 때 그 입력을 빼고 넣어도 같은 상태가 된다.
    pub fn push_forming(
        &mut self,
        stock: usize,
        bar: &Bar,
        time: i64,
        view: &mut View,
    ) -> Result<Handled, String> {
        view.events.clear();
        if self.settings.execution != Execution::External {
            return Ok(Handled::Rejected(
                "만들어지는 봉으로 사고파는 것은 체결을 밖에서 알려 줄 때만 됩니다.",
            ));
        }
        if !(bar.open_time..bar.close_time).contains(&time) {
            return Ok(Handled::Rejected("체결의 시각이 이 봉 안에 있지 않습니다."));
        }
        let last_close_time = self.last_close_time(stock);
        if last_close_time.is_none_or(|last| bar.close_time <= last) {
            return Ok(Handled::Rejected(
                "이미 끝난 봉이거나, 끝난 봉을 아직 하나도 받지 않은 종목입니다.",
            ));
        }
        let plan = Arc::clone(&self.plan);
        let Stock {
            code,
            calculator,
            trading,
            ..
        } = &mut self.stocks[stock];
        let turn = Turn {
            plan: &plan,
            settings: &self.settings,
            halts: self.halts.as_ref(),
            code,
            trading,
            money: &mut self.money,
            view,
        };
        turn.run_forming(calculator, bar, time)?;
        Ok(Handled::Done)
    }

    /// 봉이 끝나기 전에 난 시장 체결. 손절과, 체결가로 흉내 내는 체결에만 쓴다(명세 8장).
    pub fn push_trade(&mut self, stock: usize, trade: &Trade, view: &mut View) -> Handled {
        view.events.clear();
        if self.settings.stop_mode != StopMode::TradeTick {
            return Handled::Rejected("체결가로 손절하는 방법을 고르지 않아 쓰지 않은 체결입니다.");
        }
        let plan = Arc::clone(&self.plan);
        let turn = self.turn(&plan, stock, view);
        let handled = turn.run_trade(trade);
        self.update_market_value(stock);
        handled
    }

    /// 계좌 쪽이 알려 준 주문의 소식을 반영한다.
    pub fn apply(
        &mut self,
        order_id: i64,
        update: &OrderUpdate,
        time: i64,
        view: &mut View,
    ) -> Handled {
        view.events.clear();
        let Some(stock) = self.find_order(order_id) else {
            return Handled::Rejected("기다리는 주문 가운데 이 번호가 없습니다.");
        };
        let plan = Arc::clone(&self.plan);
        let turn = self.turn(&plan, stock, view);
        let handled = turn.apply(order_id, update, time);
        self.update_market_value(stock);
        handled
    }

    /// 이 번호의 주문이 끝나지 않고 남아 있는 종목.
    pub fn find_order(&self, order_id: i64) -> Option<usize> {
        let has_order = |order: &Option<Order>| order.as_ref().is_some_and(|it| it.id == order_id);
        self.stocks.iter().position(|stock| {
            has_order(&stock.trading.waiting) || has_order(&stock.trading.closing)
        })
    }

    /// 입력이 끝났다. 기다리던 주문을 까닭과 함께 끝낸다. 가진 주식을 억지로 팔지 않는다.
    pub fn finish(&mut self) -> Vec<(usize, Event)> {
        if self.settings.execution != Execution::Simulated {
            return Vec::new();
        }
        let mut turns = (0..self.stocks.len()).collect::<Vec<_>>();
        turns.sort_by(|a, b| self.stocks[*a].code.cmp(&self.stocks[*b].code));
        turns
            .into_iter()
            .filter_map(|index| {
                let stock = &mut self.stocks[index];
                let order = stock.trading.waiting.take()?;
                let (last_open, last_close) = stock.trading.last_bar?;
                let is_halted = self.halts.as_ref().is_some_and(|halts| {
                    halts.blocks_order(&stock.code, last_open, last_close, None)
                });
                let cause = match is_halted {
                    true => Unfilled::Halted,
                    // 다음 봉이 있었어도 체결될 수 없던 주문이다.
                    false if order.is_expired(last_close) => Unfilled::Expired,
                    false => Unfilled::EndOfData,
                };
                let event = Event::Unfilled(Box::new(UnfilledOrder {
                    order,
                    cause: Cause::Known(cause),
                    when: When::Bar(last_close),
                    near: None,
                }));
                Some((index, event))
            })
            .collect()
    }

    fn turn<'r>(&'r mut self, plan: &'r Plan, stock: usize, view: &'r mut View) -> Turn<'r> {
        let stock = &mut self.stocks[stock];
        Turn {
            plan,
            settings: &self.settings,
            halts: self.halts.as_ref(),
            code: &stock.code,
            trading: &mut stock.trading,
            money: &mut self.money,
            view,
        }
    }

    fn update_market_value(&mut self, stock: usize) {
        let stock = &mut self.stocks[stock];
        let value = stock.trading.holding.market_value(stock.trading.last_close);
        self.market_value += value - stock.market_value;
        stock.market_value = value;
    }
}

impl Settings {
    pub fn allows_orders(&self, bar: &Bar) -> bool {
        self.trade_from.is_none_or(|from| bar.close_time >= from)
    }
}
