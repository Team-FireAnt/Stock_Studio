//! 계산과 체결의 기준 사례(명세 5.1, 5.7, 6.2, 13.4의 V·E, 13.9, 13.10의 X01·X13, 13.11의 A).

mod common;

use common::{
    at, closes, hits, list, only, open_close, plot, replay, replay_error, replay_json, replay_with,
    table, values,
};

const BUY_ABOVE_AVERAGE: &str = "guard { stop_loss = 3% }
on candle(1m) {
    if close > sma(close[1], 3) { buy(10주) }
}
";

/// 손절이 있는 전략 안에 줄을 넣는다.
fn trade(lines: &str) -> String {
    format!("guard {{ stop_loss = 30% }}\non candle(1m) {{\n    {lines}\n}}\n")
}

#[test]
fn a_stop_loss_fills_at_the_next_open() {
    // 명세 5.1의 7봉과 E01.
    let bars = open_close(&[
        (100, 100),
        (100, 102),
        (102, 101),
        (101, 103),
        (103, 102),
        (101, 99),
        (98, 98),
    ]);
    assert_eq!(
        replay(BUY_ABOVE_AVERAGE, &bars),
        [
            "4 intent buy 10 strategy",
            "5 fill buy 10 103",
            "6 intent sell 10 stop_loss",
            "7 fill sell 10 98 -50",
        ]
    );
    let json = replay_json(BUY_ABOVE_AVERAGE, &bars, &["--cash", "20000"]);
    assert_eq!(at(&json, "return_pct"), "-4.854369");
    assert_eq!(at(&json, "trade_count"), "1");
    assert_eq!(at(&json, "fills.1.conditions.0.left"), "-3.8835");
}

#[test]
fn ordinary_sales_and_a_stop_loss_share_one_position() {
    // 명세 13.9의 9봉.
    let source = "guard { stop_loss = 3% }
on candle(1m) {
    moving = sma(close, 3)
    average = moving[1]
    draw(average)
    if close > average { buy(5주) }
    if close < average { sell(2주) }
}
";
    let bars = open_close(&[
        (100, 100),
        (100, 102),
        (102, 101),
        (101, 103),
        (103, 104),
        (104, 105),
        (105, 103),
        (102, 99),
        (98, 98),
    ]);
    let lines = replay(source, &bars);
    assert_eq!(
        plot(&lines, "average"),
        [
            "null",
            "null",
            "null",
            "101",
            "102",
            "102.666667",
            "104",
            "104",
            "102.333333"
        ]
    );
    assert_eq!(
        only(&lines, &["intent", "fill", "unfilled"]),
        [
            "4 intent buy 5 strategy",
            "5 fill buy 5 103",
            "7 intent sell 2 strategy",
            "8 fill sell 2 102 -2",
            "8 intent sell 3 stop_loss",
            "9 fill sell 3 98 -15",
        ]
    );
    let json = replay_json(source, &bars, &["--cash", "20000"]);
    assert_eq!(at(&json, "trade_count"), "1");
    // 매도분 취득원가 515원에 손실 17원이다.
    assert_eq!(at(&json, "return_pct"), "-3.300971");
    assert_eq!(at(&json, "equity.8.value"), "19983");
}

#[test]
fn returns_count_only_the_shares_that_were_sold() {
    // 명세 5.7의 예. 100주를 100원에 사서 40주를 110원에 팔았다.
    let source = trade(
        "if close == 100원 { buy(100주) }
    if close == 109원 { sell(40주) }",
    );
    let bars = open_close(&[(99, 99), (99, 100), (100, 109), (110, 110)]);
    let options = ["--cash", "20000", "--fee", "0.1", "--tax", "0.2"];
    let last = (common::OPEN + 240).to_string();
    let trace = ["--trace", common::STOCK, &last, &last];
    let json = replay_json(&source, &bars, &[&options[..], &trace].concat());
    assert_eq!(
        list(&json, "fills", "side shares price fee tax profit"),
        ["buy 100 100 10 0 null", "sell 40 110 4 8 384"]
    );
    assert_eq!(at(&json, "return_pct"), "9.59041");
    assert_eq!(at(&json, "trade_count"), "0");
    assert_eq!(at(&json, "equity.3.value"), "20978");
    assert_eq!(
        at(&json, "trace.0.position"),
        "{shares:60 avg_entry_price:100 return_pct:10}"
    );
}

#[test]
fn the_average_of_the_bars_before_drives_one_signal() {
    // V01
    let source = "on bar_close(1m) {
    prior_avg_close = sma(close[1], 3)
    signal above_avg_close = close > prior_avg_close
    draw(prior_avg_close)
}
";
    let lines = replay(source, &closes(&[100, 102, 101, 103, 102]));
    assert_eq!(
        plot(&lines, "prior_avg_close"),
        ["null", "null", "null", "101", "102"]
    );
    assert_eq!(only(&lines, &["signal"]), ["4 signal above_avg_close"]);
}

#[test]
fn a_shared_variable_moves_an_indicator_once_a_bar() {
    // V03
    let bars = closes(&[100, 103, 101, 105, 104, 108, 107]);
    for expression in ["ema(close, 3)", "rsi(close, 3)"] {
        let shared = format!(
            "on candle(1m) {{
    result = {expression}
    signal one = result > result[1]
    signal two = result < result[1]
    panel(\"box\") {{ draw(result) }}
    panel(\"box\") {{ draw({expression}) }}
}}
"
        );
        let lines = replay(&shared, &bars);
        assert_eq!(plot(&lines, "result"), values(expression, &bars));
    }
}

#[test]
fn indicators_wait_until_they_have_enough_bars() {
    // V04. 값이 같으면 RSI는 50이다.
    assert_eq!(
        values("rsi(close, 3)", &closes(&[100, 100, 100, 100, 100])),
        ["null", "null", "null", "50", "50"]
    );
    assert_eq!(
        values("rsi(close, 2)", &closes(&[100, 101, 102, 103])),
        ["null", "null", "100", "100"]
    );
    // 처음은 단순 평균이고 그 뒤로 2/(n+1)씩 새 값에 다가간다.
    assert_eq!(
        values("ema(close, 3)", &closes(&[100, 102, 104, 106])),
        ["null", "null", "102", "104"]
    );
    assert_eq!(
        values("highest(close, 2)", &closes(&[3, 5, 4, 1])),
        ["null", "5", "5", "4"]
    );
    assert_eq!(
        values("lowest(close, 2)", &closes(&[3, 5, 4, 1])),
        ["null", "3", "4", "1"]
    );
    // 빈 값이 하나 끼면 창이 다시 찰 때까지 모른다.
    let gap = table(
        "bar_close_time close",
        &["1 100", "2 -", "3 101", "4 102", "5 103"],
    );
    assert_eq!(
        values("sma(close, 3)", &gap),
        ["null", "null", "null", "null", "102"]
    );
}

#[test]
fn the_bollinger_band_matches_the_table() {
    // 명세 6.2의 표와 X01.
    let source = "on candle(1m) {
    middle = sma(close, 3)
    spread = stdev(close, 3)
    upper = middle + 2 * spread
    lower = middle - 2 * spread
    draw(middle)
    draw(spread)
    draw(upper)
    draw(lower)
}
";
    let last = |rows: &[&str]| {
        let lines = replay(source, &table("bar_close_time close", rows));
        ["middle", "spread", "upper", "lower"].map(|name| plot(&lines, name).pop().unwrap())
    };
    assert_eq!(last(&["1 100", "2 102"]), ["null"; 4]);
    assert_eq!(
        last(&["1 100", "2 102", "3 101"]),
        ["101", "0.816497", "102.632994", "99.367006"]
    );
    assert_eq!(
        last(&["1 100", "2 100", "3 100"]),
        ["100", "0", "100", "100"]
    );
    assert_eq!(last(&["1 100", "2 -", "3 101", "4 102"]), ["null"; 4]);
    assert_eq!(
        last(&["1 100", "2 -", "3 101", "4 102", "5 103"]),
        ["102", "0.816497", "103.632994", "100.367006"]
    );
}

#[test]
fn arithmetic_keeps_six_digits_and_rounds_to_even() {
    // V06, A-06
    let tiny = table("bar_close_time close", &["1 0.000001", "2 0.000003"]);
    assert_eq!(values("close * 0.5", &tiny), ["0", "0.000002"]);
    assert_eq!(
        values("close / 3", &closes(&[100, 200])),
        ["33.333333", "66.666667"]
    );
}

#[test]
fn history_before_the_first_bar_is_unknown() {
    // L04의 실행 쪽과 A-05. 모름은 뒤집어도 참이 되지 않는다.
    let bars = closes(&[100, 90, 80]);
    assert_eq!(values("close[1]", &bars), ["null", "100", "90"]);
    assert_eq!(values("close[0]", &bars), ["100", "90", "80"]);
    assert_eq!(hits("close < close[1]", &bars), ["2", "3"]);
    assert_eq!(hits("not (close > close[1])", &bars), ["2", "3"]);
    assert_eq!(
        hits("close > close[1] or close == close[1]", &bars),
        [""; 0]
    );
    // 한쪽만으로 정해지는 답은 다른 쪽을 몰라도 안다.
    assert_eq!(
        hits("close > 0원 or close > close[1]", &bars),
        ["1", "2", "3"]
    );
    assert_eq!(
        hits("not (close < 0원 and close > close[1])", &bars),
        ["1", "2", "3"]
    );
}

#[test]
fn later_bars_do_not_change_earlier_results() {
    // A-04
    let prices = [100, 102, 101, 103, 102, 99, 98, 101, 104, 103, 100, 97];
    let all = replay(BUY_ABOVE_AVERAGE, &closes(&prices));
    for count in 1..prices.len() {
        let mut part = replay(BUY_ABOVE_AVERAGE, &closes(&prices[..count]));
        // 마지막 봉에서 기다리던 주문은 입력이 끝나 미체결로 남는다.
        part.retain(|line| !line.ends_with("end_of_data"));
        assert_eq!(part, all[..part.len()], "{count}");
    }
}

#[test]
fn half_of_five_shares_is_two() {
    // E02
    let source = trade(
        "if close == 101원 { buy(5주) }
    if close == 105원 { sell(half) }
    if close == 106원 { sell(all) }",
    );
    let bars = closes(&[100, 101, 102, 105, 103, 106, 104]);
    assert_eq!(
        only(&replay(&source, &bars), &["fill"]),
        [
            "3 fill buy 5 102",
            "5 fill sell 2 103 2",
            "7 fill sell 3 104 6"
        ]
    );
    let count = |bars: &str| at(&replay_json(&source, bars, &[]), "trade_count");
    assert_eq!(count(&closes(&[100, 101, 102, 105, 103])), "0");
    assert_eq!(count(&bars), "1");
}

#[test]
fn a_stop_loss_wins_over_an_ordinary_sale() {
    // E03. 같은 봉에서 둘 다 맞으면 전량 손절 하나만 낸다.
    let source = trade(
        "if close == 100원 { buy(10주) }
    if close < 80원 { sell(3주) }",
    );
    let lines = replay(&source, &closes(&[99, 100, 100, 60, 59]));
    assert_eq!(
        only(&lines, &["intent", "fill", "unfilled"]),
        [
            "2 intent buy 10 strategy",
            "3 fill buy 10 100",
            "4 intent sell 10 stop_loss",
            "5 fill sell 10 59 -410",
        ]
    );
}

#[test]
fn a_carried_buy_is_dropped_and_a_carried_sale_fills() {
    // E04. 1441분은 다음 날 09:01에 끝나는 첫 봉이다.
    let source = trade(
        "if close == 101원 { buy(10주) }
    if close == 105원 { sell(all) }",
    );
    let rows = |first: &str| {
        let header = "bar_close_time open high low close";
        table(
            header,
            &[first, "1441 107 107 107 107", "1442 108 108 108 108"],
        )
    };
    let buy = "1 100 100 100 100\n2 101 101 101 101";
    let bars = |last: &str| {
        let mut lines = buy.lines().collect::<Vec<_>>();
        if !last.is_empty() {
            lines.extend(["3 102 102 102 102", last]);
        }
        lines.extend(["1441 107 107 107 107", "1442 108 108 108 108"]);
        table("bar_close_time open high low close", &lines)
    };
    assert_eq!(
        replay(&source, &bars("")),
        ["2 intent buy 10 strategy", "3 unfilled buy 10 first_bar"]
    );
    assert_eq!(
        only(&replay(&source, &bars("4 105 105 105 105")), &["fill"]),
        ["3 fill buy 10 102", "5 fill sell 10 107 50"]
    );
    // 장의 첫 봉에서 새로 낸 매수도 그 봉에서 취소한다.
    assert_eq!(
        replay(&source, &rows("1 101 101 101 101")),
        ["1 intent buy 10 strategy", "1 unfilled buy 10 first_bar"]
    );
}

#[test]
fn the_premarket_and_the_regular_market_each_have_a_first_bar() {
    // 명세 5.6. 0분이 09:00이므로 -60분은 08:00이다.
    let source = trade("if close > 100원 { buy(10주) }");
    let header = "bar_close_time open high low close";
    let rows = [
        "-59 101 101 101 101",
        "-1 102 102 102 102",
        "1 103 103 103 103",
    ];
    let rows = [&rows[..], &["2 104 104 104 104", "3 105 105 105 105"]].concat();
    assert_eq!(
        only(
            &replay(&source, &table(header, &rows)),
            &["fill", "unfilled"]
        ),
        [
            "1 unfilled buy 10 first_bar", // 프리장의 첫 봉
            "3 unfilled buy 10 first_bar", // 프리장에서 낸 주문은 정규장의 첫 봉에서 사지 않는다
            "3 unfilled buy 10 first_bar", // 정규장의 첫 봉에서 낸 주문
            "5 fill buy 10 105"
        ]
    );
}

#[test]
fn daily_bars_have_no_first_bar_of_a_session() {
    // 하루에 봉이 하나뿐이면 모든 봉이 첫 봉이다. 막으면 한 번도 사지 못한다.
    let source = trade("if close > 100원 { buy(10주) }").replace("candle(1m)", "candle(1440m)");
    let rows = ["900 101 101 101 101", "2340 102 102 102 102"];
    let bars = table("bar_close_time open high low close", &rows);
    assert_eq!(
        only(&replay(&source, &bars), &["fill", "unfilled"]),
        ["2 fill buy 10 102"]
    );
}

#[test]
fn every_unfilled_order_has_its_own_reason() {
    // E05
    let source = trade("if close == 100원 { buy(10주) }");
    let header = "bar_close_time stock.ticker open high low close";
    let start = ["1 990010 99 99 99 99", "2 990010 100 100 100 100"];
    let bars = |rest: &[&str]| table(header, &[&start[..], rest].concat());
    let reasons = |bars: &str, options: &[&str]| {
        only(&replay_with(&source, bars, options), &["fill", "unfilled"])
    };
    let next = bars(&["3 990010 100 100 99 99"]);
    // 10주 × 100원에 수수료 0.1%면 1,001원이 있어야 한다.
    assert_eq!(
        reasons(&next, &["--cash", "1001", "--fee", "0.1"]),
        ["3 fill buy 10 100"]
    );
    assert_eq!(
        reasons(&next, &["--cash", "1000", "--fee", "0.1"]),
        ["3 unfilled buy 10 no_cash"]
    );
    assert_eq!(
        reasons(&bars(&["3 990010 - 100 100 101"]), &[]),
        ["3 unfilled buy 10 no_price"]
    );
    assert_eq!(reasons(&bars(&[]), &[]), ["2 unfilled buy 10 end_of_data"]);
}

#[test]
fn fees_are_part_of_what_a_purchase_needs() {
    // X13의 정량 주문. 10,000원으로 1,000원짜리 10주를 사려면 수수료 10원이 모자란다.
    let source = trade("if close == 1000원 { buy(10주) }");
    let bars = open_close(&[(999, 999), (999, 1000), (1000, 1001)]);
    let json = replay_json(&source, &bars, &["--cash", "10000", "--fee", "0.1"]);
    assert_eq!(
        list(&json, "unfilled", "side shares reason"),
        ["buy 10 no_cash"]
    );
    assert_eq!(at(&json, "equity.2.value"), "10000");
}

#[test]
fn the_first_stock_in_a_bar_spends_the_cash() {
    // E06
    let source = trade("if close == 100원 { buy(10주) }");
    let header = "bar_close_time stock.ticker open high low close";
    let row = |minute: i64, code: &str, price: i64| {
        format!("{minute} {code} {price} {price} {price} {price}")
    };
    let filled = |codes: [&str; 2]| {
        let mut rows = Vec::new();
        for (minute, price) in [(1, 99), (2, 100), (3, 101)] {
            rows.extend(codes.map(|code| row(minute, code, price)));
        }
        let json = replay_json(&source, &table(header, &rows), &["--cash", "1500"]);
        (
            list(&json, "fills", "code shares"),
            list(&json, "unfilled", "code reason"),
        )
    };
    let expected = |first: &str, second: &str| {
        (
            vec![format!("{first} 10")],
            vec![format!("{second} no_cash")],
        )
    };
    assert_eq!(filled(["990010", "990020"]), expected("990010", "990020"));
    assert_eq!(filled(["990020", "990010"]), expected("990020", "990010"));
}

#[test]
fn an_event_exactly_at_the_edge_is_too_old() {
    // E07. 5분에 난 사건은 10분 조회에서 14분까지 참이고 15분에는 거짓이다.
    let rows = (1..=17)
        .map(|minute| format!("{minute} 100 {}", minute == 5))
        .collect::<Vec<_>>();
    let bars = table("bar_close_time close stock.vi.started", &rows);
    let expected = (5..=14)
        .map(|minute| minute.to_string())
        .collect::<Vec<_>>();
    assert_eq!(hits("within(stock.vi.started, 10m)", &bars), expected);
    // 앞쪽을 다 보지 못했으면 거짓이 아니라 모름이다. 뒤집은 조건은 다 본 15분부터 참이다.
    let denied = hits("not within(stock.vi.started, 10m)", &bars);
    assert_eq!(denied, ["15", "16", "17"]);
}

#[test]
fn a_short_circuit_hides_only_the_right_side() {
    let bars = open_close(&[(100, 101), (100, 100), (100, 102)]);
    assert_eq!(
        hits("close > open and 100원 / (close - open) > 4000%", &bars),
        ["1", "3"]
    );
    // 가리지 않은 범위 초과는 결과를 지어내지 않고 멈춘다.
    let source = "on candle(1m) {\n    signal x = close * (close / 1원) * 900000000 > 0원\n}\n";
    let error = replay_error(source, &closes(&[1, 1_000]), &[]);
    assert!(error.contains("입력 3행"), "{error}");
    assert!(error.contains("범위"), "{error}");
}

#[test]
fn dividing_by_zero_is_unknown_and_the_rest_goes_on() {
    // R18. 둘째 봉만 시가와 종가가 같다.
    let bars = open_close(&[(100, 102), (100, 100), (100, 104), (100, 105)]);
    let ratio = "100원 / (close - open)";
    assert_eq!(values(ratio, &bars), ["50", "null", "25", "20"]);
    // 모름은 거짓이 아니다. 뒤집어도 참이 되지 않는다.
    assert_eq!(hits(&format!("{ratio} > 100%"), &bars), ["1", "3", "4"]);
    assert!(hits(&format!("not ({ratio} > 100%)"), &bars).is_empty());
    assert_eq!(
        hits(&format!("{ratio} > 100% or close == 100원"), &bars),
        ["1", "2", "3", "4"]
    );
    // 지표는 값이 빠진 봉 다음부터 다시 모은다. 다른 지표는 그대로 이어진다.
    assert_eq!(
        values(&format!("sma(close * ({ratio}), 2)"), &bars),
        ["null", "null", "null", "2350"]
    );
    assert_eq!(
        values("sma(close, 2)", &bars),
        ["null", "101", "102", "104.5"]
    );
}

#[test]
fn cash_and_shares_always_add_up() {
    // A-01, A-07. 지어낸 가격으로 많이 사고판 뒤, 오간 돈을 모두 더하면 남은 현금과 같다.
    let source = "guard { stop_loss = 2% }
on candle(1m) {
    if close > sma(close[1], 3) { buy(7주) }
    if close < sma(close[1], 3) { sell(5주) }
}
";
    let mut seed: i64 = 7;
    let mut price = 1_000;
    let prices = (0..2_000).map(|_| {
        seed = (seed * 1_103_515_245 + 12_345) % 2_147_483_648;
        price += seed / 65_536 % 21 - 10;
        price = price.max(500);
        price
    });
    let bars = closes(&prices.collect::<Vec<_>>());
    let options = ["--cash", "1000000", "--fee", "0.015", "--tax", "0.18"];
    let json = replay_json(source, &bars, &options);
    let fills = list(&json, "fills", "side shares price fee tax");
    assert!(fills.len() > 400, "{}", fills.len());
    let (mut cash, mut shares) = (1_000_000, 0);
    for fill in &fills {
        let (side, numbers) = fill.split_once(' ').unwrap();
        let numbers = numbers.split(' ').map(|text| text.parse::<i64>().unwrap());
        let [count, price, fee, tax] = numbers.collect::<Vec<_>>()[..] else {
            panic!("{fill}");
        };
        let direction = if side == "buy" { 1 } else { -1 };
        shares += direction * count;
        cash -= direction * count * price + fee + tax;
        assert!(shares >= 0 && cash >= 0);
    }
    let last_price = bars.trim_end().rsplit('\t').next().unwrap();
    let expected = cash + shares * last_price.parse::<i64>().unwrap();
    let equity = list(&json, "equity", "value").pop().unwrap();
    assert_eq!(equity, expected.to_string());
    assert_eq!(replay_json(source, &bars, &options), json);
}
