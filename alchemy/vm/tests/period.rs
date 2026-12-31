//! 켠 뒤부터만 사고파는 것(`--trade-from`)과 봉마다 조건 값을 남기는 것(`--trace`)을 확인한다.

use std::process::{Command, Output};

use serde_json::{json, Value};

const STRATEGY: &str = "guard { stop_loss = 30% }
on candle(1m) {
    average = sma(close, 2)
    signal jumped = close > 150원
    if close > average and close > close[1] { buy(5주) }
    if close < average { sell(5주) }
}
";
/// A는 60초와 180초, 240초에 조건이 맞는다. 60초는 그날 첫 봉이라 평균이 없다.
const BARS: [(i64, &str, i64, i64); 8] = [
    (60, "A", 100, 100),
    (120, "A", 100, 110),
    (120, "B", 100, 100),
    (180, "A", 110, 120),
    (180, "B", 100, 110),
    (240, "A", 130, 156),
    (300, "A", 150, 140),
    (360, "A", 140, 130),
];

fn execute(name: &str, options: &[&str]) -> Output {
    let folder = std::env::temp_dir();
    let strategy = folder.join(format!("alchemy-period-{name}-{}.alc", std::process::id()));
    let prices = strategy.with_extension("tsv");
    let rows = BARS.map(|(time, code, open, close)| format!("{time}\t{code}\t{open}\t{close}\n"));
    let text = format!(
        "bar_close_time\tstock.ticker\topen\tclose\n{}",
        rows.concat()
    );
    std::fs::write(&strategy, STRATEGY).unwrap();
    std::fs::write(&prices, text).unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_alchemy-vm"))
        .args([&strategy, &prices])
        .args(["--json", "--cash", "1000000"])
        .args(options)
        .output()
        .unwrap();
    std::fs::remove_file(strategy).unwrap();
    std::fs::remove_file(prices).unwrap();
    output
}

fn run(name: &str, options: &[&str]) -> Value {
    let output = execute(name, options);
    let result = serde_json::from_slice::<Value>(&output.stdout).unwrap();
    assert_eq!(result["ok"], true, "{result}");
    result
}

/// 종목 A의 체결마다 방향과 체결 가격을 뽑는다.
fn pick_fills(result: &Value) -> Value {
    let fills = result["fills"].as_array().unwrap().iter();
    fills
        .filter(|fill| fill["code"] == "A")
        .map(|fill| json!([fill["side"], fill["price"]]))
        .collect()
}

#[test]
fn orders_only_after_the_strategy_is_turned_on() {
    let all = run("all", &[]);
    assert_eq!(pick_fills(&all), json!([["buy", 110], ["sell", 140]]));

    // 180초에 끝난 봉부터 주문한다. 평균은 그 전 봉까지 써서 바로 계산된다.
    let late = run("late", &["--trade-from", "180"]);
    assert_eq!(pick_fills(&late), json!([["buy", 130], ["sell", 140]]));
    assert_eq!(late["fills"][0]["conditions"][0]["right"], 115);
    let early_blocks = late["unfilled"].as_array().unwrap().iter();
    assert_eq!(early_blocks.filter(|order| order["code"] == "A").count(), 0);

    let never = run("never", &["--trade-from", "1000"]);
    assert_eq!(
        (&never["fills"], &never["unfilled"]),
        (&json!([]), &json!([]))
    );
    assert_eq!(never["signals"], all["signals"]);
}

#[test]
fn trace_has_every_condition_of_the_requested_bars() {
    let result = run("trace", &["--trace", "A", "180", "300"]);
    let trace = result["trace"].as_array().unwrap();
    let times = trace
        .iter()
        .map(|bar| bar["bar_close_time"].as_str().unwrap())
        .collect::<Vec<_>>();
    assert_eq!(
        times,
        [
            "1970-01-01T09:03:00+09:00",
            "1970-01-01T09:04:00+09:00",
            "1970-01-01T09:05:00+09:00"
        ]
    );
    // `and`의 앞이 거짓이어도 뒤의 값을 준다. 앞의 봉도 이 봉의 바로 앞이어야 한다.
    assert_eq!(
        trace[2],
        json!({
            "bar_close_time": "1970-01-01T09:05:00+09:00",
            "conditions": [
                { "text": "close > 150원", "left": 140, "right": 150, "unit": "원", "passed": false },
                { "text": "close > average", "left": 140, "right": 148, "unit": "원", "passed": false },
                { "text": "close > close[1]", "left": 140, "right": 156, "unit": "원", "passed": false },
                { "text": "close < average", "left": 140, "right": 148, "unit": "원", "passed": true }
            ],
            "position": { "shares": 5, "avg_entry_price": 110, "return_pct": 27.2727 }
        })
    );
    // 체결된 봉에서는 산 뒤의 보유 주식을 준다.
    assert_eq!(trace[0]["position"]["shares"], 5);
}

#[test]
fn trace_does_not_change_the_trades() {
    let mut traced = run("same", &["--trace", "A", "0", "9999"]);
    assert_eq!(traced["trace"].as_array().unwrap().len(), 6);
    assert_eq!(
        traced["trace"][0]["position"],
        json!({ "shares": 0, "avg_entry_price": null, "return_pct": null })
    );
    traced["trace"] = json!([]);
    assert_eq!(traced, run("plain", &[]));
}

#[test]
fn wrong_times_are_rejected() {
    for options in [
        &["--trade-from", "2026-12-29"][..],
        &["--trade-from"],
        &["--trace", "A", "60"],
        &["--trace", "A", "300", "60"],
    ] {
        assert!(!execute("wrong", options).status.success(), "{options:?}");
    }
}
