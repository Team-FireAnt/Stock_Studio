//! 원문에 쓰는 이름만 바꾼다. 모듈에 저장하는 이름과 데이터 열은 그대로 둔다.
use alchemy_module::Field;

pub fn source_name(field: Field) -> Option<&'static str> {
    Some(match field {
        Field::TradedValue => "value",
        Field::PrevDayClose => "last.close",
        Field::DayOpen => "day.open",
        Field::DayHigh => "day.high",
        Field::DayLow => "day.low",
        Field::DayVolume => "day.volume",
        Field::DayTradedValue => "day.value",
        Field::BarOpenTime => "bar.start",
        Field::BarCloseTime => "bar.end",
        Field::StockTicker => "stock.code",
        Field::LeaderTicker => "leader.code",
        Field::PositionShares => "my.shares",
        Field::PositionEntryPrice => "my.avg_price",
        Field::PositionReturnPct => "my.ratio",
        Field::FillBuyShares => "fill.buy_qty",
        Field::FillSellShares => "fill.sell_qty",
        Field::ChangePct | Field::LeaderChangePct => return None,
        _ => field.name(),
    })
}

pub fn find(name: &str) -> Option<Field> {
    Field::ALL
        .iter()
        .copied()
        .find(|field| source_name(*field) == Some(name))
}

#[test]
fn source_fields_round_trip() {
    for &field in Field::ALL {
        if let Some(name) = source_name(field) {
            assert_eq!(find(name), Some(field));
        }
    }
}
