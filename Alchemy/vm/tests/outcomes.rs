//! 신호가 맞은 뒤의 수익률(명세 10.11, X29, X30). 기대하는 값은 모두 손으로 셈한 것이다.

mod common;

use common::{at, list, open_close, replay_json, table, try_replay, OPEN};

const HIGH: &str = "on candle(1m) {
    signal 높음 = close >= 110원
}
";
const HEADER: &str = "bar_close_time stock.ticker open close";
const TALLY: &str = "count excluded mean_pct rise_pct median_pct";

fn after(source: &str, bars: &str, options: &[&str]) -> String {
    replay_json(source, bars, &[&["--after"], options].concat())
}

fn signals(json: &str) -> Vec<String> {
    list(json, "after_signals.signals", TALLY)
}

fn baseline(json: &str) -> String {
    at(json, "after_signals.baseline")
}

fn high(rows: &[&str], minutes: &str) -> String {
    after(HIGH, &table(HEADER, rows), &[minutes])
}

#[test]
fn returns_run_from_the_next_open_and_count_each_start_once() {
    let bars = open_close(&[
        (100, 100),
        (100, 110), // 처음 맞음. 3번 봉 시가 120에서 4번 봉 종가 126까지 +5%
        (120, 110),
        (115, 126),
        (126, 100),
        (100, 110), // 다시 맞음. 7번 봉 시가 100에서 8번 봉 종가 90까지 -10%
        (100, 100),
        (90, 90),
        (90, 115), // 2분이 지나기 전에 봉이 끝난다
        (115, 115),
    ]);
    let json = after(HIGH, &bars, &["2"]);
    assert_eq!(at(&json, "after_signals.minutes"), "2");
    assert_eq!(signals(&json), ["2 1 -2.5 50 -2.5"]);
    // 봉마다 샀다면 +10, +5, -13.0435, -12.6984, 0, -10, +27.7778, +27.7778%다.
    assert_eq!(
        baseline(&json),
        "{count:8 excluded:2 mean_pct:4.3517 rise_pct:50}"
    );
}

#[test]
fn the_median_ignores_one_large_move() {
    let bars = open_close(&[
        (100, 110),
        (100, 101),
        (100, 110),
        (100, 103),
        (100, 110),
        (100, 200),
        (100, 100),
    ]);
    // +1%, +3%, +100%. 6번 봉도 110원을 넘지만 앞의 봉에서 이어진 것이라 세지 않는다.
    assert_eq!(signals(&after(HIGH, &bars, &["1"])), ["3 0 34.6667 100 3"]);
}

#[test]
fn minutes_without_trades_use_the_last_close() {
    // 2번 봉의 시가(09:01)에 사서 09:06까지 본다. 그사이 마지막 종가는 3번 봉의 105원이다.
    let json = high(
        &[
            "1 990010 100 110",
            "2 990010 100 100",
            "3 990010 100 105",
            "9 990010 100 200",
        ],
        "5",
    );
    assert_eq!(signals(&json), ["1 1 5 100 5"]);
}

#[test]
fn a_session_that_ends_first_is_excluded() {
    let next_day = 24 * 60;
    let json = high(
        &[
            "1 990010 100 110",
            "2 990010 100 110",
            // 날이 바뀌면 이어진 것이 아니라 새로 맞은 것이다.
            &format!("{} 990010 100 110", next_day + 1),
            &format!("{} 990010 100 104", next_day + 2),
        ],
        "2",
    );
    assert_eq!(signals(&json), ["0 2 null null null"]);
    // 장 전 거래에서 맞은 것을 정규장의 시가로 사지 않는다.
    let json = high(
        &["-10 990010 100 110", "1 990010 100 100", "2 990010 100 100"],
        "1",
    );
    assert_eq!(signals(&json), ["0 1 null null null"]);
    assert_eq!(
        baseline(&json),
        "{count:1 excluded:2 mean_pct:0 rise_pct:0}"
    );
}

#[test]
fn an_unknown_price_is_excluded() {
    let no_open = high(&["1 990010 100 110", "2 990010 - 100"], "1");
    let no_close = high(&["1 990010 100 110", "2 990010 100 -"], "1");
    assert_eq!(signals(&no_open), ["0 1 null null null"]);
    assert_eq!(signals(&no_close), ["0 1 null null null"]);
}

#[test]
fn stocks_are_pooled_without_cash() {
    let json = high(
        &[
            "1 990010 100 110",
            "1 990020 100 110",
            "2 990010 100 102",
            "2 990020 100 104",
        ],
        "1",
    );
    assert_eq!(signals(&json), ["2 0 3 100 3"]);
}

#[test]
fn preparing_bars_are_not_counted() {
    let bars = open_close(&[(100, 110), (100, 110), (100, 100), (100, 110), (100, 120)]);
    let from = (OPEN + 120).to_string();
    // 2번 봉은 준비하는 봉에서부터 이어서 맞았다.
    let json = after(HIGH, &bars, &["1", "--trade-from", &from]);
    assert_eq!(signals(&json), ["1 0 20 100 20"]);
}

#[test]
fn each_signal_is_counted_apart_and_nothing_else_changes() {
    let source = "on candle(1m) {
    signal 높음 = close >= 110원
    signal 아주높음 = close >= 120원
}
";
    let bars = open_close(&[(100, 110), (100, 120), (100, 90)]);
    let json = after(source, &bars, &["1"]);
    assert_eq!(
        list(&json, "after_signals.signals", "name count mean_pct"),
        ["높음 1 20", "아주높음 1 -10"]
    );
    // 뒤의 봉을 기다려 셈한 것은 전략의 결과를 바꾸지 않는다.
    let plain = replay_json(source, &bars, &[]);
    let (shared, _) = json.split_once(",\"after_signals\"").unwrap();
    assert_eq!(format!("{shared}}}\n"), plain);
}

#[test]
fn requests_that_cannot_be_counted_are_refused() {
    let bars = open_close(&[(100, 110)]);
    let five = "on candle(5m) {\n    signal 높음 = close >= 110원\n}\n";
    let silent = "on candle(1m) {\n    plot(close)\n}\n";
    for (source, minutes, reason) in [
        (five, "7", "5의 배수"),
        (HIGH, "0", "1의 배수"),
        (HIGH, "721", "720 이하"),
        (silent, "5", "신호가 없습니다"),
    ] {
        let output = try_replay(source, &bars, &["--json", "--after", minutes]);
        assert_eq!(output.code, Some(1), "{}", output.stdout);
        assert!(output.stdout.contains(reason), "{}", output.stdout);
    }
    let no_open = table("bar_close_time stock.ticker close", &["1 990010 110"]);
    let output = try_replay(HIGH, &no_open, &["--json", "--after", "1"]);
    assert!(output.stdout.contains("필요한 입력 열: open"));
}
