//! 따로따로 받은 것을 시각에 맞춰 봉 하나로 잇는다. 종목의 봉, 기준 종목의 봉, 관계, 매매 기록이다.
//!
//! 어느 것이든 봉이 끝난 때까지 알려진 것만 쓴다. 나중에 알게 된 것을 앞의 봉에 넣지 않는다(명세 3.5, A-04).

use std::collections::VecDeque;

use alchemy_module::fixed::{round_div, SCALE};
use alchemy_module::time::{is_valid, kst_day, to_date};
use alchemy_module::{Field, Side};

use crate::bar::{pack_relation, Bar, Column};
use crate::plan::Plan;

/// 종목의 봉 하나. 모르는 값은 `None`이다.
#[derive(Debug, Clone, Copy, Default)]
pub struct Candle {
    pub close_time: i64,
    pub open: Option<i64>,
    pub high: Option<i64>,
    pub low: Option<i64>,
    pub close: Option<i64>,
    pub volume: Option<i64>,
    pub traded_value: Option<i64>,
    pub prev_day_close: Option<i64>,
}

/// 봉 하나가 덮는 시간. 화면은 코드에 적힌 봉 길이와 다른 봉도 넣는다.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Interval {
    Seconds(i64),
    /// 체결 하나가 봉 하나라서 길이가 없다.
    Tick,
    Day,
    Week,
    Month,
    Year,
}

impl Interval {
    pub fn parse(text: &str) -> Option<Self> {
        Some(match text {
            "tick" => Self::Tick,
            "1d" => Self::Day,
            "1w" => Self::Week,
            "1mo" => Self::Month,
            "1y" => Self::Year,
            _ => {
                let minutes = text.strip_suffix('m')?.parse::<u16>().ok()?;
                (minutes > 0).then(|| Self::Seconds(i64::from(minutes) * 60))?
            }
        })
    }

    /// 하루보다 짧은 봉인지. 장의 첫 봉 규칙은 이런 봉에만 있다.
    pub fn is_intraday(self) -> bool {
        matches!(self, Self::Seconds(_) | Self::Tick)
    }

    /// 봉이 시작한 시각. 길이를 모르면 끝난 시각으로 본다.
    fn open_time(self, close_time: i64) -> i64 {
        match self {
            Self::Seconds(length) => close_time - length,
            _ => close_time,
        }
    }

    /// 하루보다 긴 봉에서 이 시각이 몇 번째 봉에 드는지. 분봉과 틱에는 없다.
    fn period(self, time: i64) -> Option<i64> {
        let day = kst_day(time);
        match self {
            Self::Seconds(_) | Self::Tick => None,
            Self::Day => Some(day),
            // 1970년 1월 1일은 목요일이다. 월요일에 새 주가 시작한다.
            Self::Week => Some((day + 3).div_euclid(7)),
            Self::Month => {
                let date = to_date(day);
                Some(date.year * 12 + date.month)
            }
            Self::Year => Some(to_date(day).year),
        }
    }
}

/// 기준 종목의 봉에서 쓰는 것.
#[derive(Debug, Clone, Copy)]
pub struct LeaderBar {
    pub close_time: i64,
    pub close: Option<i64>,
    pub prev_day_close: Option<i64>,
}

/// 기준 종목의 봉을 받아 두고 시각이 되면 쓴다.
#[derive(Debug, Clone, Default)]
pub struct Leader {
    latest: Option<LeaderBar>,
    /// 아직 쓸 때가 되지 않은 봉. 시각 순서다.
    later: VecDeque<LeaderBar>,
}

impl Leader {
    /// 이미 지나간 봉은 버리고, 같은 시각의 봉은 새것으로 바꾼다.
    pub fn add(&mut self, bar: LeaderBar) {
        if let Some(latest) = &mut self.latest {
            if bar.close_time <= latest.close_time {
                if bar.close_time == latest.close_time {
                    *latest = bar;
                }
                return;
            }
        }
        let place = self
            .later
            .partition_point(|later| later.close_time < bar.close_time);
        match self.later.get_mut(place) {
            Some(known) if known.close_time == bar.close_time => *known = bar,
            _ => self.later.insert(place, bar),
        }
    }

    /// `time`까지 끝난 것 가운데 마지막 봉.
    fn read(&mut self, time: i64) -> Option<LeaderBar> {
        while self.later.front().is_some_and(|bar| bar.close_time <= time) {
            self.latest = self.later.pop_front();
        }
        self.latest
    }
}

/// `known_at`에 알려진 기준 종목의 관계. `None`은 확인하지 못한 것이고 빈 목록은 없는 것이다.
#[derive(Debug, Clone)]
pub struct RelationSnapshot {
    pub known_at: i64,
    pub suppliers: Option<Vec<String>>,
    pub customers: Option<Vec<String>>,
}

/// 매매 기록 하나. 체결된 것만 담는다.
#[derive(Debug, Clone, Copy)]
pub struct TradeRecord {
    pub time: i64,
    pub side: Side,
    pub shares: i64,
    pub price: i64,
}

/// 전략이 읽는 것 가운데 봉에서 바로 얻지 못하는 것.
#[derive(Debug, Clone, Copy)]
struct Needs {
    day: bool,
    leader: bool,
    fills: bool,
}

/// 종목 하나의 봉을 만든다. 바뀌는 것은 `Progress`와 `Leader`에 따로 둔다.
#[derive(Debug)]
pub struct Assembler {
    interval: Interval,
    ticker: i64,
    needs: Needs,
    /// 시각 순서다. 공급사와 고객사는 `pack_relation`으로 줄여 둔다.
    relations: Vec<(i64, Option<i64>, Option<i64>)>,
    /// 시각 순서다. 받지 못했으면 `None`이다.
    trades: Option<Vec<TradeRecord>>,
}

/// 종목 하나에서 어디까지 이었는지. 만들어지는 봉을 볼 때는 복사해 쓰고 버린다.
#[derive(Debug, Clone, Copy, Default)]
pub struct Progress {
    last_time: Option<i64>,
    day: Option<DayTotals>,
}

/// 한국 날짜 하루 동안의 값. 한 칸이라도 비면 그날의 그 값은 끝까지 모름이다.
#[derive(Debug, Clone, Copy)]
struct DayTotals {
    day: i64,
    open: Option<i64>,
    high: Option<i64>,
    low: Option<i64>,
    volume: Option<i64>,
    traded_value: Option<i64>,
}

impl Assembler {
    /// `ticker`는 종목 코드의 글자 번호다.
    pub fn new(plan: &Plan, ticker: i64, interval: Interval) -> Self {
        let fields = plan.module.fields();
        let has = |wanted: &[Field]| fields.iter().any(|field| wanted.contains(field));
        Self {
            interval,
            ticker,
            needs: Needs {
                day: has(&[
                    Field::DayOpen,
                    Field::DayHigh,
                    Field::DayLow,
                    Field::DayVolume,
                    Field::DayTradedValue,
                ]),
                leader: has(&[Field::LeaderClose, Field::LeaderChangePct]),
                fills: fields.iter().any(|field| field.is_fill()),
            },
            relations: Vec::new(),
            trades: None,
        }
    }

    /// 관계를 넣는다. 넣지 않으면 관계는 언제나 모름이다.
    pub fn set_relations(&mut self, code: &str, snapshots: &[RelationSnapshot]) {
        let pack = |codes: &Option<Vec<String>>| {
            let codes = codes.as_ref()?;
            Some(pack_relation(codes.iter().map(String::as_str), Some(code)))
        };
        self.relations = snapshots
            .iter()
            .map(|snapshot| {
                (
                    snapshot.known_at,
                    pack(&snapshot.suppliers),
                    pack(&snapshot.customers),
                )
            })
            .collect();
        self.relations.sort_by_key(|(known_at, ..)| *known_at);
    }

    /// 매매 기록을 넣는다. 넣지 않으면 `fill`은 모두 모름이다.
    pub fn set_trades(&mut self, mut trades: Vec<TradeRecord>) {
        trades.sort_by_key(|trade| trade.time);
        self.trades = Some(trades);
    }

    /// 봉 하나를 만든다. 시각이 거꾸로 가면 받지 않는다. 틱은 같은 시각이 이어질 수 있다.
    pub fn build(
        &self,
        candle: &Candle,
        leader: &mut Leader,
        progress: &mut Progress,
    ) -> Result<Bar, String> {
        let time = candle.close_time;
        if !is_valid(time) {
            return Err(format!(
                "시각은 Unix 초로 적어야 합니다. 밀리초가 아닌지 확인하세요: {time}"
            ));
        }
        let previous = progress.last_time.replace(time);
        if previous.is_some_and(|previous| time < previous) {
            return Err("봉은 시각 순서대로 넣어야 합니다.".into());
        }
        let mut bar = Bar::new(self.interval.open_time(time), time);
        for (column, value) in [
            (Column::Open, candle.open),
            (Column::High, candle.high),
            (Column::Low, candle.low),
            (Column::Close, candle.close),
            (Column::Volume, candle.volume),
            (Column::TradedValue, candle.traded_value),
            (Column::PrevDayClose, candle.prev_day_close),
            (Column::StockTicker, Some(self.ticker)),
        ] {
            bar.set(column, value);
        }
        if let Interval::Seconds(_) = self.interval {
            bar.set(Column::BarOpenTime, Some(bar.open_time));
        }
        if self.needs.day {
            let totals = DayTotals::add(progress.day, candle);
            totals.write(&mut bar);
            progress.day = Some(totals);
        }
        if self.needs.leader {
            if let Some(latest) = leader.read(time) {
                bar.set(Column::LeaderClose, latest.close);
                bar.set(Column::LeaderPrevDayClose, latest.prev_day_close);
            }
        }
        let known = self
            .relations
            .partition_point(|(known_at, ..)| *known_at <= time);
        if let Some((_, suppliers, customers)) = known.checked_sub(1).map(|at| self.relations[at]) {
            bar.set(Column::LeaderSuppliers, suppliers);
            bar.set(Column::LeaderCustomers, customers);
        }
        if self.needs.fills {
            if let Some(trades) = &self.trades {
                self.write_fills(trades, previous, &mut bar);
            }
        }
        Ok(bar)
    }

    /// 봉이 시작한 뒤부터 끝날 때까지의 체결을 더한다(명세 3.10).
    fn write_fills(&self, trades: &[TradeRecord], previous: Option<i64>, bar: &mut Bar) {
        let time = bar.close_time;
        let (from, to) = match self.interval.period(time - 1) {
            Some(period) => {
                let find = |wanted: i64| {
                    trades.partition_point(|trade| self.interval.period(trade.time) < Some(wanted))
                };
                (find(period), find(period + 1))
            }
            None => {
                let start = match self.interval {
                    Interval::Seconds(_) => bar.open_time,
                    // 틱에는 시작이 없다. 바로 앞의 틱보다 뒤에 체결된 것만 센다.
                    _ => previous.unwrap_or(time - 1),
                };
                let find = |time: i64| trades.partition_point(|trade| trade.time <= time);
                (find(start), find(time))
            }
        };
        for (side, shares_column, price_column) in [
            (Side::Buy, Column::FillBuyShares, Column::FillBuyPrice),
            (Side::Sell, Column::FillSellShares, Column::FillSellPrice),
        ] {
            // 기록은 밖에서 온다. 담을 수 없이 큰 수면 틀린 값 대신 모름으로 둔다.
            let total = trades[from..to]
                .iter()
                .filter(|trade| trade.side == side)
                .try_fold((0_i64, 0_i128), |(shares, amount), trade| {
                    let paid = i128::from(trade.price) * i128::from(trade.shares);
                    Some((shares.checked_add(trade.shares)?, amount.checked_add(paid)?))
                });
            let Some((shares, amount)) = total else {
                continue;
            };
            bar.set(shares_column, shares.checked_mul(SCALE));
            bar.set(price_column, round_div(amount, i128::from(shares)).ok());
        }
    }
}

impl DayTotals {
    fn add(known: Option<Self>, candle: &Candle) -> Self {
        // 자정에 끝난 봉은 앞날의 것이다.
        let day = kst_day(candle.close_time - 1);
        let first = Self {
            day,
            open: candle.open,
            high: candle.high,
            low: candle.low,
            volume: candle.volume,
            traded_value: candle.traded_value,
        };
        let Some(known) = known.filter(|known| known.day == day) else {
            return first;
        };
        let sum = |a: Option<i64>, b: Option<i64>| a?.checked_add(b?);
        Self {
            day,
            open: known.open,
            high: known.high.zip(first.high).map(|(a, b)| a.max(b)),
            low: known.low.zip(first.low).map(|(a, b)| a.min(b)),
            volume: sum(known.volume, first.volume),
            traded_value: sum(known.traded_value, first.traded_value),
        }
    }

    fn write(&self, bar: &mut Bar) {
        bar.set(Column::DayOpen, self.open);
        bar.set(Column::DayHigh, self.high);
        bar.set(Column::DayLow, self.low);
        bar.set(Column::DayVolume, self.volume);
        bar.set(Column::DayTradedValue, self.traded_value);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use alchemy_module::time::parse_rfc3339;

    fn at(text: &str) -> i64 {
        parse_rfc3339(&format!("{text}:00+09:00")).unwrap()
    }

    /// 줄마다 하나를 그리는 전략의 봉을 만드는 것.
    fn assembler(fields: &[&str], interval: &str) -> Assembler {
        let lines = fields.iter().enumerate();
        let lines =
            lines.map(|(index, field)| format!("    값{index} = {field}\n    plot(값{index})\n"));
        let source = format!(
            "chart\nleader = \"990010\"\non candle(1m) {{\n{}}}\n",
            lines.collect::<String>()
        );
        let plan = Plan::new(alchemy_compiler::compile(&source).unwrap().module).unwrap();
        Assembler::new(&plan, 0, Interval::parse(interval).unwrap())
    }

    /// `(끝난 때, 값)`의 봉마다 `columns`의 값을 읽는다. 값은 시가, 고가, 저가, 종가, 거래량에 모두 쓴다.
    fn read(
        assembler: &Assembler,
        candles: &[(&str, Option<i64>)],
        columns: &[Column],
    ) -> Vec<Vec<Option<i64>>> {
        let (mut leader, mut progress) = (Leader::default(), Progress::default());
        let bars = candles.iter().map(|(time, value)| {
            let candle = Candle {
                close_time: at(time),
                open: *value,
                high: *value,
                low: *value,
                close: *value,
                volume: *value,
                traded_value: *value,
                prev_day_close: None,
            };
            let bar = assembler
                .build(&candle, &mut leader, &mut progress)
                .unwrap();
            columns.iter().map(|column| bar.get(*column)).collect()
        });
        bars.collect()
    }

    fn trade(time: &str, side: Side, shares: i64, price: i64) -> TradeRecord {
        TradeRecord {
            time: at(time),
            side,
            shares,
            price,
        }
    }

    #[test]
    fn interval_names_follow_the_contract() {
        assert_eq!(Interval::parse("1m"), Some(Interval::Seconds(60)));
        assert_eq!(Interval::parse("240m"), Some(Interval::Seconds(14_400)));
        assert_eq!(Interval::parse("1mo"), Some(Interval::Month));
        for name in ["", "m", "0m", "-1m", "1M", "1h", "2d", "99999m", "1.5m"] {
            assert_eq!(Interval::parse(name), None, "{name}");
        }
    }

    #[test]
    fn a_day_starts_at_midnight_in_korea() {
        let day = assembler(&["day_open", "day_high", "day_low", "day_volume"], "1m");
        let candles = [
            ("2026-12-28T09:01", Some(5)),
            ("2026-12-28T09:02", Some(3)),
            ("2026-12-29T00:00", Some(9)), // 28일의 마지막 1분이다
            ("2026-12-29T00:01", Some(4)),
        ];
        let columns = [
            Column::DayOpen,
            Column::DayHigh,
            Column::DayLow,
            Column::DayVolume,
        ];
        assert_eq!(
            read(&day, &candles, &columns),
            [
                [Some(5), Some(5), Some(5), Some(5)],
                [Some(5), Some(5), Some(3), Some(8)],
                [Some(5), Some(9), Some(3), Some(17)],
                [Some(4), Some(4), Some(4), Some(4)],
            ]
        );
        // 하나라도 모르면 그날의 합과 끝값을 알 수 없다. 시가는 첫 봉에서 이미 정해졌다.
        let candles = [
            ("2026-12-28T09:01", Some(5)),
            ("2026-12-28T09:02", None),
            ("2026-12-28T09:03", Some(3)),
        ];
        let unknown = [Some(5), None, None, None];
        assert_eq!(read(&day, &candles, &columns)[1..], [unknown, unknown]);
        // 담을 수 없이 커져도 틀린 값을 내지 않는다.
        let candles = [
            ("2026-12-28T09:01", Some(i64::MAX)),
            ("2026-12-28T09:02", Some(1)),
        ];
        assert_eq!(read(&day, &candles, &[Column::DayVolume])[1], [None]);
    }

    #[test]
    fn trades_fall_into_the_bar_of_their_day_week_or_month() {
        let columns = [
            Column::FillBuyShares,
            Column::FillBuyPrice,
            Column::FillSellShares,
        ];
        let trades = vec![
            trade("2026-11-30T09:01", Side::Buy, 1, 700),
            trade("2026-12-21T09:01", Side::Buy, 2, 100),
            trade("2026-12-25T15:00", Side::Sell, 2, 130),
            trade("2026-12-28T09:01", Side::Buy, 1, 400),
            trade("2026-12-31T19:59", Side::Buy, 1, 500),
            trade("2027-01-01T09:00", Side::Buy, 1, 900),
        ];
        // 하루보다 긴 봉은 마지막 거래일의 20시에 끝난 것으로 온다.
        let count = |interval: &str, times: &[&str]| {
            let mut assembler = assembler(&["fill.buy_shares"], interval);
            assembler.set_trades(trades.clone());
            let candles = times.iter().map(|time| (*time, None)).collect::<Vec<_>>();
            read(&assembler, &candles, &columns)
        };
        let shares = |count: i64| Some(count * SCALE);
        assert_eq!(
            count(
                "1d",
                &["2026-12-21T20:00", "2026-12-22T20:00", "2026-12-25T20:00"]
            ),
            [
                [shares(2), Some(100), shares(0)],
                [shares(0), None, shares(0)],
                [shares(0), None, shares(2)],
            ]
        );
        assert_eq!(
            count("1w", &["2026-12-24T20:00", "2026-12-31T20:00"]),
            [
                [shares(2), Some(100), shares(2)],
                [shares(3), Some(600), shares(0)]
            ]
        );
        assert_eq!(
            count("1mo", &["2026-11-30T20:00", "2026-12-31T20:00"]),
            [
                [shares(1), Some(700), shares(0)],
                [shares(4), Some(275), shares(2)]
            ]
        );
        assert_eq!(
            count("1y", &["2026-12-31T20:00"]),
            [[shares(5), Some(360), shares(2)]]
        );
    }

    #[test]
    fn a_tick_holds_the_trades_since_the_tick_before() {
        let mut ticks = assembler(&["fill.buy_shares"], "tick");
        ticks.set_trades(vec![
            trade("2026-12-28T09:01", Side::Buy, 1, 100),
            trade("2026-12-28T09:02", Side::Buy, 2, 100),
            trade("2026-12-28T09:03", Side::Buy, 4, 100),
        ]);
        let times = [
            "2026-12-28T09:01",
            "2026-12-28T09:03",
            "2026-12-28T09:03",
            "2026-12-28T09:04",
        ];
        let candles = times.map(|time| (time, None));
        let counted = read(&ticks, &candles, &[Column::FillBuyShares]);
        assert_eq!(counted, [1, 6, 0, 0].map(|count| [Some(count * SCALE)]));
    }

    #[test]
    fn only_what_was_known_when_the_bar_closed_is_used() {
        // G02와 A-04. 같은 때 알게 된 것은 쓰고, 1초라도 뒤에 알게 된 것은 다음 봉부터 쓴다.
        let mut related = assembler(&["leader.close", "stock_count(leader.suppliers)"], "1m");
        let close = at("2026-12-28T09:02");
        let snapshot = |known_at: i64, count: usize| RelationSnapshot {
            known_at,
            suppliers: Some((0..count).map(|index| format!("99001{index}")).collect()),
            customers: None,
        };
        let bar = |close_time: i64, close: i64| LeaderBar {
            close_time,
            close: Some(close),
            prev_day_close: None,
        };
        let candle = |close_time: i64| Candle {
            close_time,
            ..Candle::default()
        };
        for (known_at, count) in [(close - 1, 2), (close, 2), (close + 1, 1)] {
            related.set_relations("990020", &[snapshot(known_at, 2), snapshot(close - 60, 1)]);
            let mut leader = Leader::default();
            leader.add(bar(known_at, 20));
            leader.add(bar(close - 60, 10));
            let mut progress = Progress::default();
            let built = related
                .build(&candle(close), &mut leader, &mut progress)
                .unwrap();
            let expected = pack_relation(
                (0..count).map(|index| ["990010", "990011"][index]),
                Some("990020"),
            );
            assert_eq!(built.get(Column::LeaderSuppliers), Some(expected));
            assert_eq!(built.get(Column::LeaderCustomers), None);
            assert_eq!(built.get(Column::LeaderClose), Some(10 * count as i64));
        }
    }

    #[test]
    fn a_leader_bar_can_be_replaced_but_not_rewritten_later() {
        let bar = |close_time: i64, close: i64| LeaderBar {
            close_time,
            close: Some(close),
            prev_day_close: None,
        };
        let mut leader = Leader::default();
        leader.add(bar(120, 2));
        leader.add(bar(60, 1));
        leader.add(bar(120, 3));
        let read = |leader: &mut Leader, time: i64| leader.read(time).and_then(|bar| bar.close);
        assert_eq!(read(&mut leader, 59), None);
        assert_eq!(read(&mut leader, 119), Some(1));
        // 만들어지던 봉이 끝난 값으로 다시 온 것은 받고, 이미 지나간 봉은 버린다.
        leader.add(bar(60, 4));
        assert_eq!(read(&mut leader, 119), Some(4));
        assert_eq!(read(&mut leader, 121), Some(3));
        leader.add(bar(60, 9));
        assert_eq!(read(&mut leader, 121), Some(3));
    }

    #[test]
    fn records_too_large_to_add_are_unknown() {
        let mut large = assembler(&["fill.buy_shares"], "1m");
        let time = "2026-12-28T09:01";
        large.set_trades(vec![trade(time, Side::Buy, i64::MAX, i64::MAX); 3]);
        let counted = read(
            &large,
            &[(time, None)],
            &[Column::FillBuyShares, Column::FillBuyPrice],
        );
        assert_eq!(counted, [[None, None]]);
    }
}
