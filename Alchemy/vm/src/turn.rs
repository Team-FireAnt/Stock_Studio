//! 종목 하나에 입력 하나를 처리한다. 봉 하나의 순서(명세 5.2), 주문과 체결(5.6), 손절(8장)이 모두 여기에 있다.
//!
//! `Turn`은 지표를 읽기만 하고 `Trading`과 `Money`만 바꾼다. 그래서 만들어지는 봉은 둘을 복사해 몇 번이고 다시 볼 수 있다.

use alchemy_module::fixed::{round_div, MathError, SCALE};
use alchemy_module::time::kst_day;
use alchemy_module::{Class, Output, Quantity, Side, StrategyKind};

use crate::account::{Account, Holding, Sales};
use crate::bar::{Bar, Column};
use crate::calculator::{Calculator, Cell};
use crate::events::{Cause, Event, Fill, Trace, UnfilledOrder, When};
use crate::halts::Halts;
use crate::orders::{
    check_limit_price, find_expiry, Condition, ConditionSource, LimitTerms, Meeting, Order, Reason,
    Session, Trigger, Unfilled,
};
use crate::plan::Plan;
use crate::runner::{Execution, Handled, OrderUpdate, Settings, StopMode, Trade, View};

/// 종목 하나의 보유와 주문.
#[derive(Debug, Clone, Default)]
pub struct Trading {
    pub holding: Holding,
    /// 지금 가진 것을 몇 번에 나눠 샀는지. 모두 팔면 0이다.
    buys: u32,
    /// 체결을 기다리는 주문. 종목마다 하나뿐이다(명세 5.6).
    pub waiting: Option<Order>,
    /// 손절하려고 거둬 달라고 한 주문. 거뒀다는 답이 오기 전에는 더 체결될 수 있다.
    pub(crate) closing: Option<Order>,
    /// 밖에서 체결하는 실행에서 끝나지 않은 손절. 가격이 회복돼도 지우지 않는다(명세 8.4).
    /// 가진 것을 모두 팔고 거두던 주문도 끝나야 지운다. 그 주문이 늦게 체결되면 그것까지 팔아야 한다.
    unfinished_stop: Option<StopPlan>,
    session: Option<Session>,
    pub(crate) last_close: Option<i64>,
    /// 지금까지 들어온 봉, 시장 체결, 주문 소식의 시각 가운데 가장 늦은 것.
    /// 체결 통지는 늦게 올 수 있어서, 통지에 적힌 체결 시각은 이보다 앞설 수 있다.
    latest_time: i64,
    /// 마지막 봉의 시작과 끝.
    pub(crate) last_bar: Option<(i64, i64)>,
    /// 봉이 끝나기 전에 손절한 시각. 그 시각이 든 봉이 끝날 때까지 다시 사지 않는다.
    stopped_at: Option<i64>,
    /// 손절 주문이 거절된 시각. 그 뒤에 끝나는 봉에서 다시 낸다.
    stop_refused_at: Option<i64>,
    /// 봉이 끝나기 전에 이미 사거나 팔기로 한 봉.
    decided: Decided,
    trades: TradeOrder,
}

/// 어디까지의 시장 체결을 처리했는지.
#[derive(Debug, Clone, Copy, Default)]
struct TradeOrder {
    day: i64,
    time: i64,
    cum_volume: Option<i64>,
    /// 지금 만들어지는 봉에 든 체결의 수.
    in_bar: u32,
}

/// 산 봉과 판 봉이 끝나는 시각. 체결마다 판단해도 한 봉에서는 한 번 사고 한 번 판다.
#[derive(Debug, Clone, Copy, Default)]
struct Decided {
    buy: Option<i64>,
    sell: Option<i64>,
}

#[derive(Debug, Clone)]
struct StopPlan {
    trigger: Option<Trigger>,
    since: i64,
    signal_price: Option<i64>,
    condition: Condition,
}

/// 여러 종목이 함께 쓰는 것.
#[derive(Debug, Clone)]
pub(crate) struct Money {
    pub account: Account,
    pub sales: Sales,
    order_count: i64,
}

impl Trading {
    fn see(&mut self, time: i64) {
        self.latest_time = self.latest_time.max(time);
    }

    /// 지금 내는 주문의 때. 늦게 온 소식에 답하더라도 이미 지난 시각으로 되돌아가지 않는다.
    fn order_moment(&self, when: When) -> When {
        match when.time() < self.latest_time {
            true => When::Moment(self.latest_time),
            false => when,
        }
    }

    /// 밖에서 알려 준 보유로 바꾼다.
    pub(crate) fn set_holding(&mut self, holding: Holding, max_buys: u32) {
        self.buys = match (holding.shares, self.buys) {
            (0, _) => 0,
            // 몇 번에 나눠 샀는지 모른다. 정한 횟수보다 많이 살 수 있으므로 더 사지 않는다.
            (_, 0) => max_buys,
            (_, known) => known,
        };
        self.holding = holding;
        if self.holding.shares == 0 && self.closing.is_none() {
            self.unfinished_stop = None;
        }
    }
}

impl Money {
    pub fn new(account: Account) -> Self {
        Self {
            account,
            sales: Sales::default(),
            order_count: 0,
        }
    }
}

/// 종목 하나에 입력 하나를 처리하는 동안 쓰는 것.
pub(crate) struct Turn<'r> {
    pub plan: &'r Plan,
    pub settings: &'r Settings,
    pub halts: Option<&'r Halts>,
    pub code: &'r str,
    pub trading: &'r mut Trading,
    pub money: &'r mut Money,
    pub view: &'r mut View,
}

impl Turn<'_> {
    /// 명세 5.2의 순서대로 봉 하나를 처리한다.
    pub fn run_bar(
        mut self,
        calculator: &Calculator,
        bar: &Bar,
        is_traced: bool,
    ) -> Result<(), String> {
        self.view.events.clear();
        self.trading.see(bar.close_time);
        let is_first_bar = self.trading.last_bar.is_none();
        let is_session_start = self.enter_session(bar);
        let is_trading = self.is_trading();
        let is_simulated = is_trading && self.settings.execution == Execution::Simulated;
        // 거래를 시작하기 전의 봉은 지표를 준비할 뿐이다. 계좌에 이미 있던 보유도 그 봉으로 손절하지 않는다.
        let is_open = is_trading && self.settings.allows_orders(bar);
        let mut may_order = is_open;
        if is_simulated {
            let was_filled_at_open = self.settle_waiting(bar, is_session_start);
            if self.settings.stop_mode == StopMode::BarLowEstimate
                && was_filled_at_open
                && self.stop_at_low(bar)
            {
                may_order = false;
            }
        }
        self.trading.last_close = bar.get(Column::Close).or(self.trading.last_close);
        calculator
            .evaluate(self.plan, bar, &self.trading.holding, &mut self.view.cells)
            .map_err(|(step, error)| self.describe(step, error))?;
        if is_open {
            may_order &= !self.has_just_stopped(bar);
            may_order &= !self.stop_at_close(bar)?;
        }
        let plan = self.plan;
        for (index, output) in plan.module.outputs.iter().enumerate() {
            self.run_output(index, output, bar, is_first_bar, may_order)?;
        }
        if is_trading {
            self.cancel_first_buy(bar, is_session_start);
        }
        if is_traced {
            self.trace(bar);
        }
        self.trading.last_bar = Some((bar.open_time, bar.close_time));
        self.trading.trades.in_bar = 0;
        Ok(())
    }

    /// 만들어지는 봉으로 일반 주문을 판단한다. `time`은 이 봉을 바꾼 체결의 시각이다.
    /// 지표와 이력에는 넣지 않는다. 사건을 내지 않았으면 상태도 그대로다.
    pub fn run_forming(
        mut self,
        calculator: &Calculator,
        bar: &Bar,
        time: i64,
    ) -> Result<(), String> {
        self.view.events.clear();
        let is_early = self.settings.trade_from.is_some_and(|from| time < from);
        if is_early || self.trading.stopped_at.is_some() {
            return Ok(());
        }
        calculator
            .evaluate(self.plan, bar, &self.trading.holding, &mut self.view.cells)
            .map_err(|(step, error)| self.describe(step, error))?;
        let close = bar.get(Column::Close);
        // 손절할 가격이면 일반 주문을 내지 않는다. 손절은 체결을 따로 받아 판단한다.
        if self.reaches_stop(close)? {
            return Ok(());
        }
        let is_session_start =
            self.settings.is_intraday && self.trading.session != Some(Session::at(bar.open_time));
        let plan = self.plan;
        for output in &plan.module.outputs {
            let Output::Order(order) = output else {
                continue;
            };
            // 쉬는 동안 벌어진 가격만 보고 사지 않는다.
            if is_session_start && order.side == Side::Buy {
                continue;
            }
            self.place(order, bar, When::Moment(time), close)?;
        }
        Ok(())
    }

    fn is_trading(&self) -> bool {
        self.plan.module.kind == StrategyKind::Trade && self.settings.execution != Execution::Frozen
    }

    /// 봉이 속한 장으로 옮기고, 이 봉이 그 장의 첫 봉인지 돌려준다.
    fn enter_session(&mut self, bar: &Bar) -> bool {
        // 하루에 봉이 하나뿐이면 모든 봉이 첫 봉이라 한 번도 살 수 없다.
        if !self.settings.is_intraday {
            return false;
        }
        let session = Session::at(bar.open_time);
        self.trading.session.replace(session) != Some(session)
    }

    /// 앞의 봉에서 낸 주문을 이 봉으로 체결한다. 이 봉 안에서 저가를 손절에 써도 되면 참이다.
    fn settle_waiting(&mut self, bar: &Bar, is_session_start: bool) -> bool {
        // 봉 안에서 체결가를 받았으면 체결은 그때 이미 가렸다. 봉의 시가는 그보다 앞선 가격이다.
        let has_trades = self.trading.trades.in_bar > 0;
        let Some(order) = self.trading.waiting.take() else {
            return true;
        };
        let when = When::Bar(bar.close_time);
        if self.is_halted(bar) {
            self.give_up(order, Unfilled::Halted, when);
            return true;
        }
        let meeting = match has_trades {
            true => Meeting::Wait,
            false => order.meet(bar, is_session_start),
        };
        match meeting {
            Meeting::Fill(price) => {
                self.fill(order, price, when);
                // 체결가로 흉내 내기로 했는데 이 봉에는 체결이 오지 않았다. 다른 방법을 썼다고 적는다.
                if self.settings.stop_mode == StopMode::TradeTick {
                    self.mark_estimated();
                }
                // 지정가에 샀으면 저가가 산 때보다 앞인지 뒤인지 알 수 없다.
                bar.get(Column::Open) == Some(price)
            }
            Meeting::Wait if order.is_expired(bar.close_time) => {
                self.give_up(order, Unfilled::Expired, when);
                true
            }
            Meeting::Wait => {
                self.trading.waiting = Some(order);
                true
            }
            Meeting::Cancel(cause) => {
                self.give_up(order, cause, when);
                true
            }
        }
    }

    fn is_halted(&self, bar: &Bar) -> bool {
        let (Some(halts), Some((last_open, last_close))) = (self.halts, self.trading.last_bar)
        else {
            return false;
        };
        halts.blocks_order(self.code, last_open, last_close, Some(bar.open_time))
    }

    /// 주문 전부를 `price`에 체결한다. 산 돈이 모자라면 일부만 사지 않고 취소한다.
    fn fill(&mut self, mut order: Order, price: i64, when: When) {
        let holding = &mut self.trading.holding;
        let (shares, fee, tax, profit) = match order.side {
            Side::Buy => {
                let shares = order.shares;
                let amount = i128::from(price) * i128::from(shares);
                let Some(fee) = self.money.account.pay(amount) else {
                    self.give_up(order, Unfilled::NoCash, when);
                    return;
                };
                holding.buy(shares, price, fee);
                self.trading.buys += 1;
                (shares, fee, 0, None)
            }
            Side::Sell => {
                let shares = order.shares.min(holding.shares);
                let amount = i128::from(price) * i128::from(shares);
                let (fee, tax) = self.money.account.receive(amount);
                let profit = holding.sell(shares, price, fee + tax);
                let is_closed = holding.shares == 0;
                if is_closed {
                    self.trading.buys = 0;
                }
                self.money.sales.add(amount - fee - tax, profit, is_closed);
                (shares, fee, tax, Some(profit))
            }
        };
        order.filled = shares;
        self.view.events.push(Event::Fill(Box::new(Fill {
            order,
            shares,
            price,
            fee,
            tax,
            profit,
            when,
            is_estimated: false,
        })));
    }

    fn give_up(&mut self, order: Order, cause: Unfilled, when: When) {
        self.view
            .events
            .push(Event::Unfilled(Box::new(UnfilledOrder {
                order,
                cause: Cause::Known(cause),
                when,
                near: None,
            })));
    }

    // -----------------------------------------------------------------------
    // 손절
    // -----------------------------------------------------------------------

    /// 저가가 손절가에 닿았으면 이 봉에서 판 것으로 어림한다(명세 8.1의 `bar_low_estimate`).
    fn stop_at_low(&mut self, bar: &Bar) -> bool {
        let (Some(stop_loss), Some(entry)) =
            (self.plan.module.stop_loss, self.trading.holding.entry_price)
        else {
            return false;
        };
        let (Some(open), Some(low)) = (bar.get(Column::Open), bar.get(Column::Low)) else {
            return false;
        };
        let kept = i128::from(SCALE - stop_loss);
        let Ok(stop_price) = round_div(i128::from(entry) * kept, i128::from(SCALE)) else {
            return false;
        };
        if low > stop_price {
            return false;
        }
        if let Some(order) = self.trading.waiting.take() {
            self.give_up(order, Unfilled::Stopped, When::Bar(bar.close_time));
        }
        let condition = self.stop_condition(Some(low));
        let order = self.create_order(
            Side::Sell,
            self.trading.holding.shares,
            Reason::StopLoss,
            bar.close_time,
            Some(stop_price),
            vec![condition],
        );
        self.fill(order, open.min(stop_price), When::Bar(bar.close_time));
        self.mark_estimated();
        true
    }

    fn mark_estimated(&mut self) {
        if let Some(Event::Fill(fill)) = self.view.events.last_mut() {
            fill.is_estimated = true;
        }
    }

    /// 봉이 끝나기 전에 손절했으면 그 봉이 끝날 때까지 다시 사지 않는다(명세 8.2).
    /// 다음 봉에 든 체결이 이 봉보다 먼저 왔으면 다음 봉이 끝날 때까지 이어진다.
    fn has_just_stopped(&mut self, bar: &Bar) -> bool {
        let Some(stopped_at) = self.trading.stopped_at else {
            return false;
        };
        if stopped_at < bar.close_time {
            self.trading.stopped_at = None;
        }
        true
    }

    /// 종가로 손절을 판단한다. 손절해야 하면 참이고, 이 봉에서는 일반 주문을 내지 않는다.
    fn stop_at_close(&mut self, bar: &Bar) -> Result<bool, String> {
        if self.trading.unfinished_stop.is_some() {
            // 거절되기 전에 끝난 봉이 늦게 왔다. 이미 지난 봉으로 다시 내지 않는다.
            // 봉이 끝난 바로 그 시각의 거절도 다음 봉에 든다.
            let is_late = self.trading.stop_refused_at >= Some(bar.close_time);
            if is_late {
                return Ok(true);
            }
            self.trading.stop_refused_at = None;
            self.continue_stop(When::Bar(bar.close_time));
            return Ok(true);
        }
        self.trading.stop_refused_at = None;
        let close = bar.get(Column::Close);
        if !self.reaches_stop(close)? {
            return Ok(false);
        }
        self.begin_stop(StopPlan {
            trigger: None,
            since: bar.close_time,
            signal_price: self.trading.last_close,
            condition: self.stop_condition(close),
        });
        Ok(true)
    }

    fn reaches_stop(&self, price: Option<i64>) -> Result<bool, String> {
        let Some(stop_loss) = self.plan.module.stop_loss else {
            return Ok(false);
        };
        match self.trading.holding.return_ratio(price) {
            Cell::Known(ratio) => Ok(ratio <= -stop_loss),
            Cell::Failed(error) => Err(error.to_string()),
            _ => Ok(false),
        }
    }

    fn stop_condition(&self, price: Option<i64>) -> Condition {
        let stop_loss = self.plan.module.stop_loss.unwrap_or_default();
        Condition {
            source: ConditionSource::StopLoss,
            left: self.trading.holding.return_ratio(price).known(),
            right: Some(-stop_loss),
            passed: Some(true),
        }
    }

    /// 가진 것을 모두 판다. 기다리던 일반 주문이 있으면 그것부터 거둔다. 이미 손절하는 중이면 다시 내지 않는다.
    fn begin_stop(&mut self, mut plan: StopPlan) {
        let when = plan.when();
        let waiting = self.trading.waiting.take();
        if self.settings.execution == Execution::External {
            if let Some(order) = waiting {
                self.view
                    .events
                    .push(Event::CancelRequest(Box::new(order.clone())));
                self.trading.closing = Some(order);
            }
            // 늦게 온 봉으로 손절해도 거둬 달라고 한 지금부터 한 봉을 기다린다.
            plan.since = self.trading.order_moment(when).time();
            self.trading.unfinished_stop = Some(plan);
            self.continue_stop(when);
            return;
        }
        match waiting {
            Some(order) if order.reason == Reason::StopLoss => {
                self.trading.waiting = Some(order);
                return;
            }
            Some(order) => {
                self.give_up(order, Unfilled::Stopped, when);
            }
            None => {}
        }
        self.order_stop(&plan, when);
    }

    /// 끝나지 않은 손절을 이어서 한다. 지금 가격은 보지 않는다.
    fn continue_stop(&mut self, when: When) {
        // 매도가 진행 중이면 겹쳐 내지 않는다. 거절됐으면 봉이 끝날 때 다시 낸다.
        if self.trading.waiting.is_some() || self.trading.stop_refused_at.is_some() {
            return;
        }
        let Some(plan) = self.trading.unfinished_stop.take() else {
            return;
        };
        let when = self.trading.order_moment(when);
        let is_closing = self.trading.closing.is_some();
        // 거뒀다는 답은 한 봉 길이까지만 기다린다.
        let is_due = !is_closing || when.time() - plan.since >= self.plan.bar_seconds();
        if is_due {
            self.order_stop(&plan, when);
        }
        if is_closing || self.trading.holding.shares > 0 {
            self.trading.unfinished_stop = Some(plan);
        }
    }

    fn order_stop(&mut self, plan: &StopPlan, when: When) {
        // 거두던 매도가 아직 살아 있을 수 있다. 그 주문이 팔 수량까지 내면 가진 것보다 많이 판다.
        let already_selling = match &self.trading.closing {
            Some(order) if order.side == Side::Sell => order.remaining(),
            _ => 0,
        };
        let shares = self.trading.holding.shares - already_selling;
        if shares < 1 {
            return;
        }
        // 봉이 끝나기 전에 팔면 그 봉에서는 다시 사지 않는다.
        if let When::Moment(time) = when {
            self.trading.stopped_at = Some(time);
        }
        let mut order = self.create_order(
            Side::Sell,
            shares,
            Reason::StopLoss,
            when.time(),
            plan.signal_price,
            vec![plan.condition],
        );
        order.trigger = plan.trigger;
        self.submit(order);
    }

    // -----------------------------------------------------------------------
    // 출력과 일반 주문
    // -----------------------------------------------------------------------

    fn run_output(
        &mut self,
        index: usize,
        output: &Output,
        bar: &Bar,
        is_first_bar: bool,
        may_order: bool,
    ) -> Result<(), String> {
        let event = match output {
            Output::Signal { test, .. } if self.cell(*test).is_true() => {
                if self.settings.signals {
                    self.view.events.push(Event::Signal { output: index });
                }
                return Ok(());
            }
            Output::Plot { node, .. } => Event::Plot {
                output: index,
                value: self.cell(*node).known(),
            },
            Output::Marker { test, price, .. } if self.cell(*test).is_true() => Event::Marker {
                output: index,
                price: match price {
                    Some(node) => self.read(*node)?,
                    None => None,
                },
            },
            Output::Hline { node, .. } if is_first_bar => Event::Hline {
                output: index,
                value: self.cell(*node).known(),
            },
            Output::Order(order) if may_order => {
                let when = When::Bar(bar.close_time);
                return self.place(order, bar, when, self.trading.last_close);
            }
            _ => return Ok(()),
        };
        if self.settings.draws {
            self.view.events.push(event);
        }
        Ok(())
    }

    /// 조건이 맞으면 주문을 낸다. `when`은 판단한 때이고 `signal_price`는 그때의 가격이다.
    fn place(
        &mut self,
        order: &alchemy_module::Order,
        bar: &Bar,
        when: When,
        signal_price: Option<i64>,
    ) -> Result<(), String> {
        let has_decided = self.trading.decided.at(order.side) == Some(bar.close_time);
        if has_decided || self.read(order.test)? != Some(1) {
            return Ok(());
        }
        let shares = match order.quantity {
            Quantity::Fixed(shares) => shares,
            // 주 수는 정수다. 소수 아래는 버린다.
            Quantity::Node(node) => self.read(node)?.map_or(0, |value| value / SCALE),
        };
        let held = self.trading.holding.shares;
        let is_busy = self.trading.waiting.is_some()
            || self.trading.closing.is_some()
            || self.trading.unfinished_stop.is_some();
        let (is_possible, shares) = match order.side {
            Side::Buy => (
                held == 0 || self.trading.buys < self.plan.module.max_buys,
                shares,
            ),
            Side::Sell => (held > 0, shares.min(held)),
        };
        if shares < 1 || !is_possible || is_busy {
            return Ok(());
        }
        let conditions = self
            .plan
            .module
            .split_conditions(order.test)
            .into_iter()
            .map(|node| self.explain(node))
            .collect();
        let price = match order.limit {
            Some(limit) => match self.read(limit.price)? {
                Some(price) => Some((price, limit.minutes)),
                // 가격을 모르면 지정가를 낼 수 없다.
                None => return Ok(()),
            },
            None => None,
        };
        if matches!(when, When::Moment(_)) {
            *self.trading.decided.slot(order.side) = Some(bar.close_time);
        }
        let ordered_at = when.time();
        let mut order = self.create_order(
            order.side,
            shares,
            Reason::Strategy,
            ordered_at,
            signal_price,
            conditions,
        );
        if let Some((price, minutes)) = price {
            order.limit = Some(LimitTerms {
                price,
                expires_at: find_expiry(ordered_at, minutes),
            });
            if let Err(near) = check_limit_price(price) {
                self.view
                    .events
                    .push(Event::Unfilled(Box::new(UnfilledOrder {
                        order,
                        cause: Cause::Known(Unfilled::InvalidPrice),
                        when,
                        near: Some(near),
                    })));
                return Ok(());
            }
        }
        self.submit(order);
        Ok(())
    }

    fn create_order(
        &mut self,
        side: Side,
        shares: i64,
        reason: Reason,
        ordered_at: i64,
        signal_price: Option<i64>,
        conditions: Vec<Condition>,
    ) -> Order {
        self.money.order_count += 1;
        Order {
            id: self.money.order_count,
            side,
            shares,
            filled: 0,
            reason,
            limit: None,
            trigger: None,
            ordered_at,
            signal_price,
            conditions,
        }
    }

    fn submit(&mut self, order: Order) {
        self.view
            .events
            .push(Event::Intent(Box::new(order.clone())));
        self.trading.waiting = Some(order);
    }

    /// 장의 첫 봉에서 새로 낸 매수를 그 봉에서 취소한다. 쉬는 동안 벌어진 가격만 보고 사지 않는다.
    fn cancel_first_buy(&mut self, bar: &Bar, is_session_start: bool) {
        // 장중 실행에서는 주문이 바로 나간다. 지금부터 새 장이면 그 장의 첫 봉에 사게 되므로 내지 않는다.
        let starts_next_session = self.settings.execution == Execution::External
            && self.settings.is_intraday
            && Session::at(bar.close_time) != Session::at(bar.open_time);
        if !is_session_start && !starts_next_session {
            return;
        }
        let is_new_buy = self
            .trading
            .waiting
            .as_ref()
            .is_some_and(|order| order.side == Side::Buy && order.ordered_at == bar.close_time);
        if !is_new_buy {
            return;
        }
        if let Some(order) = self.trading.waiting.take() {
            if self.settings.execution == Execution::External {
                // 내지 않을 주문의 의도는 계좌에 보이지 않는다.
                self.view
                    .events
                    .retain(|event| !matches!(event, Event::Intent(it) if it.id == order.id));
            }
            self.give_up(order, Unfilled::FirstBar, When::Bar(bar.close_time));
        }
    }

    fn trace(&mut self, bar: &Bar) {
        let is_in_range = self
            .settings
            .trace
            .as_ref()
            .is_some_and(|trace| (trace.from..=trace.to).contains(&bar.close_time));
        if !is_in_range {
            return;
        }
        let holding = &self.trading.holding;
        let trace = Trace {
            conditions: self
                .plan
                .conditions
                .iter()
                .map(|node| self.explain(*node))
                .collect(),
            shares: holding.shares,
            entry_price: holding.entry_price,
            return_ratio: holding.return_ratio(bar.get(Column::Close)).known(),
        };
        self.view.events.push(Event::Trace(Box::new(trace)));
    }

    // -----------------------------------------------------------------------
    // 값 읽기
    // -----------------------------------------------------------------------

    fn cell(&self, node: usize) -> Cell {
        self.view.cells[self.plan.step(node)]
    }

    /// 꼭 필요한 값. 계산하지 못했으면 실행을 멈춘다.
    fn read(&self, node: usize) -> Result<Option<i64>, String> {
        match self.cell(node) {
            Cell::Failed(error) => Err(self.describe(self.plan.step(node), error)),
            cell => Ok(cell.known()),
        }
    }

    fn explain(&self, node: usize) -> Condition {
        explain_condition(self.plan, &self.view.cells, node)
    }

    fn describe(&self, step: usize, error: MathError) -> String {
        match self.plan.find_text(step) {
            Some(text) => format!("{text}: {error}"),
            None => error.to_string(),
        }
    }

    // -----------------------------------------------------------------------
    // 봉 사이에 오는 것
    // -----------------------------------------------------------------------

    pub fn run_trade(mut self, trade: &Trade) -> Handled {
        if !self.is_trading() {
            return Handled::Rejected("차트 전략은 체결가로 손절하지 않습니다.");
        }
        if !self.trading.trades.accept(trade) {
            return Handled::Rejected("이미 처리했거나 더 앞선 체결입니다.");
        }
        self.trading.see(trade.time);
        let is_simulated = self.settings.execution == Execution::Simulated;
        if is_simulated && self.fill_with_trade(trade) {
            // 산 뒤에 오는 체결부터 손절을 판단한다.
            return Handled::Done;
        }
        self.stop_with_trade(trade);
        Handled::Done
    }

    /// 기다리던 주문을 이 체결로 끝냈으면 참이다.
    fn fill_with_trade(&mut self, trade: &Trade) -> bool {
        // 늦게 온 체결은 주문을 내기 전에 난 것일 수 있다. 그 가격에는 체결될 수 없었다.
        let Some(order) = self
            .trading
            .waiting
            .take_if(|order| order.ordered_at <= trade.time)
        else {
            return false;
        };
        let when = When::Moment(trade.time);
        // 앞의 장에서 낸 매수는 새 장의 첫 가격에 사지 않는다.
        let is_new_session =
            self.settings.is_intraday && self.trading.session != Some(Session::at(trade.time));
        if is_new_session && order.side == Side::Buy {
            self.give_up(order, Unfilled::FirstBar, when);
            return true;
        }
        let is_first_trade = self.trading.trades.in_bar == 1;
        match order.meet_trade(trade.price, trade.time, is_first_trade) {
            Meeting::Fill(price) => self.fill(order, price, when),
            Meeting::Cancel(cause) => self.give_up(order, cause, when),
            Meeting::Wait => {
                self.trading.waiting = Some(order);
                return false;
            }
        }
        true
    }

    fn stop_with_trade(&mut self, trade: &Trade) {
        if self.trading.unfinished_stop.is_some() {
            self.continue_stop(When::Moment(trade.time));
            return;
        }
        let (Some(stop_loss), Some(entry)) =
            (self.plan.module.stop_loss, self.trading.holding.entry_price)
        else {
            return;
        };
        let is_reached = i128::from(trade.price) * i128::from(SCALE)
            <= i128::from(entry) * i128::from(SCALE - stop_loss);
        // 거절된 손절을 체결마다 다시 내지 않는다. 봉이 끝날 때 한 번 더 판단한다.
        if !is_reached || self.trading.stop_refused_at.is_some() {
            return;
        }
        self.trading.stopped_at = Some(trade.time);
        self.begin_stop(StopPlan {
            trigger: Some(Trigger {
                time: trade.time,
                price: trade.price,
                cum_volume: trade.cum_volume,
            }),
            since: trade.time,
            signal_price: Some(trade.price),
            condition: self.stop_condition(Some(trade.price)),
        });
    }

    pub fn apply(mut self, order_id: i64, update: &OrderUpdate, time: i64) -> Handled {
        let is_waiting = self
            .trading
            .waiting
            .as_ref()
            .is_some_and(|order| order.id == order_id);
        let slot = match is_waiting {
            true => &mut self.trading.waiting,
            false => &mut self.trading.closing,
        };
        let Some(mut order) = slot.take() else {
            return Handled::Rejected("기다리는 주문 가운데 이 번호가 없습니다.");
        };
        match update {
            OrderUpdate::Filled {
                shares,
                price,
                fee,
                tax,
            } => {
                let holding = &mut self.trading.holding;
                let most = match order.side {
                    Side::Buy => order.remaining(),
                    Side::Sell => order.remaining().min(holding.shares),
                };
                if !(1..=most).contains(shares) {
                    *slot = Some(order);
                    return Handled::Rejected("남은 수량보다 많이 체결됐다고 왔습니다.");
                }
                let (fee, tax) = (i128::from(*fee), i128::from(*tax));
                let profit = match order.side {
                    Side::Buy => {
                        // 한 주문이 나뉘어 체결돼도 한 번 산 것이다.
                        if order.filled == 0 || holding.shares == 0 {
                            self.trading.buys += 1;
                        }
                        holding.buy(*shares, *price, fee);
                        None
                    }
                    Side::Sell => {
                        let profit = holding.sell(*shares, *price, fee + tax);
                        let income = i128::from(*price) * i128::from(*shares) - fee - tax;
                        let is_closed = holding.shares == 0;
                        if is_closed {
                            self.trading.buys = 0;
                        }
                        self.money.sales.add(income, profit, is_closed);
                        Some(profit)
                    }
                };
                order.filled += shares;
                self.view.events.push(Event::Fill(Box::new(Fill {
                    order: order.clone(),
                    shares: *shares,
                    price: *price,
                    fee,
                    tax,
                    profit,
                    when: When::Moment(time),
                    is_estimated: false,
                })));
                if order.remaining() > 0 {
                    *slot = Some(order);
                }
            }
            OrderUpdate::Closed { reason } => {
                // 일부라도 팔렸으면 남은 것을 바로 다시 낸다. 하나도 안 팔렸으면 거절을 되풀이하지 않게 기다린다.
                if order.reason == Reason::StopLoss && order.filled == 0 {
                    self.trading.stop_refused_at = Some(time);
                }
                self.view
                    .events
                    .push(Event::Unfilled(Box::new(UnfilledOrder {
                        order,
                        cause: Cause::Told(reason.clone()),
                        when: When::Moment(time),
                        near: None,
                    })));
            }
        }
        self.trading.see(time);
        // 거두던 주문이나 앞선 매도가 끝났으면 지금 가진 수량을 판다.
        self.continue_stop(When::Moment(time));
        Handled::Done
    }
}

impl Decided {
    fn at(&self, side: Side) -> Option<i64> {
        match side {
            Side::Buy => self.buy,
            Side::Sell => self.sell,
        }
    }

    fn slot(&mut self, side: Side) -> &mut Option<i64> {
        match side {
            Side::Buy => &mut self.buy,
            Side::Sell => &mut self.sell,
        }
    }
}

impl StopPlan {
    fn when(&self) -> When {
        match self.trigger {
            Some(trigger) => When::Moment(trigger.time),
            None => When::Bar(self.since),
        }
    }
}

impl TradeOrder {
    /// 새 체결이면 받는다. 누적 거래량이 늘지 않았으면 다시 온 것이다.
    fn accept(&mut self, trade: &Trade) -> bool {
        let day = kst_day(trade.time);
        let is_same_day = day == self.day;
        let is_known = match (self.cum_volume, trade.cum_volume) {
            (Some(known), Some(volume)) if is_same_day => volume <= known,
            _ => trade.time < self.time,
        };
        if is_known {
            return false;
        }
        *self = Self {
            day,
            time: trade.time,
            cum_volume: trade.cum_volume,
            in_bar: self.in_bar.saturating_add(1),
        };
        true
    }
}

/// 조건 하나의 좌우 값과 맞았는지. 계산하지 못한 값은 모름으로 보여 준다(명세 5.8).
pub fn explain_condition(plan: &Plan, cells: &[Cell], node: usize) -> Condition {
    let read = |node: usize| match plan.module.class(node) {
        Class::Number | Class::Time => cells[plan.step(node)].known(),
        _ => None,
    };
    let (left, right) = match plan.module.nodes[node].compared() {
        Some((left, right)) => (read(left), read(right)),
        None => (None, None),
    };
    Condition {
        source: ConditionSource::Node(node),
        left,
        right,
        passed: cells[plan.step(node)].known().map(|value| value == 1),
    }
}
