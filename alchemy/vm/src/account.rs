//! 백테스트에 쓰는 계좌. 여러 종목이 한 계좌의 돈을 함께 쓴다.

use crate::engine::SCALE;
use crate::module::Result;

const PERCENT: i128 = 100;

/// 사고팔 때마다 내는 비율. 0.015%면 0.015를 백만 배 한 15000이다.
#[derive(Clone, Copy, Default)]
pub struct Costs {
    /// 살 때와 팔 때 각각 낸다.
    pub fee_pct: i64,
    /// 팔 때만 낸다.
    pub tax_pct: i64,
}

/// 금액은 모두 VM처럼 백만 배 한 정수다.
#[derive(Default)]
pub struct Account {
    /// 남은 현금. `None`이면 돈을 따지지 않는다.
    cash: Option<i128>,
    costs: Costs,
}

impl Account {
    pub fn new(cash: i64, costs: Costs) -> Self {
        Self {
            cash: Some(cash.into()),
            costs,
        }
    }

    pub fn cash(&self) -> Option<i128> {
        self.cash
    }

    /// 산 금액과 수수료를 내고 수수료를 돌려준다. 돈이 모자라면 아무것도 내지 않고 `None`이다.
    pub(crate) fn pay(&mut self, amount: i128) -> Result<Option<i64>> {
        let fee = calculate_cost(amount, self.costs.fee_pct)?;
        let total = amount + i128::from(fee);
        if let Some(cash) = &mut self.cash {
            if *cash < total {
                return Ok(None);
            }
            *cash -= total;
        }
        Ok(Some(fee))
    }

    /// 판 금액에서 수수료와 세금을 떼고 받는다. 뗀 수수료와 세금을 돌려준다.
    pub(crate) fn receive(&mut self, amount: i128) -> Result<(i64, i64)> {
        let fee = calculate_cost(amount, self.costs.fee_pct)?;
        let tax = calculate_cost(amount, self.costs.tax_pct)?;
        if let Some(cash) = &mut self.cash {
            *cash += amount - i128::from(fee) - i128::from(tax);
        }
        Ok((fee, tax))
    }
}

/// 1원이 안 되는 돈은 버린다.
fn calculate_cost(amount: i128, pct: i64) -> Result<i64> {
    let won = amount * i128::from(pct) / (PERCENT * SCALE * SCALE);
    i64::try_from(won * SCALE).map_err(|_| "E_RANGE: 수치 범위를 초과했습니다.".into())
}
