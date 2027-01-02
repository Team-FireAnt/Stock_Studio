//! 나눠 사기(명세 7.3, 13.10의 X03). `max_buys`를 적지 않은 전략은 `execution.rs`가 본다.

mod common;

use common::{at, closes, forming, list, replay_json, stream, OPEN};

const HEADER: &str = "bar_close_time stock.ticker open high low close";
const EXTERNAL: [&str; 1] = ["--external-fills"];

/// 9,000원을 넘으면 언제나 10주를 사려 하고, 11,000원이면 5주, 12,000원이면 모두 판다.
fn buy_in_parts(max_buys: u32) -> String {
    format!(
        "guard {{
    stop_loss = 3%
    max_buys = {max_buys}
}}
on candle(1m) {{
    if close > 9000원 and close < 11000원 {{ buy(10주) }}
    if close == 11000원 {{ sell(5주) }}
    if close == 12000원 {{ sell(position.shares) }}
}}
"
    )
}

fn bar(minute: i64, price: i64) -> String {
    format!("{minute} 990010 {price} {price} {price} {price}")
}

fn filled(order_id: i64, second: i64, shares: i64, price: i64) -> String {
    let time = OPEN + second;
    format!(
        r#"{{"type":"order","order_id":"{order_id}","status":"filled","shares":{shares},"price":{price},"t":{time}}}"#
    )
}

fn closed(order_id: i64, second: i64) -> String {
    let time = OPEN + second;
    format!(
        r#"{{"type":"order","order_id":"{order_id}","status":"closed","reason":"cancelled","t":{time}}}"#
    )
}

fn intents(source: &str, lines: &[String]) -> Vec<String> {
    let answers = stream(source, &EXTERNAL, HEADER, lines);
    let answers = answers[1..].iter();
    answers
        .map(|answer| list(answer, "intents", "side shares reason").join(", "))
        .collect()
}

#[test]
fn a_held_stock_is_bought_again_until_the_count_runs_out() {
    let prices = [
        10_000, 10_000, 10_000, 10_000, 10_000, // 세 번째는 사지 않는다
        11_000, 10_500, 10_500, // 일부만 팔아도 다시 사지 않는다
        12_000, 10_500, 10_500, // 모두 판 뒤에는 처음부터 다시 센다
        10_500, 10_500,
    ];
    let json = replay_json(&buy_in_parts(2), &closes(&prices), &[]);
    assert_eq!(
        list(&json, "fills", "side shares price"),
        [
            "buy 10 10000",
            "buy 10 10000",
            "sell 5 10500",
            "sell 15 10500",
            "buy 10 10500",
            "buy 10 10500"
        ]
    );
    let json = replay_json(&buy_in_parts(1), &closes(&prices[..5]), &[]);
    assert_eq!(list(&json, "fills", "side"), ["buy"]);
}

#[test]
fn the_stop_follows_the_average_price() {
    // 10,000원과 9,800원에 10주씩 사서 평균은 9,900원이고 손절가는 9,603원이다.
    let bars = common::open_close(&[
        (10_000, 10_000),
        (10_000, 10_000),
        (10_000, 9_800),
        (9_800, 9_604),
        (9_604, 9_603),
        (9_603, 9_603),
    ]);
    let json = replay_json(&buy_in_parts(2), &bars, &[]);
    assert_eq!(
        list(&json, "fills", "side shares price reason"),
        [
            "buy 10 10000 strategy",
            "buy 10 9800 strategy",
            "sell 20 9603 stop_loss"
        ]
    );
}

#[test]
fn an_order_filled_in_parts_counts_once_and_a_cancelled_one_does_not() {
    // 명세 7.3의 표.
    let lines = [
        bar(1, 10_000),
        bar(2, 10_000),
        closed(2, 121),
        bar(3, 10_000), // 다시 첫 번째
        filled(3, 181, 4, 10_000),
        bar(4, 10_000), // 나머지를 기다리는 동안 새로 내지 않는다
        filled(3, 241, 6, 10_000),
        bar(5, 10_000), // 두 번째
        filled(4, 301, 10, 10_000),
        bar(6, 10_000),
    ];
    assert_eq!(
        intents(&buy_in_parts(2), &lines),
        [
            "",
            "buy 10 strategy",
            "",
            "buy 10 strategy",
            "",
            "",
            "",
            "buy 10 strategy",
            "",
            ""
        ]
    );
}

#[test]
fn shares_given_by_the_account_are_not_added_to() {
    // 몇 번에 나눠 샀는지 모르는 보유다. 정한 횟수를 넘길 수 있으므로 더 사지 않는다.
    let position = |shares: i64, price: i64| {
        format!(
            r#"{{"type":"position","code":"990010","shares":{shares},"avg_entry_price":{price}}}"#
        )
    };
    let lines = [
        bar(1, 10_000),
        position(10, 10_000),
        bar(2, 10_000),
        position(0, 0),
        bar(3, 10_000),
        filled(2, 181, 10, 10_000),
        position(10, 10_000), // 이미 센 것은 그대로 둔다
        bar(4, 10_000),
    ];
    assert_eq!(
        intents(&buy_in_parts(2), &lines),
        ["", "", "", "", "buy 10 strategy", "", "", "buy 10 strategy"]
    );
}

#[test]
fn trades_inside_one_bar_buy_only_once() {
    let moving = |second: i64, minute: i64| forming(second, &bar(minute, 10_000));
    let lines = [
        bar(1, 10_000),
        moving(61, 2),
        filled(2, 62, 10, 10_000),
        moving(63, 2),
        bar(2, 10_000),
        moving(121, 3),
    ];
    let answers = stream(&buy_in_parts(3), &EXTERNAL, HEADER, &lines);
    let sides = answers[1..]
        .iter()
        .map(|answer| list(answer, "intents", "side").join(","))
        .collect::<Vec<_>>();
    assert_eq!(sides, ["", "buy", "", "", "", "buy"]);
    assert_eq!(at(&answers[2], "intents.0.order_id"), "2");
}
