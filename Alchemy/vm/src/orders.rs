//! 주문과, 봉으로 체결을 가리는 규칙이다(명세 5.6, 7.4, 7.5).

use alchemy_module::fixed::SCALE;
use alchemy_module::time::{kst_day, kst_midnight, kst_second_of_day};
use alchemy_module::Side;

use crate::bar::{Bar, Column};

const REGULAR_OPEN_SECOND: i64 = 9 * 60 * 60;
/// 하루의 거래가 끝나는 때. 시간을 적지 않은 지정가는 이때까지 기다린다.
/// 서비스 서버의 장 달력(Backend/shared/market_calendar.py)과 같아야 한다.
const MARKET_CLOSE_SECOND: i64 = 20 * 60 * 60;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Reason {
    Strategy,
    StopLoss,
}

impl Reason {
    pub fn name(self) -> &'static str {
        match self {
            Self::Strategy => "strategy",
            Self::StopLoss => "stop_loss",
        }
    }
}

/// 체결되지 않은 까닭.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Unfilled {
    FirstBar,
    NoPrice,
    NoCash,
    Halted,
    EndOfData,
    Expired,
    InvalidPrice,
    /// 손절이 먼저라서 기다리던 지정가를 취소했다.
    Stopped,
}

impl Unfilled {
    pub fn name(self) -> &'static str {
        match self {
            Self::FirstBar => "first_bar",
            Self::NoPrice => "no_price",
            Self::NoCash => "no_cash",
            Self::Halted => "halted",
            Self::EndOfData => "end_of_data",
            Self::Expired => "expired",
            Self::InvalidPrice => "invalid_price",
            Self::Stopped => "cancelled",
        }
    }
}

/// 조건 하나를 주문하거나 기록한 때의 값.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Condition {
    pub source: ConditionSource,
    pub left: Option<i64>,
    pub right: Option<i64>,
    /// 모르면 `None`이다.
    pub passed: Option<bool>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ConditionSource {
    /// 코드에 적힌 조건의 노드 번호.
    Node(usize),
    /// `stop_loss`로 정한 손절. 코드에 조건으로 적혀 있지 않다.
    StopLoss,
}

/// 지정가. 가격은 주문을 낸 봉에서 고정한다.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct LimitTerms {
    pub price: i64,
    /// 이 시각에 새로 시작하는 봉부터는 체결되지 않는다.
    pub expires_at: i64,
}

/// 손절을 부른 시장 체결(명세 8.2).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Trigger {
    pub time: i64,
    pub price: i64,
    pub cum_volume: Option<i64>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Order {
    pub id: i64,
    pub side: Side,
    pub shares: i64,
    /// 이미 체결된 수량. 장중 실행에서만 나뉘어 체결된다.
    pub filled: i64,
    pub reason: Reason,
    /// 없으면 시장가다.
    pub limit: Option<LimitTerms>,
    /// 봉이 끝나기 전에 체결가로 낸 손절에만 있다.
    pub trigger: Option<Trigger>,
    /// 주문을 낸 봉이 끝난 시각. 체결가로 낸 손절은 그 체결의 시각이다.
    pub ordered_at: i64,
    /// 주문을 낸 봉의 종가. 그 봉의 종가가 비었으면 마지막으로 알던 종가다.
    pub signal_price: Option<i64>,
    pub conditions: Vec<Condition>,
}

/// 기다리던 주문에 새 봉이 왔을 때.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Meeting {
    Fill(i64),
    Wait,
    Cancel(Unfilled),
}

impl Order {
    pub fn remaining(&self) -> i64 {
        self.shares - self.filled
    }

    /// 봉 모형으로 체결을 가린다(명세 7.5). `is_first`는 이 봉이 장의 첫 봉인지다.
    pub fn meet(&self, bar: &Bar, is_first: bool) -> Meeting {
        if self
            .limit
            .is_some_and(|limit| bar.open_time >= limit.expires_at)
        {
            return Meeting::Cancel(Unfilled::Expired);
        }
        // 쉬는 동안 벌어진 가격에 사지 않는다.
        if is_first && self.side == Side::Buy {
            return Meeting::Cancel(Unfilled::FirstBar);
        }
        let Some(open) = bar.get(Column::Open) else {
            return Meeting::Cancel(Unfilled::NoPrice);
        };
        let Some(limit) = self.limit else {
            return Meeting::Fill(open);
        };
        let (is_open_enough, reached) = match self.side {
            Side::Buy => (open <= limit.price, bar.get(Column::Low)),
            Side::Sell => (open >= limit.price, bar.get(Column::High)),
        };
        if is_open_enough {
            return Meeting::Fill(open);
        }
        // 봉 안에서 만료되면 고가와 저가가 만료 앞의 것인지 알 수 없다. 시가만 본다.
        if limit.expires_at < bar.close_time {
            return Meeting::Wait;
        }
        let Some(reached) = reached else {
            return Meeting::Cancel(Unfilled::NoPrice);
        };
        // 지정가에 닿기만 하고 지나가지 않았으면 체결됐다고 볼 수 없다.
        let is_passed = match self.side {
            Side::Buy => reached < limit.price,
            Side::Sell => reached > limit.price,
        };
        if is_passed {
            Meeting::Fill(limit.price)
        } else {
            Meeting::Wait
        }
    }

    /// 틱 모형으로 체결을 가린다(명세 8장). 주문을 낸 뒤 처음 온 체결가가 이미 좋으면 그 가격에, 아니면 지정가를 지나갈 때 지정가에 체결한다.
    pub fn meet_trade(&self, price: i64, time: i64, is_first_trade: bool) -> Meeting {
        let Some(limit) = self.limit else {
            return Meeting::Fill(price);
        };
        if time >= limit.expires_at {
            return Meeting::Cancel(Unfilled::Expired);
        }
        let (is_good, is_passed) = match self.side {
            Side::Buy => (price <= limit.price, price < limit.price),
            Side::Sell => (price >= limit.price, price > limit.price),
        };
        if is_first_trade && is_good {
            Meeting::Fill(price)
        } else if is_passed {
            Meeting::Fill(limit.price)
        } else {
            Meeting::Wait
        }
    }

    /// 이 시각에 끝난 봉까지 체결되지 않았으면 더 기다릴 수 없는지 본다.
    pub fn is_expired(&self, close_time: i64) -> bool {
        self.limit
            .is_some_and(|limit| limit.expires_at <= close_time)
    }
}

/// 지정가가 기다릴 마지막 때. 적은 시간과 그날 장 종료 가운데 이른 쪽이다.
pub fn find_expiry(ordered_at: i64, minutes: Option<u16>) -> i64 {
    let day_start = kst_midnight(kst_day(ordered_at));
    let market_close = day_start + MARKET_CLOSE_SECOND;
    // 장이 끝난 뒤에 낸 주문은 그날 안에 체결될 수 없다.
    let day_end = market_close.max(ordered_at);
    match minutes {
        Some(minutes) => day_end.min(ordered_at + i64::from(minutes) * 60),
        None => day_end,
    }
}

/// 장. 09:00에 정규장이 새로 열리므로 그 앞과 뒤의 첫 봉이 따로 있다(명세 5.6).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Session {
    day: i64,
    is_before_open: bool,
}

impl Session {
    pub fn at(open_time: i64) -> Self {
        Self {
            day: kst_day(open_time),
            is_before_open: kst_second_of_day(open_time) < REGULAR_OPEN_SECOND,
        }
    }
}

/// 일반 주권의 호가가격단위(명세 7.4). 가격과 단위는 백만 배 한 정수다.
fn tick_size(price: i64) -> i64 {
    let won = match price / SCALE {
        ..2_000 => 1,
        2_000..5_000 => 5,
        5_000..20_000 => 10,
        20_000..50_000 => 50,
        50_000..200_000 => 100,
        200_000..500_000 => 500,
        _ => 1_000,
    };
    won * SCALE
}

/// 지정가로 낼 수 있는 가격인지 본다. 낼 수 없으면 바로 아래와 위의 유효한 가격을 돌려준다.
/// 가격을 대신 고치지는 않는다(결정 R16).
pub fn check_limit_price(price: i64) -> Result<(), [Option<i64>; 2]> {
    if price <= 0 {
        return Err([None, Some(SCALE)]);
    }
    let below = price - price % tick_size(price);
    if below == price {
        return Ok(());
    }
    // 아래 가격의 단위로 한 칸 올라간다. 단위가 바뀌는 경계에서도 바로 위 가격이 된다.
    Err([
        (below > 0).then_some(below),
        below.checked_add(tick_size(below)),
    ])
}

#[cfg(test)]
mod tests {
    use super::*;

    fn order(side: Side, price: i64, expires_at: i64) -> Order {
        Order {
            id: 1,
            side,
            shares: 10,
            filled: 0,
            reason: Reason::Strategy,
            limit: Some(LimitTerms {
                price: price * SCALE,
                expires_at,
            }),
            trigger: None,
            ordered_at: 0,
            signal_price: None,
            conditions: Vec::new(),
        }
    }

    fn bar(open: i64, high: i64, low: i64) -> Bar {
        let mut bar = Bar::new(60, 120);
        bar.set(Column::Open, Some(open * SCALE));
        bar.set(Column::High, Some(high * SCALE));
        bar.set(Column::Low, Some(low * SCALE));
        bar
    }

    #[test]
    fn a_limit_order_fills_only_when_the_price_passes() {
        // X04: 지정가 100원.
        let buy = order(Side::Buy, 100, 1_000);
        assert_eq!(
            buy.meet(&bar(98, 103, 97), false),
            Meeting::Fill(98 * SCALE)
        );
        assert_eq!(
            buy.meet(&bar(102, 103, 99), false),
            Meeting::Fill(100 * SCALE)
        );
        assert_eq!(buy.meet(&bar(102, 103, 100), false), Meeting::Wait);
        let sell = order(Side::Sell, 100, 1_000);
        assert_eq!(
            sell.meet(&bar(101, 103, 97), false),
            Meeting::Fill(101 * SCALE)
        );
        assert_eq!(
            sell.meet(&bar(98, 101, 97), false),
            Meeting::Fill(100 * SCALE)
        );
        assert_eq!(sell.meet(&bar(98, 100, 97), false), Meeting::Wait);
    }

    #[test]
    fn an_order_expires_at_the_start_of_a_bar_not_inside_it() {
        let expired = Meeting::Cancel(Unfilled::Expired);
        assert_eq!(
            order(Side::Buy, 100, 60).meet(&bar(98, 98, 98), false),
            expired
        );
        // 봉 안에서 만료되면 시가만 본다.
        let inside = order(Side::Buy, 100, 90);
        assert_eq!(
            inside.meet(&bar(98, 103, 97), false),
            Meeting::Fill(98 * SCALE)
        );
        assert_eq!(inside.meet(&bar(102, 103, 90), false), Meeting::Wait);
        assert!(inside.is_expired(120));
        // 봉이 끝나는 때 만료되면 그 봉의 저가까지 볼 수 있다.
        let at_close = order(Side::Buy, 100, 120);
        assert_eq!(
            at_close.meet(&bar(102, 103, 90), false),
            Meeting::Fill(100 * SCALE)
        );
    }

    #[test]
    fn trades_fill_a_limit_order_at_its_own_price_or_better() {
        let buy = order(Side::Buy, 100, 1_000);
        let meet = |won: i64, is_first| buy.meet_trade(won * SCALE, 70, is_first);
        assert_eq!(meet(98, true), Meeting::Fill(98 * SCALE));
        assert_eq!(meet(98, false), Meeting::Fill(100 * SCALE));
        assert_eq!(meet(100, false), Meeting::Wait);
        assert_eq!(meet(101, true), Meeting::Wait);
        assert_eq!(
            buy.meet_trade(98 * SCALE, 1_000, false),
            Meeting::Cancel(Unfilled::Expired)
        );
    }

    #[test]
    fn an_order_waits_until_the_market_closes() {
        let day = kst_midnight(20_000);
        let at = |hour: i64, minute: i64| day + hour * 3_600 + minute * 60;
        assert_eq!(find_expiry(at(9, 1), None), at(20, 0));
        assert_eq!(find_expiry(at(9, 1), Some(5)), at(9, 6));
        assert_eq!(find_expiry(at(19, 58), Some(5)), at(20, 0));
        assert_eq!(find_expiry(at(20, 0), None), at(20, 0));
        assert_eq!(find_expiry(at(21, 0), Some(5)), at(21, 0));
    }

    #[test]
    fn prices_off_the_tick_are_refused_with_their_neighbours() {
        let check = |won: i64| {
            check_limit_price(won * SCALE).map_err(|near| near.map(|price| price.unwrap() / SCALE))
        };
        // X14와 명세 7.4의 표.
        for (price, below, above) in [
            (10_001, 10_000, 10_010),
            (19_999, 19_990, 20_000),
            (70_140, 70_100, 70_200),
            (2_001, 2_000, 2_005),
            (4_999, 4_995, 5_000),
            (5_001, 5_000, 5_010),
            (20_001, 20_000, 20_050),
            (49_999, 49_950, 50_000),
            (50_001, 50_000, 50_100),
            (199_999, 199_900, 200_000),
            (200_001, 200_000, 200_500),
            (499_999, 499_500, 500_000),
            (500_001, 500_000, 501_000),
        ] {
            assert_eq!(check(price), Err([below, above]), "{price}");
        }
        for price in [
            1, 1_999, 2_000, 4_995, 5_000, 10_000, 19_990, 20_000, 49_950, 50_000, 199_900,
            200_000, 499_500, 500_000, 1_000_000,
        ] {
            assert_eq!(check(price), Ok(()), "{price}");
        }
        assert_eq!(
            check_limit_price(1_999_500_000),
            Err([Some(1_999 * SCALE), Some(2_000 * SCALE)])
        );
        assert_eq!(check_limit_price(500_000), Err([None, Some(SCALE)]));
        assert_eq!(check_limit_price(0), Err([None, Some(SCALE)]));
    }

    #[test]
    fn a_session_is_a_day_split_at_nine() {
        let day = kst_midnight(20_000);
        let at = |hour: i64, minute: i64| Session::at(day + hour * 3_600 + minute * 60);
        assert_eq!(at(8, 0), at(8, 59));
        assert_ne!(at(8, 59), at(9, 0));
        assert_eq!(at(9, 0), at(19, 59));
        assert_ne!(at(9, 0), Session::at(day + 33 * 3_600));
    }
}
