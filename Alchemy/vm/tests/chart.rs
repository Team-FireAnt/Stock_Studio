//! 차트 전략과 그림(결정 R08·R21, 명세 3.9·4.10, 13.10의 X19·X21).

mod common;

use alchemy_vm::browser;
use common::{at, list, only, open_close, replay, replay_json, table, OPEN};

const LINES: &str = "    average = sma(close, 2)
    draw(average, \"red\")
    signal above = close > average
    mark(close > average, \"up\", \"yellow\", \"star\", low)
    line(100원, \"#123abc\")
";

#[test]
fn a_chart_draws_the_same_as_a_trade_and_never_orders() {
    // X19
    let chart = format!("chart\non candle(1m) {{\n{LINES}}}\n");
    let trade = format!(
        "trade\nguard {{ stop_loss = 3% }}\non candle(1m) {{\n{LINES}    if COND {{ buy(10주) }}\n}}\n"
    )
    .replace("COND", "close > average");
    let bars = open_close(&[(100, 100), (100, 103), (102, 101), (101, 105), (105, 106)]);
    let run = |source: &str| replay_json(source, &bars, &["--cash", "100000"]);
    let (chart, trade) = (run(&chart), run(&trade));
    for name in ["plots", "signals", "markers", "hlines"] {
        assert_eq!(at(&chart, name), at(&trade, name));
        assert_ne!(at(&chart, name), "[]");
    }
    let names = [
        "kind",
        "fills",
        "unfilled",
        "equity",
        "trade_count",
        "return_pct",
    ];
    let show = |report: &str| names.map(|name| at(report, name));
    assert_eq!(show(&chart), ["chart", "[]", "[]", "[]", "0", "null"]);
    assert_eq!(at(&trade, "kind"), "trade");
    assert_eq!(list(&trade, "fills", "side shares price"), ["buy 10 102"]);
    assert_eq!(list(&trade, "equity", "value").len(), 5);
}

#[test]
fn styles_become_colours_and_shapes() {
    let source = "on candle(1m) {
    draw(close)
    average = sma(close, 2)
    draw(average, \"blue\")
    line(100원)
    mark(close > open, \"up\")
    mark(close > open, \"down\", \"red\", \"down\", high)
    spread = high - low
    panel(\"width\") {
        draw(spread, \"#00ff00\")
        line(1원, \"gray\")
    }
}
";
    let lines = replay(source, &open_close(&[(100, 101), (101, 99)]));
    assert_eq!(
        lines,
        [
            "1 plot close 101",
            "1 plot average null #1E88E5 ",
            "1 hline 100  ",
            "1 marker up  circle",
            "1 marker down #E53935 down 101",
            "1 plot spread 1 #00FF00 width",
            "1 hline 1 #757575 width",
            "2 plot close 99",
            "2 plot average 100 #1E88E5 ",
            "2 plot spread 2 #00FF00 width",
        ]
    );
}

#[test]
fn drawings_can_be_left_out_without_changing_the_trades() {
    // I02
    let source = format!(
        "guard {{ stop_loss = 3% }}\non candle(1m) {{\n{LINES}    if close > average {{ buy(10주) }}\n    if close < average {{ sell(5주) }}\n}}\n"
    );
    let bars = [
        (100, 100),
        (100, 103),
        (102, 101),
        (101, 95),
        (95, 106),
        (106, 107),
        (107, 104),
    ];
    let bars = open_close(&bars);
    let trace = [
        &["--trace", common::STOCK, "0", "9999999999"][..],
        &["--cash", "100000"],
    ]
    .concat();
    let whole = replay_json(&source, &bars, &trace);
    let bare = replay_json(&source, &bars, &["--no-drawings", "--cash", "100000"]);
    for name in [
        "fills",
        "unfilled",
        "signals",
        "equity",
        "return_pct",
        "trade_count",
    ] {
        assert_eq!(at(&whole, name), at(&bare, name));
        assert_ne!(at(&whole, name), "[]");
    }
    for name in ["plots", "markers", "hlines", "trace"] {
        assert_eq!(at(&bare, name), "[]");
        assert_ne!(at(&whole, name), "[]");
    }
    assert_eq!(list(&whole, "trace", "bar_close_time").len(), 7);
}

/// 매매 기록 네 칸을 5분봉 두 개로 본다.
fn read_trades(orders: &str) -> Vec<f64> {
    let source = "chart
on candle(5m) {
    draw(fill.buy_qty)
    draw(fill.buy_price)
    draw(fill.sell_qty)
    draw(fill.sell_price)
}
";
    let source = source.replace('\n', "\\n");
    let (first, second) = (OPEN + 300, OPEN + 600);
    let request = format!(
        r#"{{"source":"{source}","code":"990010","bars":[{{"code":"990010","interval":"5m","columns":["t"],"rows":[[{first}],[{second}]]}}],"orders":{orders}}}"#
    );
    let answer = browser::evaluate(&request);
    assert_eq!(at(&answer.json, "errors"), "[]");
    answer.values
}

#[test]
fn trades_are_read_by_the_bar_that_holds_them() {
    // X21. 봉이 시작한 순간의 체결은 앞의 봉의 것이고, 끝난 순간의 체결은 이 봉의 것이다.
    let order = |side: &str, shares: i64, price: i64, second: i64| {
        let time = OPEN + second;
        format!(
            r#"{{"code":"990010","side":"{side}","shares":{shares},"price":{price},"filled_t":{time}}}"#
        )
    };
    let orders = [
        order("buy", 10, 100, 60),
        order("buy", 30, 104, 300),
        order("sell", 7, 999, 0),
    ];
    let values = read_trades(&format!("[{}]", orders.join(",")));
    let expected = [40.0, 0.0, 103.0, f64::NAN, 0.0, 0.0, f64::NAN, f64::NAN];
    assert!(is_same(&values, &expected), "{values:?}");
    // 빈 배열은 확인한 없음이고, null은 모름이다.
    let none = [0.0, 0.0, f64::NAN, f64::NAN, 0.0, 0.0, f64::NAN, f64::NAN];
    assert!(is_same(&read_trades("[]"), &none));
    assert!(is_same(&read_trades("null"), &[f64::NAN; 8]));
}

fn is_same(left: &[f64], right: &[f64]) -> bool {
    let is_same = |(a, b): (&f64, &f64)| a == b || (a.is_nan() && b.is_nan());
    left.len() == right.len() && left.iter().zip(right).all(is_same)
}

#[test]
fn a_file_has_no_trade_records() {
    // 봉 파일에는 매매 기록이 없다. 0주가 아니라 모름이다.
    let source = "on candle(1m) {\n    bought_qty = fill.buy_qty\n    draw(bought_qty)\n    signal bought = bought_qty > 0주\n    signal not_bought = not bought_qty > 0주\n}\n";
    let lines = replay(source, &table("bar_close_time", &["1", "2"]));
    assert_eq!(lines, ["1 plot bought_qty null", "2 plot bought_qty null"]);
    // 표식의 가격을 몰라도 표식은 남는다. 가격 자리만 비운다.
    let source = "on candle(1m) {\n    mark(close > open, \"up\", \"\", \"\", close[1])\n}\n";
    let source = source.replace(", \"\", \"\"", ", \"red\", \"up\"");
    let lines = replay(&source, &open_close(&[(1, 2), (1, 2)]));
    assert_eq!(
        only(&lines, &["marker"]),
        ["1 marker up #E53935 up null", "2 marker up #E53935 up 2"]
    );
}
