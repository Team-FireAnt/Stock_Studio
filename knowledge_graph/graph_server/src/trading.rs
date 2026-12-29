//! 회사의 거래가 끊긴 기간. 화면에 줄 답에서만 쓴다.
//!
//! 표는 `knowledge_graph/trading/`이 하루에 두 번 새로 쓴다.

use std::collections::HashMap;

/// `closed_at`부터 `reopened_at` 직전까지 거래가 없다. 시각은 Unix 초다.
pub struct TradingGap {
    pub stock: String,
    pub closed_at: i64,
    /// `None`이면 아직 다시 열리지 않았다.
    pub reopened_at: Option<i64>,
}

#[derive(Default)]
pub struct TradingGaps {
    by_stock: HashMap<String, Vec<TradingGap>>,
}

impl TradingGaps {
    pub fn new(gaps: impl IntoIterator<Item = TradingGap>) -> Self {
        let mut by_stock: HashMap<_, Vec<_>> = HashMap::new();
        for gap in gaps {
            by_stock.entry(gap.stock.clone()).or_default().push(gap);
        }
        Self { by_stock }
    }

    /// 기록이 없는 회사는 계속 거래된 것으로 본다.
    pub fn is_trading(&self, stock: &str, at: i64) -> bool {
        let mut gaps = self.by_stock.get(stock).into_iter().flatten();
        !gaps.any(|gap| gap.closed_at <= at && gap.reopened_at.is_none_or(|reopened| at < reopened))
    }
}
