//! 보유와 현금이다(명세 5.6, 5.7). 돈은 백만 배 한 정수로 세고, 수수료와 세금만 원 미만을 버린다.

use alchemy_module::fixed::{change_ratio, round_div, SCALE};

use crate::calculator::Cell;

const WON: i128 = SCALE as i128;

/// 퍼센트를 백만 배 한 정수. 0.015%는 15,000이다.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct Costs {
    pub fee_pct: i64,
    pub tax_pct: i64,
}

/// 여러 종목이 함께 쓰는 돈.
#[derive(Debug, Clone, Default)]
pub struct Account {
    /// 없으면 현금을 따지지 않고 적힌 수량대로 산다.
    cash: Option<i128>,
    costs: Costs,
}

impl Account {
    pub fn new(cash: Option<i64>, costs: Costs) -> Self {
        Self {
            cash: cash.map(i128::from),
            costs,
        }
    }

    pub fn cash(&self) -> Option<i128> {
        self.cash
    }

    /// 살 돈과 수수료를 내고 수수료를 돌려준다. 모자라면 아무것도 내지 않고 `None`이다.
    pub fn pay(&mut self, amount: i128) -> Option<i128> {
        let fee = take_percent(amount, self.costs.fee_pct);
        if let Some(cash) = &mut self.cash {
            if *cash < amount + fee {
                return None;
            }
            *cash -= amount + fee;
        }
        Some(fee)
    }

    /// 판 돈을 받고 낸 수수료와 세금을 돌려준다.
    pub fn receive(&mut self, amount: i128) -> (i128, i128) {
        let fee = take_percent(amount, self.costs.fee_pct);
        let tax = take_percent(amount, self.costs.tax_pct);
        if let Some(cash) = &mut self.cash {
            *cash += amount - fee - tax;
        }
        (fee, tax)
    }
}

/// 금액의 몇 퍼센트. 원 미만은 버린다.
fn take_percent(amount: i128, percent: i64) -> i128 {
    amount * i128::from(percent) / (100 * WON * WON) * WON
}

/// 종목 하나의 보유.
#[derive(Debug, Clone, Default)]
pub struct Holding {
    pub shares: i64,
    /// 가진 주식을 산 평균 가격. 없으면 `None`이다.
    pub entry_price: Option<i64>,
    /// 가진 주식을 산 값의 합. 나눠 산 가격의 평균을 어긋나지 않게 구한다.
    cost: i128,
    /// 살 때 낸 수수료 가운데 아직 손익에서 빼지 않은 것.
    buy_fee: i128,
}

impl Holding {
    /// 밖에서 알려 준 보유. 살 때 낸 수수료는 알 수 없어 0으로 둔다.
    pub fn given(shares: i64, entry_price: Option<i64>) -> Self {
        if shares <= 0 {
            return Self::default();
        }
        Self {
            shares,
            entry_price,
            cost: i128::from(entry_price.unwrap_or(0)) * i128::from(shares),
            buy_fee: 0,
        }
    }

    pub fn buy(&mut self, shares: i64, price: i64, fee: i128) {
        self.shares += shares;
        self.cost += i128::from(price) * i128::from(shares);
        self.buy_fee += fee;
        self.entry_price = round_div(self.cost, i128::from(self.shares)).ok();
    }

    /// `shares`주를 팔고 실현손익을 돌려준다. `shares`는 가진 수를 넘지 않아야 한다.
    pub fn sell(&mut self, shares: i64, price: i64, costs: i128) -> i128 {
        let sold = i128::from(shares);
        let entry = i128::from(self.entry_price.unwrap_or(0));
        let profit = (i128::from(price) - entry) * sold - costs - self.take_buy_fee(shares);
        let left = i128::from(self.shares - shares);
        self.cost = self.cost * left / i128::from(self.shares);
        self.shares -= shares;
        if self.shares == 0 {
            *self = Self::default();
        }
        profit
    }

    /// 살 때 낸 수수료 가운데 파는 주식의 몫. 1원이 안 되는 나머지는 마지막에 팔 때 모두 뺀다.
    fn take_buy_fee(&mut self, shares: i64) -> i128 {
        let share = if shares == self.shares {
            self.buy_fee
        } else {
            self.buy_fee * i128::from(shares) / i128::from(self.shares) / WON * WON
        };
        self.buy_fee -= share;
        share
    }

    /// (종가 − 진입가) ÷ 진입가. 가진 것이 없거나 종가를 모르면 모름이다.
    #[inline]
    pub fn return_ratio(&self, close: Option<i64>) -> Cell {
        match (self.entry_price, close) {
            (Some(entry), Some(close)) if entry > 0 => change_ratio(close, entry).into(),
            _ => Cell::Missing,
        }
    }

    /// 마지막 종가로 셈한 값. 종가를 한 번도 받지 못했으면 산 가격으로 셈한다.
    pub fn market_value(&self, last_close: Option<i64>) -> i128 {
        let price = last_close.or(self.entry_price).unwrap_or(0);
        i128::from(price) * i128::from(self.shares)
    }
}

/// 판 것의 누적(명세 5.7).
#[derive(Debug, Clone, Default)]
pub struct Sales {
    profit: i128,
    /// 판 주식을 사는 데 든 돈. 배분한 매수 수수료를 더한 값이다.
    basis: i128,
    /// 가진 주식이 매도로 0이 된 횟수.
    pub trade_count: i64,
}

impl Sales {
    /// `income`은 수수료와 세금을 빼고 받은 돈이다.
    pub fn add(&mut self, income: i128, profit: i128, is_closed: bool) {
        self.profit += profit;
        self.basis += income - profit;
        self.trade_count += i64::from(is_closed);
    }

    /// 판 것의 수익률(%). 아직 판 것이 없으면 `None`이다.
    pub fn return_pct(&self) -> Option<i64> {
        if self.basis <= 0 {
            return None;
        }
        round_div(self.profit * 100 * WON, self.basis).ok()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn returns_match_the_example_of_5_7() {
        let price = |won: i64| won * SCALE;
        let costs = Costs {
            fee_pct: 100_000,
            tax_pct: 200_000,
        };
        let mut account = Account::new(Some(price(20_000)), costs);
        let mut holding = Holding::default();
        let mut sales = Sales::default();

        let fee = account.pay(i128::from(price(100)) * 100).unwrap();
        assert_eq!(fee, 10 * WON);
        holding.buy(100, price(100), fee);

        let amount = i128::from(price(110)) * 40;
        let (fee, tax) = account.receive(amount);
        assert_eq!((fee, tax), (4 * WON, 8 * WON));
        let profit = holding.sell(40, price(110), fee + tax);
        sales.add(amount - fee - tax, profit, holding.shares == 0);

        assert_eq!(profit, 384 * WON);
        assert_eq!(sales.return_pct(), Some(9_590_410));
        assert_eq!(sales.trade_count, 0);
        assert_eq!(account.cash(), Some(14_378 * WON));
        assert_eq!(holding.return_ratio(Some(price(110))), Cell::Known(100_000));
        let equity = account.cash().unwrap() + holding.market_value(Some(price(110)));
        assert_eq!(equity, 20_978 * WON);
        // 남은 60주를 팔 때 매수 수수료의 나머지 6원을 모두 뺀다.
        assert_eq!(holding.sell(60, price(100), 0), -6 * WON);
        assert_eq!(holding.shares, 0);
        assert_eq!(holding.entry_price, None);
    }

    #[test]
    fn one_won_short_buys_nothing() {
        let costs = Costs {
            fee_pct: 100_000,
            tax_pct: 0,
        };
        // 1,000원 × 10주와 수수료 10원에서 1원이 모자란다(E05, X13).
        let amount = 10_000 * WON;
        let mut account = Account::new(Some(10_009 * SCALE), costs);
        assert_eq!(account.pay(amount), None);
        assert_eq!(account.cash(), Some(10_009 * WON));
        let mut account = Account::new(Some(10_010 * SCALE), costs);
        assert_eq!(account.pay(amount), Some(10 * WON));
        assert_eq!(account.cash(), Some(0));
    }

    #[test]
    fn shares_bought_in_parts_have_a_weighted_price() {
        let mut holding = Holding::default();
        holding.buy(10, 100 * SCALE, 0);
        holding.buy(30, 104 * SCALE, 0);
        assert_eq!(holding.entry_price, Some(103 * SCALE));
        holding.sell(20, 103 * SCALE, 0);
        assert_eq!(holding.entry_price, Some(103 * SCALE));
        holding.buy(20, 105 * SCALE, 0);
        assert_eq!(holding.entry_price, Some(104 * SCALE));
    }
}
