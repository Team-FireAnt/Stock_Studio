//! 만들어지는 봉으로 사고파는 실행. 켜 둔 매매 전략이 체결마다 판단할 때 쓴다.

mod common;

use common::{at, forming, list, stream, tick, try_stream, OPEN};

const HEADER: &str = "bar_close_time stock.ticker open high low close";
const EXTERNAL: [&str; 1] = ["--external-fills"];

/// 10,000원을 넘으면 사고, 10,200원을 넘으면 2주씩 판다.
const STRATEGY: &str = "guard { stop_loss = 3% }
on candle(1m) {
    if close > 10000원 and close < 10200원 { buy(5주) }
    if close > 10200원 { sell(2주) }
}
";

fn bar(minute: i64, price: i64) -> String {
    format!("{minute} 990010 {price} {price} {price} {price}")
}

/// `minute`분에 끝날 봉이 `second`초에 `price`원이 됐다.
fn moving(second: i64, minute: i64, price: i64) -> String {
    forming(second, &bar(minute, price))
}

fn filled(order_id: i64, second: i64, shares: i64, price: i64) -> String {
    let time = OPEN + second;
    format!(
        r#"{{"type":"order","order_id":"{order_id}","status":"filled","shares":{shares},"price":{price},"t":{time}}}"#
    )
}

fn intents(source: &str, options: &[&str], lines: &[String]) -> Vec<String> {
    let answers = stream(source, options, HEADER, lines);
    let answers = answers[1..].iter();
    answers
        .map(|answer| list(answer, "intents", "order_id side shares reason").join(", "))
        .collect()
}

#[test]
fn a_condition_that_holds_inside_the_bar_orders_at_once() {
    let lines = [
        bar(1, 9_900),
        moving(65, 2, 9_990),
        moving(72, 2, 10_010),
        bar(2, 9_900), // 내려와서 끝났다. 봉이 끝날 때만 보면 사지 않는다
    ];
    assert_eq!(
        intents(STRATEGY, &EXTERNAL, &lines),
        ["", "", "1 buy 5 strategy", ""]
    );
    let answers = stream(STRATEGY, &EXTERNAL, HEADER, &lines);
    let fields = "ordered_at signal_price";
    assert_eq!(
        list(&answers[3], "intents", fields),
        [format!("{} 10010", OPEN + 72)]
    );
}

#[test]
fn one_bar_buys_once_and_sells_once() {
    let lines = [
        bar(1, 9_900),
        moving(61, 2, 10_010),
        filled(1, 62, 5, 10_010),
        moving(63, 2, 10_210),
        filled(2, 64, 2, 10_210),
        moving(65, 2, 10_220),
        bar(2, 10_220), // 봉이 끝날 때도 한 번 더 팔지 않는다
        moving(121, 3, 10_230),
    ];
    assert_eq!(
        intents(STRATEGY, &EXTERNAL, &lines),
        [
            "",
            "1 buy 5 strategy",
            "",
            "2 sell 2 strategy",
            "",
            "",
            "",
            "3 sell 2 strategy"
        ]
    );
}

#[test]
fn a_rejected_order_is_not_repeated_until_the_next_bar() {
    let closed = format!(
        r#"{{"type":"order","order_id":"1","status":"closed","reason":"no_cash","t":{}}}"#,
        OPEN + 62
    );
    let lines = [
        bar(1, 9_900),
        moving(61, 2, 10_010),
        closed,
        moving(63, 2, 10_020),
        bar(2, 10_020),
        moving(121, 3, 10_020),
    ];
    assert_eq!(
        intents(STRATEGY, &EXTERNAL, &lines),
        ["", "1 buy 5 strategy", "", "", "", "2 buy 5 strategy"]
    );
}

#[test]
fn trades_do_not_enter_the_indicators() {
    // 끝난 두 봉과 지금 가격의 평균이다. 체결이 몇 번 와도 평균에 드는 봉은 셋이다.
    let source = "guard { stop_loss = 3% }
on candle(1m) {
    if close > sma(close, 3) { buy(1주) }
}
";
    let quiet = [
        bar(1, 10_000),
        bar(2, 10_000),
        moving(121, 3, 9_000),
        moving(122, 3, 9_500),
        moving(123, 3, 10_000),
    ];
    let mut lines = quiet.to_vec();
    lines.push(moving(124, 3, 10_030));
    let answers = stream(source, &EXTERNAL, HEADER, &lines);
    let conditions = at(&answers[6], "intents.0.conditions.0.right");
    assert_eq!(conditions, "10010");
    // 주문이 나오지 않은 줄은 빼고 넣어도 답이 같다. 서버는 그런 줄을 적어 두지 않아도 된다.
    let short = [
        lines[0].clone(),
        lines[1].clone(),
        lines[5].clone(),
        bar(3, 9_990),
    ];
    lines.push(bar(3, 9_990));
    let whole = stream(source, &EXTERNAL, HEADER, &lines);
    let replayed = stream(source, &EXTERNAL, HEADER, &short);
    assert_eq!(whole[6..], replayed[3..]);
}

#[test]
fn the_first_bar_of_a_session_does_not_buy() {
    let lines = [
        bar(-1, 9_900),
        bar(0, 9_900),
        moving(5, 1, 10_050),
        bar(1, 9_900),
        moving(65, 2, 10_050),
    ];
    assert_eq!(
        intents(STRATEGY, &EXTERNAL, &lines),
        ["", "", "", "", "1 buy 5 strategy"]
    );
}

#[test]
fn a_stop_inside_the_bar_blocks_every_order_until_it_ends() {
    let lines = [
        bar(1, 9_900),
        moving(61, 2, 10_010),
        filled(1, 62, 5, 10_010),
        tick(63, 9_700, 10),
        moving(63, 2, 9_700),
        filled(2, 64, 5, 9_700),
        moving(65, 2, 10_050),
        bar(2, 9_900),
        moving(125, 3, 10_050),
    ];
    assert_eq!(
        intents(STRATEGY, &EXTERNAL, &lines),
        [
            "",
            "1 buy 5 strategy",
            "",
            "2 sell 5 stop_loss",
            "",
            "",
            "",
            "",
            "3 buy 5 strategy"
        ]
    );
}

#[test]
fn trades_before_the_start_do_not_order() {
    let from = (OPEN + 70).to_string();
    let options = ["--external-fills", "--trade-from", &from];
    let lines = [bar(1, 9_900), moving(69, 2, 10_050), moving(70, 2, 10_050)];
    assert_eq!(
        intents(STRATEGY, &options, &lines),
        ["", "", "1 buy 5 strategy"]
    );
}

#[test]
fn a_limit_order_waits_from_the_trade_that_placed_it() {
    let source = "guard { stop_loss = 3% }
on candle(1m) {
    if close > 10000원 { buy(5주, close, 5m) }
}
";
    // 10,005원은 호가 단위에 맞지 않는다. 체결마다 되풀이해 알리지 않는다.
    let lines = [
        bar(1, 9_900),
        moving(65, 2, 10_005),
        moving(66, 2, 10_005),
        bar(2, 9_900),
        moving(130, 3, 10_010),
    ];
    let answers = stream(source, &EXTERNAL, HEADER, &lines);
    assert_eq!(list(&answers[2], "unfilled", "reason"), ["invalid_price"]);
    assert_eq!(list(&answers[3], "unfilled", "reason"), [""; 0]);
    assert_eq!(
        list(&answers[5], "intents", "limit_price expires_t"),
        [format!("10010 {}", OPEN + 430)]
    );
}

#[test]
fn rows_that_do_not_belong_to_a_forming_bar_are_refused() {
    let lines = [
        bar(1, 9_900),
        bar(2, 9_900),
        moving(119, 2, 10_050), // 이미 끝난 봉
        moving(119, 3, 10_050), // 봉이 시작하기 전의 체결
        moving(180, 3, 10_050), // 다음 봉의 체결
        moving(130, 3, 10_050).replace("990010", "990020"),
        moving(130, 3, 10_050),
    ];
    let answers = stream(STRATEGY, &EXTERNAL, HEADER, &lines);
    for (place, reason) in [
        (3, "이미 끝난 봉"),
        (4, "이 봉 안에"),
        (5, "이 봉 안에"),
        (6, "하나도 받지 않은"),
    ] {
        let rejected = at(&answers[place], "rejected");
        assert!(rejected.contains(reason), "{place}: {rejected}");
        assert_eq!(list(&answers[place], "intents", "side"), [""; 0]);
    }
    assert_eq!(list(&answers[7], "intents", "side"), ["buy"]);

    // 체결을 흉내 내는 실행에는 쓰지 않는다.
    let simulated = ["--stop-mode", "trade_tick"];
    let lines = [bar(1, 9_900), moving(65, 2, 10_050)];
    let output = try_stream(STRATEGY, &simulated, HEADER, &lines);
    assert_eq!(output.code, Some(1));
    assert!(output.stdout.contains("--external-fills"));
}

#[test]
fn a_relation_that_changes_inside_the_bar_counts_from_the_next_tick() {
    // X29. 봉이 끝날 때만 판단하면 그 봉이 끝난 뒤에야 산다.
    let source = "leader = \"990020\"
guard { stop_loss = 3% }
on candle(1m) {
    if contains_stock(leader.suppliers, stock) { buy(5주) }
}
";
    let header = "bar_close_time stock.ticker open close leader.suppliers";
    let lines = [
        "1 990010 9900 9900 []".to_string(),
        forming(65, "2 990010 9900 9900 []"),
        forming(70, "2 990010 9900 9900 null"),
        forming(75, r#"2 990010 9900 9900 ["990010"]"#),
        r#"2 990010 9900 9900 ["990010"]"#.to_string(),
    ];
    let answers = stream(source, &EXTERNAL, header, &lines);
    let orders = answers[1..]
        .iter()
        .map(|answer| list(answer, "intents", "side ordered_at").join(", "))
        .collect::<Vec<_>>();
    assert_eq!(orders, ["", "", "", &format!("buy {}", OPEN + 75), ""]);
}
