//! 코드에서 읽을 수 있는 이름의 사전이다(명세 3.5). 이름, 종류, 필요한 입력 열을 이 표에서만 정한다.

use crate::plan::Kind;

macro_rules! define_fields {
    ($($variant:ident = $name:literal: $kind:ident [$($column:literal),*];)*) => {
        #[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
        pub enum Field {
            $($variant),*
        }

        impl Field {
            pub const ALL: &'static [Self] = &[$(Self::$variant),*];

            pub fn name(self) -> &'static str {
                match self {
                    $(Self::$variant => $name),*
                }
            }

            pub fn kind(self) -> Kind {
                match self {
                    $(Self::$variant => Kind::$kind),*
                }
            }

            /// 이 값을 구하는 데 필요한 입력 열. 보유 상태와 매매 기록은 열이 아니라 따로 받는다.
            pub fn columns(self) -> &'static [&'static str] {
                match self {
                    $(Self::$variant => &[$($column),*]),*
                }
            }
        }
    };
}

define_fields! {
    Open = "open": Price ["open"];
    High = "high": Price ["high"];
    Low = "low": Price ["low"];
    Close = "close": Price ["close"];
    Volume = "volume": Quantity ["volume"];
    TradedValue = "traded_value": Money ["traded_value"];
    PrevDayClose = "prev_day_close": Price ["prev_day_close"];
    ReferencePrice = "reference_price": Price ["reference_price"];
    DayOpen = "day_open": Price ["day_open"];
    DayHigh = "day_high": Price ["day_high"];
    DayLow = "day_low": Price ["day_low"];
    DayVolume = "day_volume": Quantity ["day_volume"];
    DayTradedValue = "day_traded_value": Money ["day_traded_value"];
    BarOpenTime = "bar_open_time": Timestamp ["bar_open_time"];
    BarCloseTime = "bar_close_time": Timestamp ["bar_close_time"];
    ChangePct = "change_from_prev_close_pct": Ratio ["close", "prev_day_close"];
    Stock = "stock": Stock ["stock.ticker"];
    StockTicker = "stock.ticker": Text ["stock.ticker"];
    StockExchange = "stock.exchange": Text ["stock.exchange"];
    MarketName = "market.name": Text ["market.name"];
    SidecarDirection = "market.sidecar.direction": Text ["market.sidecar.direction"];
    ViActive = "stock.vi.active": Bool ["stock.vi.active"];
    ViStarted = "stock.vi.started": Event ["stock.vi.started"];
    ViEnded = "stock.vi.ended": Event ["stock.vi.ended"];
    SidecarStarted = "market.sidecar.started": Event ["market.sidecar.started"];
    SidecarEnded = "market.sidecar.ended": Event ["market.sidecar.ended"];
    // 기준 종목의 코드는 소스에 적혀 있어 열이 필요 없다(결정 R20).
    LeaderTicker = "leader.ticker": Text [];
    LeaderClose = "leader.close": Price ["leader.close"];
    LeaderChangePct = "leader.change_from_prev_close_pct": Ratio
        ["leader.close", "leader.prev_day_close"];
    LeaderSuppliers = "leader.suppliers": StockSet ["leader.suppliers"];
    LeaderCustomers = "leader.customers": StockSet ["leader.customers"];
    PositionShares = "position.shares": Quantity [];
    PositionEntryPrice = "position.avg_entry_price": Price [];
    PositionReturnPct = "position.return_pct": Ratio ["close"];
    FillBuyShares = "fill.buy_shares": Quantity [];
    FillSellShares = "fill.sell_shares": Quantity [];
    FillBuyPrice = "fill.buy_price": Price [];
    FillSellPrice = "fill.sell_price": Price [];
}

impl Field {
    pub fn find(name: &str) -> Option<Self> {
        Self::ALL.iter().copied().find(|field| field.name() == name)
    }

    pub fn is_leader(self) -> bool {
        self.name().starts_with("leader.")
    }

    pub fn is_relation(self) -> bool {
        self.kind() == Kind::StockSet
    }

    pub fn is_position(self) -> bool {
        self.name().starts_with("position.")
    }

    pub fn is_fill(self) -> bool {
        self.name().starts_with("fill.")
    }

    /// 하루마다 새로 시작하는 입력. 이 값을 읽는 코드에는 그날의 첫 봉부터 넣는다(결정 R23).
    pub fn restarts_every_day(self) -> bool {
        self.columns()
            .iter()
            .any(|column| column.ends_with("prev_day_close") || column.starts_with("day_"))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_name_is_unique_and_found() {
        for field in Field::ALL {
            assert_eq!(Field::find(field.name()), Some(*field));
        }
        assert_eq!(Field::find("leader.prev_day_close"), None);
        assert_eq!(Field::find("leader.contract.signed"), None);
    }

    #[test]
    fn daily_inputs_are_known() {
        let daily = Field::ALL
            .iter()
            .filter(|field| field.restarts_every_day())
            .map(|field| field.name())
            .collect::<Vec<_>>();
        assert_eq!(
            daily,
            [
                "prev_day_close",
                "day_open",
                "day_high",
                "day_low",
                "day_volume",
                "day_traded_value",
                "change_from_prev_close_pct",
                "leader.change_from_prev_close_pct",
            ]
        );
    }
}
