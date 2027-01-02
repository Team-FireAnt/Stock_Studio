//! 봉이 끝나기 전의 손절과, 체결을 밖에서 알려 주는 실행(명세 8장, 12장, 13.10의 X12·X15, 13.11의 S-04·T-02·T-03, 접점 5장).

mod common;

use common::{
    at, list, open_close, replay_error, replay_json, stream, table, tick, try_stream, OPEN,
};

const HEADER: &str = "bar_close_time stock.ticker open high low close";
const EXTERNAL: [&str; 1] = ["--external-fills"];
const SIMULATED: [&str; 2] = ["--stop-mode", "trade_tick"];

/// 가격이 9,000원을 넘으면 언제나 사려고 한다. 다시 사는 것이 막혔는지 잘 드러난다.
fn always_buy(shares: i64) -> String {
    format!(
        "stop_loss = 3%
on candle(1m) {{
    if close > 9000원 {{ buy({shares}주) }}
}}
"
    )
}

/// `minute`분에 끝난 봉. 시가와 종가가 같다.
fn bar(minute: i64, price: i64) -> String {
    format!("{minute} 990010 {price} {price} {price} {price}")
}

fn filled(order_id: i64, second: i64, shares: i64, price: i64) -> String {
    let time = OPEN + second;
    format!(
        r#"{{"type":"order","order_id":"{order_id}","status":"filled","shares":{shares},"price":{price},"fee":0,"tax":0,"t":{time}}}"#
    )
}

fn closed(order_id: i64, second: i64, reason: &str) -> String {
    let time = OPEN + second;
    format!(
        r#"{{"type":"order","order_id":"{order_id}","status":"closed","reason":"{reason}","t":{time}}}"#
    )
}

fn position(shares: i64, price: i64) -> String {
    format!(r#"{{"type":"position","code":"990010","shares":{shares},"avg_entry_price":{price}}}"#)
}

/// 켜 둔 매매 전략이 줄마다 하려는 일. 처음의 열 이름에 대한 답은 뺀다.
fn external(source: &str, lines: &[String]) -> Vec<String> {
    let answers = stream(source, &EXTERNAL, HEADER, lines);
    let answers = answers[1..].iter().map(|answer| {
        let intents = list(answer, "intents", "order_id side shares reason");
        let cancels = list(answer, "cancels", "order_id reason");
        let cancels = cancels.iter().map(|cancel| format!("cancel {cancel}"));
        intents
            .into_iter()
            .chain(cancels)
            .collect::<Vec<_>>()
            .join(", ")
    });
    answers.collect()
}

#[test]
fn a_trade_at_the_stop_price_sells_at_the_next_trade() {
    // 명세 8.3의 표와 X12. 평균 매입가 10,000원, 3%, 5주다.
    let lines = [
        bar(1, 9_900),
        bar(2, 10_000),
        tick(121, 10_000, 40),
        tick(125, 9_710, 41),
        tick(130, 9_700, 42),
        tick(130, 9_700, 42),
        tick(131, 9_680, 43),
        "3 990010 10000 10000 9680 9900".into(),
        bar(4, 9_900),
    ];
    let answers = stream(&always_buy(5), &SIMULATED, HEADER, &lines);
    let orders = answers[3..]
        .iter()
        .map(|answer| {
            let fills = list(answer, "fills", "side shares price reason");
            let pending = match answer.contains("\"pending_order\":{") {
                true => format!(
                    "waits {} {}",
                    at(answer, "pending_order.side"),
                    at(answer, "pending_order.shares")
                ),
                false => String::new(),
            };
            [fills.join(","), pending].join("|")
        })
        .collect::<Vec<_>>();
    assert_eq!(
        orders,
        [
            "buy 5 10000 strategy|",
            "|",
            "|waits sell 5",
            "|waits sell 5", // 42번이 다시 왔다. 손절은 그대로 하나다
            "sell 5 9680 stop_loss|",
            "|", // 9,900원으로 회복해 끝나도 그 봉에서 다시 사지 않는다
            "|waits buy 5",
            "|", // 입력이 끝나 미체결로 남는다
        ]
    );
    let sold = &answers[7];
    assert_eq!(at(sold, "stop_mode"), "trade_tick");
    assert_eq!(
        at(sold, "fills.0.trigger"),
        "{at:09:02 price:9700 cum_volume:42}"
    );
    assert_eq!(at(sold, "fills.0.at"), "09:02");
    assert!(at(&answers[6], "rejected").contains("이미 처리했거나"));

    // 종가로만 판단하면 이 봉에서는 손절하지 않는다.
    let bars = lines.iter().filter(|line| !line.starts_with('{'));
    let bars = table(HEADER, &bars.collect::<Vec<_>>());
    let json = replay_json(&always_buy(5), &bars, &[]);
    assert_eq!(list(&json, "fills", "side shares price"), ["buy 5 10000"]);
}

#[test]
fn a_bar_without_trades_is_marked_as_an_estimate() {
    let lines = [bar(1, 9_900), bar(2, 10_000), bar(3, 10_000)];
    let answers = stream(&always_buy(5), &SIMULATED, HEADER, &lines);
    // 체결가로 하기로 했는데 그 봉에 체결이 없었다. 봉의 시가를 썼다고 적는다.
    assert_eq!(
        list(&answers[3], "fills", "side price is_estimated"),
        ["buy 10000 true"]
    );
}

#[test]
fn a_stop_waits_for_the_buy_that_is_still_filling() {
    // X15. 10주 가운데 4주가 체결된 뒤 손절이 걸리고, 거두는 동안 3주가 더 체결된다.
    let lines = [
        bar(1, 9_900),
        bar(2, 10_000),
        filled(2, 121, 4, 10_000),
        tick(130, 9_700, 42),
        tick(131, 9_690, 43),
        filled(2, 132, 3, 10_000),
        closed(2, 133, "cancelled"),
        tick(134, 9_680, 44),
        bar(3, 9_900),
        filled(3, 181, 7, 9_650),
        filled(3, 181, 7, 9_650),
        bar(4, 9_900),
    ];
    let source = always_buy(10);
    assert_eq!(
        external(&source, &lines),
        [
            "", // 첫 봉에서는 사지 않는다
            "2 buy 10 strategy",
            "",
            "cancel 2 stop_loss",
            "",
            "",
            "3 sell 7 stop_loss", // 잔량이 거둬진 뒤에 가진 만큼만 판다
            "",
            "", // 손절이 이미 나가 있고, 그 봉에서 다시 사지 않는다
            "",
            "",
            "4 buy 10 strategy",
        ]
    );
    let answers = stream(&source, &EXTERNAL, HEADER, &lines);
    assert_eq!(at(&answers[10], "trade_count"), "1");
    assert_eq!(at(&answers[10], "fills.0.profit"), "-2450");
    // 같은 체결이 다시 와도 한 번만 센다(T-03).
    assert!(at(&answers[11], "rejected").contains("이미 끝난 주문"));
    assert_eq!(at(&answers[11], "trade_count"), "1");
}

#[test]
fn an_order_alone_does_not_change_the_position() {
    // T-02. 접수만 되고 체결되지 않으면 가진 것이 없으므로 손절도 없다.
    let lines = [
        bar(1, 9_900),
        bar(2, 10_000),
        tick(130, 9_000, 1),
        closed(2, 140, "no_cash"),
        bar(3, 9_000),
        bar(4, 10_000),
    ];
    assert_eq!(
        external(&always_buy(10), &lines),
        ["", "2 buy 10 strategy", "", "", "", "3 buy 10 strategy"]
    );
}

#[test]
fn a_fill_with_the_same_number_counts_once() {
    let with_id = |second: i64, shares: i64| {
        let line = filled(2, second, shares, 10_000);
        line.replacen('{', r#"{"fill_id":"가-1","#, 1)
    };
    let lines = [
        bar(1, 9_900),
        bar(2, 10_000),
        with_id(121, 99),
        with_id(121, 4),
        with_id(121, 4),
        filled(2, 122, 6, 10_000),
        tick(130, 9_700, 42),
    ];
    let answers = stream(&always_buy(10), &EXTERNAL, HEADER, &lines);
    // 받지 않은 것의 번호는 기억하지 않아서 고친 뒤 다시 보낼 수 있다.
    assert!(at(&answers[3], "rejected").contains("남은 수량보다"));
    assert_eq!(list(&answers[4], "fills", "shares"), ["4"]);
    assert!(at(&answers[5], "rejected").contains("이미 반영한"));
    assert_eq!(list(&answers[6], "fills", "shares"), ["6"]);
    assert_eq!(list(&answers[7], "intents", "side shares"), ["sell 10"]);
}

#[test]
fn a_position_from_the_account_is_protected_and_can_be_cleared() {
    let source = always_buy(5);
    let lines = [
        bar(1, 10_000),
        position(8, 10_000),
        tick(70, 9_701, 1),
        tick(71, 9_700, 2),
        closed(2, 72, "rejected"),
        tick(73, 9_600, 3), // 거절된 손절을 체결마다 다시 내지 않는다
        bar(2, 9_600),      // 봉이 끝날 때 한 번 더 판단한다
        position(0, 0),
        closed(3, 121, "rejected"),
        bar(3, 9_600),
    ];
    assert_eq!(
        external(&source, &lines),
        [
            "",
            "",
            "",
            "2 sell 8 stop_loss",
            "",
            "",
            "3 sell 8 stop_loss",
            "",
            "",
            "4 buy 5 strategy"
        ]
    );
    // 켜기 전의 봉으로는 손절하지도 사지도 않는다. 지표만 준비한다.
    let from = (OPEN + 240).to_string();
    let options = ["--external-fills", "--trade-from", &from];
    let lines = [
        position(8, 10_000),
        bar(1, 9_000),
        bar(2, 9_000),
        bar(3, 9_000),
        bar(4, 9_000),
    ];
    let answers = stream(&source, &options, HEADER, &lines);
    let intents = answers
        .iter()
        .map(|answer| list(answer, "intents", "side reason").join(","));
    assert_eq!(
        intents.collect::<Vec<_>>(),
        ["", "", "", "", "", "sell stop_loss"]
    );
}

#[test]
fn a_trade_that_overtakes_the_bar_still_blocks_a_new_buy() {
    // 다음 봉의 체결이 앞 봉의 줄보다 먼저 왔다. 손절한 봉이 끝날 때까지 다시 사지 않는다.
    let lines = [
        bar(1, 10_000),
        bar(2, 10_000),
        filled(2, 121, 5, 10_000),
        tick(181, 9_700, 10),
        filled(3, 182, 5, 9_700),
        bar(3, 10_000),
        bar(4, 10_000),
        bar(5, 10_000),
    ];
    assert_eq!(
        external(&always_buy(5), &lines),
        [
            "",
            "2 buy 5 strategy",
            "",
            "3 sell 5 stop_loss",
            "",
            "",
            "",
            "4 buy 5 strategy"
        ]
    );
}

#[test]
fn a_cancel_without_an_answer_does_not_leave_the_position_unprotected() {
    // 거뒀다는 답이 한 봉이 지나도 오지 않으면 지금 가진 것부터 판다.
    let lines = [
        bar(1, 9_900),
        bar(2, 10_000),
        filled(2, 121, 4, 10_000),
        tick(130, 9_700, 42),
        bar(3, 9_700),
        bar(4, 9_700),
    ];
    assert_eq!(
        external(&always_buy(10), &lines),
        [
            "",
            "2 buy 10 strategy",
            "",
            "cancel 2 stop_loss",
            "",
            "3 sell 4 stop_loss"
        ]
    );
}

/// 10주 가운데 4주를 산 뒤 09:02:50에 손절이 걸려, 나머지 6주를 거둬 달라고 한 데까지다.
fn stopped_while_buying() -> Vec<String> {
    vec![
        bar(1, 9_900),
        bar(2, 10_000),
        filled(2, 121, 4, 10_000),
        tick(170, 9_700, 42),
    ]
}

/// 그 뒤에 온 줄마다의 답.
fn after_the_cancel(source: &str, later: &[String]) -> Vec<String> {
    let lines = [stopped_while_buying(), later.to_vec()].concat();
    let answers = external(source, &lines);
    assert_eq!(
        answers[..4],
        ["", "2 buy 10 strategy", "", "cancel 2 stop_loss"]
    );
    answers[4..].to_vec()
}

#[test]
fn a_recovered_price_does_not_cancel_the_stop() {
    // X25, #199. 그 뒤로 가격이 회복돼도 취소를 부탁하고 한 봉 길이가 지나면 한 번만 판다.
    let source = always_buy(10);
    let later = [
        bar(3, 9_900), // 10초밖에 지나지 않았다
        tick(229, 9_900, 43),
        tick(230, 9_900, 44),
        tick(231, 9_900, 45),
        closed(2, 232, "cancelled"),
        filled(3, 233, 4, 9_900),
        bar(4, 9_900), // 손절한 봉에서는 다시 사지 않는다
        bar(5, 9_900),
    ];
    assert_eq!(
        after_the_cancel(&source, &later),
        [
            "",
            "",
            "3 sell 4 stop_loss",
            "",
            "",
            "",
            "",
            "4 buy 10 strategy"
        ]
    );
    // 체결이 없으면 한 봉이 지난 뒤 처음 끝난 봉에서 판다.
    assert_eq!(
        after_the_cancel(&source, &[bar(3, 9_900), bar(4, 9_900)]),
        ["", "3 sell 4 stop_loss"]
    );
    // 먼저 거둬지면 그때 판다.
    let later = [bar(3, 9_900), closed(2, 200, "cancelled"), bar(4, 9_900)];
    assert_eq!(
        after_the_cancel(&source, &later),
        ["", "3 sell 4 stop_loss", ""]
    );
}

#[test]
fn shares_bought_late_are_sold_after_the_first_sale() {
    // X26, #200. 4주를 팔기 시작한 뒤에 3주가 더 체결됐다고 온다. 가격은 회복됐다.
    let source = always_buy(10);
    let later = [
        bar(4, 9_900),
        filled(2, 241, 3, 10_000),
        tick(242, 9_900, 43),
        filled(3, 243, 4, 9_700),
        filled(4, 244, 3, 9_700),
        bar(5, 9_900),
        filled(2, 301, 3, 10_000), // 거둔다는 답이 없던 나머지까지 체결됐다
        filled(5, 302, 3, 9_700),
        bar(6, 9_900),
        bar(7, 9_900),
    ];
    assert_eq!(
        after_the_cancel(&source, &later),
        [
            "3 sell 4 stop_loss",
            "",
            "",
            "4 sell 3 stop_loss",
            "",
            "",
            "5 sell 3 stop_loss",
            "",
            "",
            "6 buy 10 strategy"
        ]
    );
    // 앞선 매도가 2주만 팔고 끝나면 실제로 남은 5주를 판다.
    let later = [
        bar(4, 9_900),
        filled(2, 241, 3, 10_000),
        filled(3, 242, 2, 9_700),
        closed(3, 243, "expired"),
    ];
    assert_eq!(
        after_the_cancel(&source, &later),
        ["3 sell 4 stop_loss", "", "", "4 sell 5 stop_loss"]
    );
}

#[test]
fn a_refused_stop_is_tried_again_at_the_end_of_the_bar() {
    // 명세 8.2. 거절된 사이에 가격이 회복돼도 손절은 남아 있다.
    let lines = [
        bar(1, 10_000),
        position(8, 10_000),
        tick(70, 9_700, 1),
        closed(2, 71, "rejected"),
        tick(72, 9_900, 2),
        bar(2, 9_900),
    ];
    assert_eq!(
        external(&always_buy(5), &lines)[2..],
        ["2 sell 8 stop_loss", "", "", "3 sell 8 stop_loss"]
    );
}

#[test]
fn a_bar_that_closed_before_the_refusal_does_not_retry_the_stop() {
    // 09:02:01에 손절하고 09:02:02에 거절된 뒤, 09:02에 끝난 봉이 늦게 온다.
    let lines = [
        bar(1, 10_000),
        position(8, 10_000),
        tick(121, 9_700, 1),
        closed(2, 122, "rejected"),
        bar(2, 9_600),
        tick(123, 9_600, 2),
        bar(3, 9_900),
    ];
    assert_eq!(
        external(&always_buy(5), &lines)[2..],
        ["2 sell 8 stop_loss", "", "", "", "3 sell 8 stop_loss"]
    );
}

#[test]
fn a_refusal_at_the_moment_the_bar_closed_waits_for_the_next_bar() {
    // 09:02에 끝난 봉에는 09:02:00의 일이 들지 않는다. 같은 시각의 거절은 그 봉보다 뒤다.
    let lines = [
        bar(1, 10_000),
        position(8, 10_000),
        tick(119, 9_700, 1),
        closed(2, 120, "rejected"),
        bar(2, 9_600),
        bar(3, 9_900),
    ];
    assert_eq!(
        external(&always_buy(5), &lines)[2..],
        ["2 sell 8 stop_loss", "", "", "3 sell 8 stop_loss"]
    );
}

/// 줄마다 낸 주문의 번호와 주문 시각. 시각은 09:00부터 센 초다.
fn order_seconds(lines: &[String]) -> Vec<String> {
    let answers = stream(&always_buy(10), &EXTERNAL, HEADER, lines);
    let orders = answers.iter().flat_map(|answer| {
        let intents = answer.split("\"intents\":[").nth(1).unwrap_or_default();
        intents
            .split("\"order_id\":\"")
            .skip(1)
            .filter_map(|intent| {
                let id = intent.split('"').next()?;
                let time = intent.split("\"ordered_at\":").nth(1)?;
                let time: i64 = time.split(',').next()?.parse().ok()?;
                Some(format!("{id} {}", time - OPEN))
            })
            .collect::<Vec<_>>()
    });
    orders.collect()
}

#[test]
fn a_late_fill_notice_does_not_move_the_stop_order_back_in_time() {
    // 4주만 산 줄 알고 09:03:01에 손절했는데, 나머지 6주가 09:02:59에 이미 체결됐다고 뒤늦게 온다.
    let started = [
        bar(1, 9_900),
        bar(2, 10_000),
        filled(2, 121, 4, 10_000),
        tick(181, 9_700, 42),
    ];
    let lines = [&started[..], &[filled(2, 179, 6, 10_000)]].concat();
    assert_eq!(order_seconds(&lines), ["2 120", "3 181"]);
    // 체결 기록에는 실제로 체결된 시각이 그대로 남는다.
    let answers = stream(&always_buy(10), &EXTERNAL, HEADER, &lines);
    assert!(
        answers[5].contains(r#""at":"2026-12-28T09:02:59+09:00""#),
        "{}",
        answers[5]
    );

    // 통지를 기다리는 사이에 본 시장 체결보다도 앞서지 않는다.
    let later = [tick(184, 9_690, 43), filled(2, 179, 6, 10_000)];
    let lines = [&started[..], &later].concat();
    assert_eq!(order_seconds(&lines), ["2 120", "3 184"]);

    // 앞선 손절 매도가 끝난 뒤에 늦은 통지가 와도 그 매도보다 앞서지 않는다.
    let later = [
        tick(241, 9_690, 43),
        filled(3, 243, 4, 9_690),
        filled(2, 179, 6, 10_000),
    ];
    let lines = [&started[..], &later].concat();
    assert_eq!(order_seconds(&lines), ["2 120", "3 241", "4 243"]);
}

#[test]
fn a_late_bar_does_not_shorten_the_wait_for_the_cancel() {
    // 09:03에 끝난 봉이 09:04:05의 체결보다 늦게 왔다. 거둬 달라고 한 지금부터 한 봉을 기다린다.
    let lines = [
        bar(1, 9_900),
        bar(2, 10_000),
        filled(2, 121, 4, 10_000),
        tick(245, 9_900, 42),
        bar(3, 9_700),
        tick(246, 9_900, 43),
        tick(305, 9_900, 44),
    ];
    assert_eq!(
        external(&always_buy(10), &lines)[3..],
        ["", "cancel 2 stop_loss", "", "3 sell 4 stop_loss"]
    );
}

#[test]
fn a_stop_never_sells_shares_that_another_sale_may_still_sell() {
    // 지정가 매도를 거둬 달라고 했는데 답이 없다. 그 매도는 아직 체결될 수 있다.
    let selling = |shares: i64| {
        format!(
            "stop_loss = 3%
on candle(1m) {{
    if close > 9000원 {{ sell({shares}주, 11000원, 60m) }}
}}
"
        )
    };
    let started = [
        position(10, 10_000),
        bar(1, 10_000),
        tick(70, 9_700, 1),
        bar(2, 9_600),
        bar(3, 9_600),
    ];
    // 10주가 모두 그 매도에 걸려 있으면 더 내지 않고, 거둬졌을 때 판다.
    let lines = [&started[..], &[closed(1, 190, "cancelled")]].concat();
    assert_eq!(
        external(&selling(10), &lines),
        [
            "",
            "1 sell 10 strategy",
            "cancel 1 stop_loss",
            "",
            "",
            "2 sell 10 stop_loss"
        ]
    );
    // 4주만 걸려 있으면 나머지 6주를 먼저 판다. 그 4주는 그 매도가 끝난 뒤 남은 만큼만 판다.
    let later = [
        filled(2, 181, 6, 9_600),
        filled(1, 182, 1, 11_000),
        closed(1, 183, "cancelled"),
    ];
    let lines = [&started[..], &later].concat();
    assert_eq!(
        external(&selling(4), &lines),
        [
            "",
            "1 sell 4 strategy",
            "cancel 1 stop_loss",
            "",
            "2 sell 6 stop_loss",
            "",
            "",
            "3 sell 3 stop_loss"
        ]
    );
}

#[test]
fn bars_that_already_passed_change_nothing_while_running() {
    // S-04. 다시 온 봉, 더 앞선 봉, 다른 종목의 늦은 봉을 받아도 꺼지지 않고 상태도 그대로다.
    let other = |minute: i64| bar(minute, 9_900).replace("990010", "990020");
    let lines = [
        bar(1, 9_900),
        bar(2, 10_000),
        bar(2, 10_000),
        bar(1, 9_900),
        other(1),
        other(2),
        bar(3, 10_000),
    ];
    let answers = stream(&always_buy(10), &EXTERNAL, HEADER, &lines);
    for (place, reason) in [(3, "중복 없이"), (4, "중복 없이"), (5, "마감 시각 순서")]
    {
        let rejected = at(&answers[place], "rejected");
        assert!(rejected.contains(reason), "{rejected}");
        assert_eq!(at(&answers[place], "conditions"), "[]");
    }
    assert_eq!(
        external(&always_buy(10), &lines),
        ["", "2 buy 10 strategy", "", "", "", "", ""]
    );
}

#[test]
fn an_intent_carries_everything_the_account_needs() {
    let source = "stop_loss = 3%
on candle(1m) {
    if close > 9000원 and close > open { buy(10주, close - 10원, 5m) }
}
";
    let lines = [bar(1, 9_900), "2 990010 9990 10000 9990 10000".into()];
    let answers = stream(source, &EXTERNAL, HEADER, &lines);
    let expected = concat!(
        r#""intents":[{"order_id":"1","code":"990010","side":"buy","shares":10,"order_type":"limit","#,
        r#""limit_price":9990,"expires_t":1798416420,"reason":"strategy","ordered_at":1798416120,"signal_price":10000,"#,
        r#""conditions":[{"text":"close > 9000원","left":10000,"right":9000,"unit":"원","passed":true},"#,
        r#"{"text":"close > open","left":10000,"right":9990,"unit":"원","passed":true}]}],"cancels":[]"#
    );
    assert!(answers[2].contains(expected), "{}", answers[2]);
    // 주문을 내지 않은 봉에서도 조건마다 맞았는지 보여 준다.
    assert_eq!(
        list(&answers[1], "conditions", "text passed"),
        ["close > 9000원 true", "close > open false"]
    );
}

#[test]
fn messages_that_cannot_be_read_stop_the_run() {
    let fail = |options: &[&str], line: &str| {
        let output = try_stream(&always_buy(1), options, HEADER, &[line.to_owned()]);
        assert_eq!(output.code, Some(1), "{line}");
        let last = output.stdout.lines().last().unwrap().to_owned();
        assert_eq!(at(&last, "ok"), "false");
        at(&last, "errors.0.message")
    };
    for (line, reason) in [
        ("{", "입력 2행"),
        (r#"{"type":"news"}"#, "type은 order, tick, position"),
        (
            r#"{"type":"tick","code":"990010","price":0,"t":1798416060}"#,
            "0보다 큰 가격",
        ),
        (r#"{"type":"tick","code":"990010","price":100}"#, "Unix 초"),
        (r#"{"type":"tick","price":100,"t":1798416060}"#, "종목 코드"),
        (
            r#"{"type":"position","code":"990010","shares":-1}"#,
            "0 이상의 정수",
        ),
        (
            r#"{"type":"order","order_id":3,"status":"closed","t":1798416060}"#,
            "order_id",
        ),
        (
            r#"{"type":"order","order_id":"3","status":"new","t":1798416060}"#,
            "filled 또는 closed",
        ),
    ] {
        let message = fail(&EXTERNAL, line);
        assert!(message.contains(reason), "{line}\n{message}");
    }
    let message = fail(&SIMULATED, &position(1, 100));
    assert!(message.contains("--external-fills"), "{message}");
}

#[test]
fn the_low_of_a_bar_is_used_only_when_asked() {
    // 명세 8.1의 bar_low_estimate. 100원에 샀고 손절가는 97원이다.
    let source = "stop_loss = 3%
on candle(1m) {
    if close == 100원 { buy(10주) }
}
";
    let bars = |last: &str| {
        let rows = [
            "1 990010 99 99 99 99",
            "2 990010 99 100 99 100",
            "3 990010 100 101 99 101",
            last,
        ];
        table(HEADER, &rows)
    };
    let sold = |last: &str, options: &[&str]| {
        let json = replay_json(source, &bars(last), options);
        let fills = list(&json, "fills", "side price reason is_estimated");
        (at(&json, "stop_mode"), fills[1..].join(","))
    };
    let estimate = ["--stop-mode", "bar_low_estimate"];
    let touched = "4 990010 101 101 97 100";
    let gapped = "4 990010 95 96 94 96";
    assert_eq!(
        sold(touched, &estimate),
        ("bar_low_estimate".into(), "sell 97 stop_loss true".into())
    );
    // 이미 더 낮게 시작했으면 손절가가 아니라 시가에 팔렸다고 본다.
    assert_eq!(sold(gapped, &estimate).1, "sell 95 stop_loss true");
    assert_eq!(sold("4 990010 101 101 98 100", &estimate).1, "");
}

#[test]
fn the_default_judges_the_close_of_each_bar() {
    let source = "stop_loss = 3%
on candle(1m) {
    if close == 100원 { buy(10주) }
}
";
    let bars = open_close(&[(99, 99), (99, 100), (100, 101), (101, 97), (96, 96)]);
    let json = replay_json(source, &bars, &[]);
    assert_eq!(at(&json, "stop_mode"), "bar_close");
    assert_eq!(
        list(&json, "fills", "bar_close_time side price reason"),
        ["09:03 buy 100 strategy", "09:05 sell 96 stop_loss"]
    );
    // 파일에는 체결이 없다. 다른 방법으로 몰래 바꾸지 않고 쓸 수 없다고 말한다.
    let error = common::try_replay(source, &bars, &SIMULATED);
    assert_eq!(error.code, Some(2));
    assert!(
        error.stderr.contains("trade_tick으로 손절할 수 없습니다"),
        "{}",
        error.stderr
    );
}

#[test]
fn a_chart_cannot_send_orders() {
    // X19의 마지막. 차트 전략을 주문하는 실행으로 켜면 시작하지 않는다.
    let source = "chart\non candle(1m) {\n    draw(close)\n}\n";
    let output = try_stream(source, &EXTERNAL, HEADER, &[]);
    assert_eq!(output.code, Some(1));
    assert!(output.stdout.contains("차트 전략은 주문을 내지 않습니다"));
    assert!(replay_error(source, "close\n100\n", &[]).contains("bar_close_time"));
}

#[test]
fn a_stop_loss_survives_a_division_by_zero() {
    // X06. 시가와 종가가 같은 봉에서 사는 조건은 모름이 되지만, 그 봉에서 손절은 그대로 나간다.
    let source = "stop_loss = 3%
on candle(1m) {
    if (high - low) / (close - open) > 100% { buy(5주) }
}
";
    let bought = "2 990010 10000 10100 10000 10050".to_owned();
    let lines = [
        bar(1, 10_000),
        bought,
        filled(1, 121, 5, 10_000),
        bar(3, 9_600),
    ];
    let wanted = ["", "1 buy 5 strategy", "", "2 sell 5 stop_loss"];
    assert_eq!(external(source, &lines), wanted);
}
