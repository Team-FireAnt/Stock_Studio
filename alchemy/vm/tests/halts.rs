//! 거래정지로 체결되지 않은 주문에 이유가 남는지 확인한다. 기록의 모양은 수집기의 `market_events`를 따른다.

use alchemy_vm::halts::Halts;
use std::fs;
use std::process::{Command, Output};

const STRATEGY: &str = "guard { stop_loss = 3% }
on candle(1m) {
    if close > open { buy(5주) }
}
";

/// `(봉이 끝난 시각, 시가, 종가)`로 시세 파일을 만들어 실행한다.
fn run(name: &str, bars: &[(i64, i64, i64)], halts: &str) -> Vec<String> {
    let output = run_stock(name, "042700", bars, halts);
    assert!(output.status.success(), "{output:?}");
    let text = String::from_utf8(output.stdout).unwrap();
    text.lines().map(|line| line.replace('\t', " ")).collect()
}

fn run_stock(name: &str, stock_code: &str, bars: &[(i64, i64, i64)], halts: &str) -> Output {
    let folder = std::env::temp_dir().join(format!("alchemy-halts-{}-{name}", std::process::id()));
    fs::create_dir_all(&folder).unwrap();
    // 그날 첫 봉에서는 사지 않으므로 조건이 맞지 않는 봉을 앞에 둔다.
    let mut text =
        format!("stock.ticker\tbar_close_time\topen\tclose\n{stock_code}\t540\t100\t100\n");
    for (time, open, close) in bars {
        text += &format!("{stock_code}\t{time}\t{open}\t{close}\n");
    }
    fs::write(folder.join("strategy.alc"), STRATEGY).unwrap();
    fs::write(folder.join("bars.tsv"), text).unwrap();
    fs::write(
        folder.join("halts.tsv"),
        format!("stock.ticker\tts\tstate\n{halts}"),
    )
    .unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_alchemy-vm"))
        .arg(folder.join("strategy.alc"))
        .arg(folder.join("bars.tsv"))
        .arg("--halts")
        .arg(folder.join("halts.tsv"))
        .output()
        .unwrap();
    fs::remove_dir_all(&folder).unwrap();
    output
}

fn parse_halts(rows: &str) -> Halts {
    Halts::parse(&format!("stock.ticker\tts\tstate\n{rows}")).unwrap()
}

#[test]
fn halt_before_the_next_bar_cancels_the_order() {
    let events = run(
        "gap",
        &[(600, 100, 101), (4200, 90, 90)],
        "042700\t780\ton\n042700\t4300\toff\n",
    );
    assert_eq!(
        events,
        [
            "2 600 intent buy 5 strategy",
            "3 4200 unfilled buy 5 halted"
        ]
    );
}

#[test]
fn stop_loss_is_ordered_again_after_the_halt() {
    let events = run(
        "stop",
        &[
            (600, 100, 101),
            (660, 100, 96),
            (4200, 90, 90),
            (4260, 89, 89),
        ],
        "042700\t700\ton\n",
    );
    assert_eq!(
        events[1..],
        [
            "3 660 fill buy 5 100",
            "3 660 intent sell 5 stop_loss",
            "4 4200 unfilled sell 5 halted",
            "4 4200 intent sell 5 stop_loss",
            "5 4260 fill sell 5 89 -55",
        ]
    );
}

#[test]
fn halt_at_the_end_is_not_reported_as_end_of_data() {
    let bars = [(600, 100, 101)];
    let halted = run("end", &bars, "042700\t890\ton\n");
    assert_eq!(halted[1], "2 600 unfilled buy 5 halted");
    let halted_later = run("later", &bars, "042700\t90000\ton\n");
    assert_eq!(halted_later[1], "2 600 unfilled buy 5 end_of_data");
}

#[test]
fn quiet_minutes_without_a_halt_still_fill() {
    // 거래가 없던 시간일 뿐이면 다음에 온 봉에서 체결한다. 다른 종목의 정지는 상관없다.
    let events = run(
        "quiet",
        &[(600, 100, 101), (4200, 90, 90)],
        "000660\t780\ton\n",
    );
    assert_eq!(events[1], "3 4200 fill buy 5 90");
}

#[test]
fn consecutive_bars_mean_trading_did_not_stop() {
    let events = run(
        "next",
        &[(600, 100, 101), (660, 100, 100)],
        "042700\t590\ton\n",
    );
    assert_eq!(events[1], "3 660 fill buy 5 100");
}

#[test]
fn halt_inside_the_ordering_bar_blocks_the_order() {
    let halts = parse_halts("042700\t590\ton\n");
    assert!(halts.has_blocked_order("042700", 600, 60, Some(4140)));
}

#[test]
fn halt_lifted_before_the_order_does_not_block_it() {
    // 15분봉이 900초에 끝나며 주문했고, 거래가 없어 다음 봉은 1800초에 시작한다.
    let lifted = parse_halts("042700\t300\ton\n042700\t600\toff\n");
    assert!(!lifted.has_blocked_order("042700", 900, 900, Some(1800)));
    assert!(!lifted.has_blocked_order("042700", 900, 900, None));

    let continued = parse_halts("042700\t300\ton\n042700\t1200\toff\n");
    assert!(continued.has_blocked_order("042700", 900, 900, Some(1800)));
    assert!(continued.has_blocked_order("042700", 900, 900, None));
}

#[test]
fn halt_that_starts_again_blocks_the_order() {
    let halts = parse_halts("042700\t300\ton\n042700\t600\toff\n042700\t840\ton\n");
    assert!(halts.has_blocked_order("042700", 900, 900, Some(1800)));
}

#[test]
fn another_stock_being_lifted_does_not_end_the_halt() {
    let halts = parse_halts("042700\t300\ton\n000660\t600\toff\n");
    assert!(halts.has_blocked_order("042700", 900, 900, Some(1800)));
}

#[test]
fn order_after_the_halt_is_lifted_fills_at_the_next_bar() {
    let events = run(
        "lifted",
        &[(600, 100, 101), (4200, 90, 90)],
        "042700\t560\ton\n042700\t590\toff\n",
    );
    assert_eq!(events[1], "3 4200 fill buy 5 90");
}

#[test]
fn blank_stock_codes_are_rejected_when_halts_are_given() {
    let halts = "042700\t780\ton\n";
    for code in ["", "  "] {
        let output = run_stock("blank", code, &[(600, 100, 101), (4200, 90, 90)], halts);
        assert!(!output.status.success(), "{output:?}");
        assert!(output.stdout.is_empty(), "{output:?}");
        let error = String::from_utf8(output.stderr).unwrap();
        assert!(error.contains("입력 2행: stock.ticker"), "{error}");
    }
}

#[test]
fn broken_halt_files_are_rejected_with_the_row() {
    let cases = [
        ("symbol\tts\tstate\n", "stock.ticker, ts, state"),
        ("stock.ticker\tts\tstate\n042700\t1\n", "2행: 열 개수"),
        ("stock.ticker\tts\tstate\n \t1\ton\n", "2행: stock.ticker"),
        (
            "stock.ticker\tts\tstate\n042700\tx\ton\n",
            "2행: 잘못된 Unix 초: x",
        ),
        (
            "stock.ticker\tts\tstate\n042700\t1\tstop\n",
            "2행: state에는 on 또는 off",
        ),
    ];
    for (text, expected) in cases {
        let error = Halts::parse(text).err().expect("에러가 나야 합니다.");
        assert!(error.contains(expected), "{error}");
    }
}
