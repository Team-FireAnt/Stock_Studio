//! 지정가 주문(결정 R16·R19, 명세 7.4·7.5, 13.10의 X04·X14·X23).

mod common;

use common::{at, list, only, replay, replay_json, stream, table};

const HEADER: &str = "bar_close_time stock.ticker open high low close";

/// 2분에 끝난 봉에서 `order`를 낸다. 1분 봉은 장의 첫 봉이라 비워 둔다.
fn orders_at_two(order: &str) -> String {
    format!(
        "guard {{ stop_loss = 30% }}
on candle(1m) {{
    if close == 105원 {{ {order} }}
}}
"
    )
}

/// 2분에 주문을 내고 그 뒤로 `rest`가 이어지는 봉.
fn bars(rest: &[&str]) -> String {
    let start = ["1 990010 104 104 104 104", "2 990010 105 105 105 105"];
    table(HEADER, &[&start[..], rest].concat())
}

fn results(order: &str, rest: &[&str]) -> Vec<String> {
    only(
        &replay(&orders_at_two(order), &bars(rest)),
        &["fill", "unfilled"],
    )
}

#[test]
fn a_limit_order_fills_at_its_price_or_better() {
    // X04
    let buy = "buy(10주, 100원)";
    assert_eq!(
        results(buy, &["3 990010 98 103 97 103"]),
        ["3 fill buy 10 98"]
    );
    assert_eq!(
        results(buy, &["3 990010 102 103 99 103"]),
        ["3 fill buy 10 100"]
    );
    // 지정가에 닿기만 했으면 기다린다. 다음 봉이 지나가면 그때 체결된다.
    assert_eq!(
        results(
            buy,
            &["3 990010 102 103 100 103", "4 990010 103 103 99 101"]
        ),
        ["4 fill buy 10 100"]
    );
    // 파는 쪽은 거울처럼 같다. 손절을 부르지 않는 가격에서 본다.
    let source = "guard { stop_loss = 30% }
on candle(1m) {
    if close == 105원 { buy(10주) }
    if close == 106원 { sell(10주, 110원) }
}
";
    let sold = |row: &str| {
        let rest = ["3 990010 105 106 105 106", row, "5 990010 108 108 108 108"];
        only(&replay(source, &bars(&rest)), &["fill"])[1..].to_vec()
    };
    assert_eq!(sold("4 990010 112 113 107 108"), ["4 fill sell 10 112 70"]);
    assert_eq!(sold("4 990010 108 111 107 108"), ["4 fill sell 10 110 50"]);
    assert_eq!(sold("4 990010 108 110 107 108"), [""; 0]);
}

#[test]
fn a_limit_order_ends_when_its_time_is_up() {
    // X04의 마지막과 X23. 2분에 낸 3분짜리 주문은 5분에 끝난 봉까지만 기다린다.
    let waits = ["3 990010 105 106 104 106", "4 990010 105 106 104 106"];
    let late = "6 990010 90 90 90 90";
    let rest = [&waits[..], &["5 990010 105 106 104 106", late]].concat();
    assert_eq!(
        results("buy(10주, 100원, 3m)", &rest),
        ["5 unfilled buy 10 expired"]
    );
    // 거래가 뜸해 봉이 건너뛰어도 끝난 뒤의 가격에는 사지 않는다.
    let skipped = [&waits[..], &[late]].concat();
    assert_eq!(
        results("buy(10주, 100원, 3m)", &skipped),
        ["5 unfilled buy 10 expired"]
    );
    // 시간을 적지 않으면 장이 끝나는 20:00까지다. 660분이 20:00이다.
    let close = [
        "3 990010 105 106 104 106",
        "659 990010 105 106 104 106",
        "660 990010 105 106 104 106",
    ];
    assert_eq!(
        results("buy(10주, 100원)", &close),
        ["5 unfilled buy 10 expired"]
    );
    assert_eq!(
        results("buy(10주, 100원)", &close[..2]),
        ["4 unfilled buy 10 end_of_data"]
    );
    // 이미 끝난 주문이 입력의 끝에서 살아 있던 것처럼 적히지 않는다.
    assert_eq!(
        results("buy(10주, 100원, 1m)", &["3 990010 105 106 104 106"]),
        ["3 unfilled buy 10 expired"]
    );
}

#[test]
fn a_price_off_the_tick_is_never_corrected() {
    // X14와 T-08. 호가 단위가 바뀌는 자리는 `orders.rs`의 단위 시험이 모두 본다.
    let json = |price: &str| {
        let source = orders_at_two(&format!("buy(10주, {price})"));
        let rest = ["3 990010 105 105 105 104"];
        replay_json(&source, &bars(&rest), &["--cash", "1000000000"])
    };
    for (price, near) in [
        ("10001원", "[10000 10010]"),
        ("19999원", "[19990 20000]"),
        ("70140원", "[70100 70200]"),
        ("100.5원", "[100 101]"),
    ] {
        let json = json(price);
        assert_eq!(
            list(
                &json,
                "unfilled",
                "side shares reason order_reason near_prices"
            ),
            [format!("buy 10 invalid_price strategy {near}")],
            "{price}"
        );
        assert_eq!(at(&json, "fills"), "[]", "{price}");
        // 처음부터 내지 않은 주문이라 낸 봉에서 바로 끝난다.
        assert_eq!(at(&json, "unfilled.0.bar_close_time"), "09:02");
    }
    for price in ["10000원", "19990원", "70100원"] {
        let json = json(price);
        assert_eq!(list(&json, "fills", "side shares price"), ["buy 10 105"]);
    }
}

#[test]
fn the_limit_price_is_calculated_when_the_order_is_made() {
    let source = orders_at_two("buy(10주, close - 5원, 5m)");
    let rest = ["3 990010 104 104 101 101", "4 990010 101 101 99 99"];
    let json = replay_json(&source, &bars(&rest), &[]);
    let names = "bar_close_time side shares price order_type limit_price expires_t";
    // 09:02에 정한 100원이 그대로다. 뒤의 종가로 다시 셈하지 않는다.
    assert_eq!(
        list(&json, "fills", names),
        ["09:04 buy 10 100 limit 100 09:07"]
    );
    assert_eq!(at(&json, "fill_model"), "bar");
}

#[test]
fn a_waiting_order_blocks_another_one() {
    let source = "guard { stop_loss = 30% }
on candle(1m) {
    if close > 100원 { buy(10주, 90원) }
}
";
    let rows = ["3 990010 105 105 105 105", "4 990010 105 105 105 105"];
    let lines = replay(source, &bars(&rows));
    let intents = only(&lines, &["intent"]);
    // 첫 봉에서 낸 것은 그 봉에서 취소되고, 2분에 낸 것이 끝까지 기다린다.
    assert_eq!(
        intents,
        [
            "1 intent buy 10 strategy limit 90",
            "2 intent buy 10 strategy limit 90"
        ]
    );
}

#[test]
fn an_unknown_price_makes_no_order() {
    let source = orders_at_two("buy(10주, close[9])");
    assert_eq!(replay(&source, &bars(&["3 990010 1 1 1 1"])), [""; 0]);
}

#[test]
fn trades_fill_a_limit_order_before_the_bar_ends() {
    // 체결가로 흉내 낼 때. 지정가를 지나간 체결이 와야 채워진다.
    let source = orders_at_two("buy(10주, 100원, 3m)");
    let lines = [
        "1 990010 104 104 104 104".into(),
        "2 990010 105 105 105 105".into(),
        common::tick(130, 101, 10),
        common::tick(131, 100, 11),
        common::tick(132, 99, 12),
        "3 990010 101 101 99 103".into(),
    ];
    let answers = stream(&source, &["--stop-mode", "trade_tick"], HEADER, &lines);
    let fills = answers
        .iter()
        .map(|answer| list(answer, "fills", "at shares price").join(","))
        .collect::<Vec<_>>();
    assert_eq!(fills, ["", "", "", "", "", "09:02 10 100", ""]);
}
