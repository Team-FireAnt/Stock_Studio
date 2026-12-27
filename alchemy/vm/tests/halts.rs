//! 거래정지로 체결되지 않은 주문에 이유가 남는지 확인한다. 기록의 모양은 수집기의 `market_events`를 따른다.

use alchemy_vm::halts::Halts;
use std::fs;
use std::process::Command;

const STRATEGY: &str = "guard { stop_loss = 3% }
on candle(1m) {
    if close > open { buy(5주) }
}
";

/// `(봉이 끝난 시각, 시가, 종가)`로 시세 파일을 만들어 실행한다.
fn run(name: &str, bars: &[(i64, i64, i64)], halts: &str) -> Vec<String> {
    let folder = std::env::temp_dir().join(format!("alchemy-halts-{}-{name}", std::process::id()));
    fs::create_dir_all(&folder).unwrap();
    let mut text = String::from("stock.ticker\tbar_close_time\topen\tclose\n");
    for (time, open, close) in bars {
        text += &format!("042700\t{time}\t{open}\t{close}\n");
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
    assert!(output.status.success(), "{output:?}");
    let text = String::from_utf8(output.stdout).unwrap();
    text.lines().map(|line| line.replace('\t', " ")).collect()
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
            "1 600 intent buy 5 strategy",
            "2 4200 unfilled buy 5 halted"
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
            "2 660 fill buy 5 100",
            "2 660 intent sell 5 stop_loss",
            "3 4200 unfilled sell 5 halted",
            "3 4200 intent sell 5 stop_loss",
            "4 4260 fill sell 5 89 -55",
        ]
    );
}

#[test]
fn halt_at_the_end_is_not_reported_as_end_of_data() {
    let bars = [(600, 100, 101)];
    let halted = run("end", &bars, "042700\t890\ton\n");
    assert_eq!(halted[1], "1 600 unfilled buy 5 halted");
    let halted_later = run("later", &bars, "042700\t90000\ton\n");
    assert_eq!(halted_later[1], "1 600 unfilled buy 5 end_of_data");
}

#[test]
fn quiet_minutes_without_a_halt_still_fill() {
    // 거래가 없던 시간일 뿐이면 다음에 온 봉에서 체결한다. 다른 종목의 정지는 상관없다.
    let events = run(
        "quiet",
        &[(600, 100, 101), (4200, 90, 90)],
        "000660\t780\ton\n",
    );
    assert_eq!(events[1], "2 4200 fill buy 5 90");
}

#[test]
fn consecutive_bars_mean_trading_did_not_stop() {
    let events = run(
        "next",
        &[(600, 100, 101), (660, 100, 100)],
        "042700\t590\ton\n",
    );
    assert_eq!(events[1], "2 660 fill buy 5 100");
}

#[test]
fn halt_inside_the_ordering_bar_blocks_the_order() {
    let halts = Halts::parse("stock.ticker\tts\tstate\n042700\t590\ton\n").unwrap();
    assert!(halts.has_blocked_order("042700", 600, 60, Some(4140)));
}

#[test]
fn broken_halt_files_are_rejected_with_the_row() {
    let cases = [
        ("symbol\tts\tstate\n", "stock.ticker, ts, state"),
        ("stock.ticker\tts\tstate\n042700\t1\n", "2행: 열 개수"),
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
