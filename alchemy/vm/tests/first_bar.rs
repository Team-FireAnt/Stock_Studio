//! 프리장과 정규장의 첫 봉에서는 사지 않고, 주문을 낸 봉의 가격이 결과에 남는지 확인한다.

use std::process::Command;

use serde_json::{json, Value};

const DAY: i64 = 24 * 60 * 60;
/// 1970-01-01 15:30 (한국 시각)
const MARKET_CLOSE: i64 = 23_400;

/// `(봉이 끝난 시각, 종목, 시가, 종가)`로 백테스트한다. 종가가 200원 이상이면 사고, 120원 이하면 판다.
fn run(name: &str, period: &str, bars: &[(i64, &str, i64, i64)]) -> Value {
    let folder = std::env::temp_dir();
    let strategy = folder.join(format!("alchemy-first-{name}-{}.alc", std::process::id()));
    let prices = strategy.with_extension("tsv");
    let source = format!(
        "guard {{ stop_loss = 30% }}
on candle({period}) {{
    if close >= 200원 {{ buy(5주) }}
    if close <= 120원 {{ sell(5주) }}
}}
"
    );
    let rows = bars
        .iter()
        .map(|(time, code, open, close)| format!("{time}\t{code}\t{open}\t{close}\n"));
    let text = format!(
        "bar_close_time\tstock.ticker\topen\tclose\n{}",
        rows.collect::<String>()
    );
    std::fs::write(&strategy, source).unwrap();
    std::fs::write(&prices, text).unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_alchemy-vm"))
        .args([&strategy, &prices])
        .args(["--json", "--cash", "1000000"])
        .output()
        .unwrap();
    std::fs::remove_file(strategy).unwrap();
    std::fs::remove_file(prices).unwrap();
    let result = serde_json::from_slice::<Value>(&output.stdout).unwrap();
    assert_eq!(result["ok"], true, "{result}");
    result
}

/// 주문마다 종목, 방향, 주문 봉의 종가, 그리고 `field`의 값을 뽑는다.
fn pick(items: &Value, field: &str) -> Value {
    let items = items.as_array().unwrap().iter();
    items
        .map(|item| {
            json!([
                item["code"],
                item["side"],
                item["signal_price"],
                item[field]
            ])
        })
        .collect()
}

#[test]
fn first_bar_of_each_stock_does_not_buy() {
    let result = run(
        "stocks",
        "1m",
        &[
            (60, "A", 200, 200),
            (120, "A", 200, 210),
            (120, "B", 200, 220),
            (180, "A", 215, 215),
            (180, "B", 230, 150),
        ],
    );
    assert_eq!(
        pick(&result["unfilled"], "reason"),
        json!([
            ["A", "buy", 200, "first_bar"],
            ["B", "buy", 220, "first_bar"]
        ])
    );
    assert_eq!(
        pick(&result["fills"], "price"),
        json!([["A", "buy", 210, 215]])
    );
}

#[test]
fn premarket_and_regular_market_each_have_a_first_bar() {
    // 0초가 09:00이므로 그 전에 끝난 봉은 프리장이다.
    let result = run(
        "premarket",
        "1m",
        &[
            (-3540, "A", 200, 200),
            (-600, "A", 200, 210),
            (60, "A", 260, 250),
            (120, "A", 255, 255),
            (180, "A", 256, 256),
        ],
    );
    // 프리장 첫 봉, 프리장에서 내서 09:00에 체결될 주문, 정규장 첫 봉에서 낸 주문을 모두 막는다.
    assert_eq!(
        pick(&result["unfilled"], "reason"),
        json!([
            ["A", "buy", 200, "first_bar"],
            ["A", "buy", 210, "first_bar"],
            ["A", "buy", 250, "first_bar"]
        ])
    );
    assert_eq!(
        pick(&result["fills"], "price"),
        json!([["A", "buy", 255, 256]])
    );
}

#[test]
fn buy_order_does_not_wait_overnight() {
    let result = run(
        "buy",
        "1m",
        &[
            (MARKET_CLOSE - 60, "A", 150, 150),
            (MARKET_CLOSE, "A", 200, 200),
            (DAY + 60, "A", 260, 150),
            (DAY + 120, "A", 150, 150),
        ],
    );
    assert_eq!(
        pick(&result["unfilled"], "reason"),
        json!([["A", "buy", 200, "first_bar"]])
    );
    assert_eq!(result["fills"], json!([]));
}

#[test]
fn sell_orders_still_fill_on_the_first_bar() {
    let bars = |last_close| {
        [
            (MARKET_CLOSE - 120, "A", 150, 150),
            (MARKET_CLOSE - 60, "A", 200, 200),
            (MARKET_CLOSE, "A", 150, last_close),
            (DAY + 60, "A", 110, 100),
            (DAY + 120, "A", 90, 90),
        ]
    };
    // 전날 마지막 봉에서 판 주문은 다음 날 첫 봉에서 체결된다.
    let result = run("sell", "1m", &bars(120));
    assert_eq!(
        pick(&result["fills"], "price"),
        json!([["A", "buy", 200, 150], ["A", "sell", 120, 110]])
    );
    // 첫 봉에서 손절해도 그대로 판다.
    let result = run("stop", "1m", &bars(150));
    let sale = &result["fills"][1];
    assert_eq!(sale["reason"], "stop_loss");
    assert_eq!(
        (&sale["signal_price"], &sale["price"]),
        (&json!(100), &json!(90))
    );
}

#[test]
fn daily_bars_can_buy() {
    let result = run(
        "daily",
        "1440m",
        &[(DAY, "A", 200, 200), (DAY * 2, "A", 210, 210)],
    );
    assert_eq!(
        pick(&result["fills"], "price"),
        json!([["A", "buy", 200, 210]])
    );
}
