//! 봉 하나에 담긴 입력이다. 열마다 자리를 정해 두어 봉마다 이름으로 찾지 않는다.
//!
//! 값은 모두 `i64` 하나다. 수는 백만 배 한 정수, 시각은 Unix 초, 참과 거짓은 1과 0, 글자는 `Texts`가 매긴 번호,
//! 종목 목록은 `pack_relation`으로 줄인 수다.

use std::collections::{HashMap, HashSet};

use alchemy_module::fixed::SCALE;

/// 열의 칸을 읽고 확인하는 방법(명세 10.3).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Form {
    /// 0보다 큰 가격.
    Price,
    /// 0 이상의 수.
    Amount,
    /// 0 이상의 정수.
    Count,
    Time,
    Flag,
    Text,
    Relation,
    /// 시세 표에는 없고 매매 기록에서 셈하는 값(결정 R21).
    Fill,
}

macro_rules! define_columns {
    ($($variant:ident = $name:literal: $form:ident;)*) => {
        #[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
        pub enum Column {
            $($variant),*
        }

        impl Column {
            pub const ALL: &'static [Self] = &[$(Self::$variant),*];

            pub fn name(self) -> &'static str {
                match self {
                    $(Self::$variant => $name),*
                }
            }

            pub fn form(self) -> Form {
                match self {
                    $(Self::$variant => Form::$form),*
                }
            }
        }

        const COLUMN_COUNT: usize = [$(Column::$variant),*].len();
    };
}

define_columns! {
    Open = "open": Price;
    High = "high": Price;
    Low = "low": Price;
    Close = "close": Price;
    Volume = "volume": Count;
    TradedValue = "traded_value": Amount;
    PrevDayClose = "prev_day_close": Amount;
    ReferencePrice = "reference_price": Amount;
    DayOpen = "day_open": Amount;
    DayHigh = "day_high": Amount;
    DayLow = "day_low": Amount;
    DayVolume = "day_volume": Count;
    DayTradedValue = "day_traded_value": Amount;
    BarOpenTime = "bar_open_time": Time;
    StockTicker = "stock.ticker": Text;
    StockExchange = "stock.exchange": Text;
    MarketName = "market.name": Text;
    SidecarDirection = "market.sidecar.direction": Text;
    ViActive = "stock.vi.active": Flag;
    ViStarted = "stock.vi.started": Flag;
    ViEnded = "stock.vi.ended": Flag;
    SidecarStarted = "market.sidecar.started": Flag;
    SidecarEnded = "market.sidecar.ended": Flag;
    LeaderTicker = "leader.ticker": Text;
    LeaderClose = "leader.close": Price;
    LeaderPrevDayClose = "leader.prev_day_close": Amount;
    LeaderSuppliers = "leader.suppliers": Relation;
    LeaderCustomers = "leader.customers": Relation;
    FillBuyShares = "fill.buy_shares": Fill;
    FillSellShares = "fill.sell_shares": Fill;
    FillBuyPrice = "fill.buy_price": Fill;
    FillSellPrice = "fill.sell_price": Fill;
}

impl Column {
    pub fn find(name: &str) -> Option<Self> {
        Self::ALL
            .iter()
            .copied()
            .find(|column| column.name() == name)
    }

    /// 수로 읽은 칸이 이 열에 들어갈 수 있는 값인지 본다. 틀리면 까닭을 돌려준다.
    pub fn check_number(self, value: i64) -> Result<(), &'static str> {
        match self.form() {
            Form::Price if value <= 0 => Err("0보다 큰 가격이 필요합니다."),
            Form::Amount | Form::Count if value < 0 => Err("음수는 넣을 수 없습니다."),
            Form::Count if value % SCALE != 0 => Err("주 수는 정수여야 합니다."),
            _ => Ok(()),
        }
    }
}

/// 봉 하나. 넣지 않은 열은 모름이다.
#[derive(Debug, Clone)]
pub struct Bar {
    pub close_time: i64,
    /// 봉이 시작한 시각. 장의 첫 봉, 지정가의 만료, 거래정지를 판단할 때 쓴다.
    pub open_time: i64,
    values: [i64; COLUMN_COUNT],
    known: u64,
}

impl Bar {
    pub fn new(open_time: i64, close_time: i64) -> Self {
        Self {
            close_time,
            open_time,
            values: [0; COLUMN_COUNT],
            known: 0,
        }
    }

    #[inline]
    pub fn get(&self, column: Column) -> Option<i64> {
        let index = column as usize;
        (self.known >> index & 1 == 1).then_some(self.values[index])
    }

    #[inline]
    pub fn set(&mut self, column: Column, value: Option<i64>) {
        let index = column as usize;
        match value {
            Some(value) => {
                self.values[index] = value;
                self.known |= 1 << index;
            }
            None => self.known &= !(1 << index),
        }
    }
}

/// 글자를 번호로 바꾼다. 전략은 글자가 같은지만 보므로 번호로 견주면 충분하다.
#[derive(Debug, Clone, Default)]
pub struct Texts {
    ids: HashMap<Box<str>, i64>,
}

impl Texts {
    pub fn id(&mut self, text: &str) -> i64 {
        if let Some(id) = self.ids.get(text) {
            return *id;
        }
        let id = self.ids.len() as i64;
        self.ids.insert(text.into(), id);
        id
    }
}

/// 종목 목록에서 전략이 묻는 것은 평가 종목이 들었는지와 몇 종목인지뿐이다. 그 둘만 남긴다.
/// 같은 종목이 두 번 있으면 한 번만 센다.
pub fn pack_relation<'a>(codes: impl Iterator<Item = &'a str>, stock: Option<&str>) -> i64 {
    let codes = codes.collect::<HashSet<_>>();
    let is_member = stock.is_some_and(|stock| codes.contains(stock));
    codes.len() as i64 * 2 + i64::from(is_member)
}

#[inline]
pub fn relation_has_stock(relation: i64) -> bool {
    relation & 1 == 1
}

#[inline]
pub fn relation_size(relation: i64) -> i64 {
    relation >> 1
}

#[cfg(test)]
mod tests {
    use alchemy_module::Field;

    use super::*;

    #[test]
    fn every_input_of_a_field_has_a_column() {
        for name in Field::ALL.iter().flat_map(|field| field.columns()) {
            let has_column = *name == "bar_close_time" || Column::find(name).is_some();
            assert!(has_column, "{name}");
        }
        assert!(Column::ALL.len() <= 64, "known의 비트보다 열이 많다");
    }

    #[test]
    fn unknown_is_not_zero() {
        let mut bar = Bar::new(0, 60);
        assert_eq!(bar.get(Column::Close), None);
        bar.set(Column::Close, Some(0));
        assert_eq!(bar.get(Column::Close), Some(0));
        bar.set(Column::Close, None);
        assert_eq!(bar.get(Column::Close), None);
    }

    #[test]
    fn a_relation_counts_each_stock_once() {
        let codes = ["990020", "990020", "990030"];
        let relation = pack_relation(codes.into_iter(), Some("990020"));
        assert!(relation_has_stock(relation));
        assert_eq!(relation_size(relation), 2);
        let relation = pack_relation([].into_iter(), Some("990020"));
        assert!(!relation_has_stock(relation));
        assert_eq!(relation_size(relation), 0);
    }
}
