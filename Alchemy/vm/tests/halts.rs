//! 거래정지로 체결되지 못한 주문(명세 5.6, 10.2의 `--halts`). 모든 종목과 기록은 지어낸 것이다.

mod common;

use alchemy_vm::halts::Halts;
use common::{only, replay_with, table, try_replay, Scratch, OPEN};

const HEADER: &str = "stock.ticker\tts\tstate\n";
const STRATEGY: &str = "guard { stop_loss = 3% }
on candle(1m) {
    if close > open { buy(5주) }
}
";

/// `(09:00에서 몇 초 뒤, 상태)`를 990010의 기록으로 적는다.
fn records(records: &[(i64, &str)]) -> String {
    let rows = records
        .iter()
        .map(|(second, state)| format!("990010\t{}\t{state}\n", OPEN + second));
    HEADER.to_string() + &rows.collect::<String>()
}

/// 봉과 정지 기록을 넣고 체결된 것과 안 된 것을 본다. 1분 봉은 장의 첫 봉이라 비워 둔다.
fn run(rest: &[&str], halts: &str) -> Vec<String> {
    let bars = [&["1 990010 100 100"], rest].concat();
    let bars = table("bar_close_time stock.ticker open close", &bars);
    let scratch = Scratch::new();
    let halts = scratch.write("halts.tsv", halts);
    let lines = replay_with(STRATEGY, &bars, &["--halts", &halts]);
    only(&lines, &["fill", "unfilled"])
}

fn blocks(records: &str, last: (i64, i64), next_open: Option<i64>) -> bool {
    let halts = Halts::parse(&format!("{HEADER}{records}")).unwrap();
    halts.blocks_order("990010", last.0, last.1, next_open)
}

#[test]
fn an_order_is_dropped_when_trading_stops_before_the_next_bar() {
    let halts = records(&[(130, "on"), (3500, "off")]);
    assert_eq!(
        run(&["2 990010 100 101", "60 990010 90 90"], &halts),
        ["3 unfilled buy 5 halted"]
    );
    // 거래가 뜸했을 뿐이면 다음에 온 봉에서 체결한다. 다른 종목의 정지는 상관없다.
    let other = halts.replace("990010", "990020");
    assert_eq!(
        run(&["2 990010 100 101", "60 990010 90 90"], &other),
        ["3 fill buy 5 90"]
    );
    // 봉이 바로 이어졌으면 거래가 멈춘 적이 없다.
    assert_eq!(
        run(
            &["2 990010 100 101", "3 990010 100 100"],
            &records(&[(110, "on")])
        ),
        ["3 fill buy 5 100"]
    );
}

#[test]
fn a_stop_loss_is_ordered_again_after_the_halt() {
    let bars = [
        "2 990010 100 101",
        "3 990010 100 96",
        "60 990010 90 90",
        "61 990010 89 89",
    ];
    assert_eq!(
        run(&bars, &records(&[(200, "on")])),
        [
            "3 fill buy 5 100",
            "4 unfilled sell 5 halted",
            "5 fill sell 5 89 -55"
        ]
    );
}

#[test]
fn the_end_of_the_input_says_why_the_order_never_filled() {
    let bars = ["2 990010 100 101"];
    // 정지 목록은 5분마다 확인하므로 마지막 봉에서 300초 뒤까지 본다.
    for (second, reason) in [(420, "halted"), (421, "end_of_data")] {
        assert_eq!(
            run(&bars, &records(&[(second, "on")])),
            [format!("2 unfilled buy 5 {reason}")]
        );
    }
}

#[test]
fn only_a_halt_that_is_still_on_blocks_the_order() {
    // 15분봉이 900초에 끝나며 주문했고, 거래가 없어 다음 봉은 1,800초에 시작한다.
    let bar = (0, 900);
    let row = |time: i64, state: &str| format!("990010\t{time}\t{state}\n");
    let cases = [
        (row(300, "on") + &row(600, "off"), false),
        (row(300, "on") + &row(900, "off"), false), // 주문을 낸 순간에 풀렸다
        (row(300, "on") + &row(901, "off"), true),
        (row(300, "on") + &row(600, "off") + &row(840, "on"), true), // 다시 멈췄다
        (row(300, "on") + "990020\t600\toff\n", true),               // 풀린 것은 다른 종목이다
        (row(0, "on"), false), // 그 봉에서 거래가 있었으니 그 전에 끝난 정지다
        (row(1800, "on"), true),
        (row(1801, "on"), false),
        (String::new(), false),
    ];
    for (records, expected) in cases {
        assert_eq!(blocks(&records, bar, Some(1800)), expected, "{records}");
    }
    assert!(!blocks(&row(300, "on"), bar, Some(900)));
}

#[test]
fn a_broken_file_is_refused_with_its_row() {
    for (text, expected) in [
        ("symbol\tts\tstate\n", "stock.ticker, ts, state"),
        (
            "stock.ticker\tts\tstate\n990010\t1\n",
            "2행: 열이 세 개여야",
        ),
        (
            "stock.ticker\tts\tstate\n \t1\ton\n",
            "2행: stock.ticker가 비어",
        ),
        (
            "stock.ticker\tts\tstate\n990010\t1\ton\n990010\tx\ton\n",
            "3행: ts는 Unix 초로",
        ),
        (
            "stock.ticker\tts\tstate\n990010\t1\tstop\n",
            "2행: state는 on 또는 off",
        ),
    ] {
        let error = Halts::parse(text).expect_err("틀린 파일을 받았습니다.");
        assert!(error.contains(expected), "{error}");
    }
}

#[test]
fn a_blank_stock_code_is_refused_when_halts_are_given() {
    let scratch = Scratch::new();
    let halts = scratch.write("halts.tsv", HEADER);
    let bars = table("bar_close_time stock.ticker open close", &["1 - 100 100"]);
    let output = try_replay(STRATEGY, &bars, &["--halts", &halts]);
    assert_eq!((output.code, output.stdout.as_str()), (Some(1), ""));
    assert!(
        output.stderr.contains("입력 2행: stock.ticker가 비어"),
        "{}",
        output.stderr
    );
}
