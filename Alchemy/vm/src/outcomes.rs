//! 신호가 맞은 뒤에 주가가 얼마나 움직였는지 모은다(명세 10.11).
//!
//! 전략의 계산에는 쓰지 않는다. 봉이 더 들어오기를 기다렸다가 셈하므로 전략은 뒤의 봉을 볼 수 없다.

use std::collections::VecDeque;
use std::mem::size_of;

use alchemy_module::fixed::{change_ratio, round_div, SCALE};
use alchemy_module::time::{kst_day, DAY_SECONDS};
use alchemy_module::Output;

use crate::bar::{Bar, Column};
use crate::calculator::Cell;
use crate::orders::Session;
use crate::plan::Plan;

/// 정규장 앞뒤를 더해도 하루의 장은 12시간을 넘지 않는다.
const MAX_MINUTES: i64 = 12 * 60;

pub struct Outcomes {
    minutes: i64,
    /// 그 시간에 드는 봉의 수.
    holding_bars: usize,
    signals: Vec<Signal>,
    /// 조건과 상관없이 모든 봉에서 샀을 때. 신호의 결과를 이것과 견준다.
    baseline: Tally,
    /// 자리는 `Runner`의 종목 번호와 같다.
    stocks: Vec<Stock>,
}

pub struct Signal {
    pub name: String,
    pub tally: Tally,
    /// 가운데값을 구할 때만 쓴다.
    returns: Vec<i64>,
    /// `View::cells`에서 이 신호의 조건이 놓이는 자리.
    step: usize,
}

/// 수익률의 합과 개수. 비율 1%는 10,000이다.
#[derive(Default)]
pub struct Tally {
    pub count: i64,
    /// 살 수 없었거나 장이 먼저 끝나서 뺀 것.
    pub excluded: i64,
    rises: i64,
    sum: i128,
}

#[derive(Default)]
struct Stock {
    session: Option<Session>,
    day: Option<i64>,
    last_close: Option<i64>,
    /// 신호마다 앞의 봉에서 맞았는지.
    was_true: Vec<bool>,
    /// 지난 봉에서 정해져 다음 봉의 시가를 기다리는 것.
    entering: Option<Fired>,
    /// 사고 나서 시간이 지나기를 기다리는 것. 먼저 산 것이 앞에 있다.
    holding: VecDeque<Entry>,
}

/// 그 봉에서 막 맞은 신호의 번호. 대개 비어 있다.
type Fired = Vec<usize>;

struct Entry {
    price: i64,
    exit_time: i64,
    fired: Fired,
}

impl Outcomes {
    pub fn new(plan: &Plan, minutes: i64) -> Result<Self, String> {
        let bar_minutes = i64::from(plan.module.minutes);
        if plan.bar_seconds() >= DAY_SECONDS {
            return Err("--after는 하루보다 짧은 봉을 쓰는 전략에만 쓸 수 있습니다.".into());
        }
        if !(1..=MAX_MINUTES).contains(&minutes) || minutes % bar_minutes != 0 {
            return Err(format!(
                "--after에는 {bar_minutes}의 배수이고 {MAX_MINUTES} 이하인 분이 필요합니다: {minutes}"
            ));
        }
        let signals = plan
            .module
            .outputs
            .iter()
            .filter_map(|output| match output {
                Output::Signal { name, test } => Some(Signal {
                    name: name.clone(),
                    tally: Tally::default(),
                    returns: Vec::new(),
                    step: plan.step(*test),
                }),
                _ => None,
            });
        let signals = signals.collect::<Vec<_>>();
        if signals.is_empty() {
            return Err(
                "--after로 결과를 셈할 신호가 없습니다. 코드에 signal 이름 = 조건을 적으세요."
                    .into(),
            );
        }
        Ok(Self {
            minutes,
            holding_bars: (minutes / bar_minutes) as usize,
            signals,
            baseline: Tally::default(),
            stocks: Vec::new(),
        })
    }

    pub fn minutes(&self) -> i64 {
        self.minutes
    }

    pub fn signals(&self) -> &[Signal] {
        &self.signals
    }

    pub fn baseline(&self) -> &Tally {
        &self.baseline
    }

    /// 모아 둔 수익률과 기다리는 것이 차지하는 메모리. 기다리는 것은 가장 많을 때로 어림한다.
    pub fn bytes(&self) -> usize {
        let returns = self.signals.iter().map(|signal| signal.returns.capacity());
        let waiting = self.stocks.len() * self.holding_bars;
        returns.sum::<usize>() * size_of::<i64>() + waiting * size_of::<Entry>()
    }

    /// 끝난 봉 하나를 넣는다. `cells`는 그 봉의 계산이고, `counts`가 거짓이면 준비하는 봉이라 세지 않는다.
    pub fn add_bar(
        &mut self,
        stock: usize,
        bar: &Bar,
        cells: &[Cell],
        counts: bool,
    ) -> Result<(), String> {
        if self.stocks.len() <= stock {
            self.stocks.resize_with(stock + 1, Stock::default);
        }
        let session = Session::at(bar.open_time);
        if self.stocks[stock].session != Some(session) {
            self.exclude_waiting(stock);
            self.stocks[stock].session = Some(session);
        }
        self.enter(stock, bar);
        // 체결이 없어 비어 있는 시간에 끝난 것은 그때까지의 마지막 종가로 셈한다.
        self.exit_until(stock, bar.close_time - 1)?;
        self.stocks[stock].last_close = bar.get(Column::Close);
        self.exit_until(stock, bar.close_time)?;
        let fired = self.find_fired(stock, bar, cells);
        self.stocks[stock].entering = counts.then_some(fired);
        Ok(())
    }

    /// 입력이 끝났다. 시간이 다 지나지 않은 것은 뺀다.
    pub fn finish(&mut self) {
        for stock in 0..self.stocks.len() {
            self.exclude_waiting(stock);
        }
    }

    fn enter(&mut self, stock: usize, bar: &Bar) {
        let Some(fired) = self.stocks[stock].entering.take() else {
            return;
        };
        match bar.get(Column::Open) {
            Some(price) => self.stocks[stock].holding.push_back(Entry {
                price,
                exit_time: bar.open_time + self.minutes * 60,
                fired,
            }),
            None => self.exclude(&fired),
        }
    }

    /// `time`까지 시간이 다 지난 것을 마지막 종가로 셈한다.
    fn exit_until(&mut self, stock: usize, time: i64) -> Result<(), String> {
        while let Some(entry) = self.stocks[stock]
            .holding
            .pop_front_if(|entry| entry.exit_time <= time)
        {
            let Some(close) = self.stocks[stock].last_close else {
                self.exclude(&entry.fired);
                continue;
            };
            let change = change_ratio(close, entry.price).map_err(|error| error.to_string())?;
            self.baseline.add(change);
            for index in entry.fired {
                self.signals[index].tally.add(change);
                self.signals[index].returns.push(change);
            }
        }
        Ok(())
    }

    /// 앞의 봉에서는 맞지 않다가 이 봉에서 맞은 신호. 날이 바뀌면 처음부터 다시 본다.
    fn find_fired(&mut self, stock: usize, bar: &Bar, cells: &[Cell]) -> Fired {
        let stock = &mut self.stocks[stock];
        let day = Some(kst_day(bar.open_time));
        if stock.day != day {
            stock.day = day;
            stock.was_true = vec![false; self.signals.len()];
        }
        let mut fired = Fired::new();
        for (index, signal) in self.signals.iter().enumerate() {
            let is_true = cells[signal.step].is_true();
            if is_true && !stock.was_true[index] {
                fired.push(index);
            }
            stock.was_true[index] = is_true;
        }
        fired
    }

    fn exclude_waiting(&mut self, stock: usize) {
        let stock = &mut self.stocks[stock];
        let entering = stock.entering.take();
        let holding = std::mem::take(&mut stock.holding);
        for fired in entering
            .into_iter()
            .chain(holding.into_iter().map(|entry| entry.fired))
        {
            self.exclude(&fired);
        }
    }

    fn exclude(&mut self, fired: &[usize]) {
        self.baseline.excluded += 1;
        for index in fired {
            self.signals[*index].tally.excluded += 1;
        }
    }
}

impl Signal {
    /// 가운데값. 개수가 짝수이면 가운데 둘의 평균이다.
    pub fn median(&self) -> Option<i64> {
        let mut returns = self.returns.clone();
        returns.sort_unstable();
        let upper = *returns.get(returns.len() / 2)?;
        let lower = returns[(returns.len() - 1) / 2];
        round_div(i128::from(lower) + i128::from(upper), 2).ok()
    }
}

impl Tally {
    fn add(&mut self, change: i64) {
        self.count += 1;
        self.sum += i128::from(change);
        self.rises += i64::from(change > 0);
    }

    /// 센 것이 없으면 `None`이다.
    pub fn mean(&self) -> Option<i64> {
        round_div(self.sum, i128::from(self.count)).ok()
    }

    /// 오른 것의 비율. 그대로인 것은 오른 것이 아니다.
    pub fn rise_ratio(&self) -> Option<i64> {
        let rises = i128::from(self.rises) * i128::from(SCALE);
        round_div(rises, i128::from(self.count)).ok()
    }
}
