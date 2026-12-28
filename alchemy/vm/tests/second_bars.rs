//! 초봉 전략이 분봉과 똑같이 돌아가는지, 봉 길이가 다르면 알려 주는지 확인한다.

use alchemy_vm::compiler::compile;
use alchemy_vm::module::Module;
use serde_json::Value;
use std::fs;
use std::process::Command;

const COLUMNS: &str = "bar_open_time\tbar_close_time\topen\tclose";

fn create_strategy(period: &str) -> String {
    format!(
        "guard {{ stop_loss = 3% }}
on candle({period}) {{
    average = sma(close, 2)
    plot(average)
    if close > average {{ buy(5주) }}
}}
"
    )
}

/// `prices`는 봉마다의 `(시가, 종가)`다. 빈 봉 없이 `bar_seconds`마다 하나씩 있다.
fn run(name: &str, period: &str, bar_seconds: i64, prices: &[(i64, i64)]) -> Value {
    let folder = std::env::temp_dir().join(format!("alchemy-second-{}-{name}", std::process::id()));
    fs::create_dir_all(&folder).unwrap();
    let mut bars = format!("{COLUMNS}\n");
    let mut opened_at = 0;
    for (open, close) in prices {
        let closed_at = opened_at + bar_seconds;
        bars += &format!("{opened_at}\t{closed_at}\t{open}\t{close}\n");
        opened_at = closed_at;
    }
    fs::write(folder.join("strategy.alc"), create_strategy(period)).unwrap();
    fs::write(folder.join("bars.tsv"), bars).unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_alchemy-vm"))
        .arg(folder.join("strategy.alc"))
        .arg(folder.join("bars.tsv"))
        .arg("--json")
        .output()
        .unwrap();
    fs::remove_dir_all(&folder).unwrap();
    serde_json::from_slice(&output.stdout).unwrap()
}

fn read_error(source: &str) -> String {
    compile(source).err().expect("에러가 나야 합니다.").message
}

#[test]
fn ten_second_bars_trade_like_minute_bars() {
    let prices = [(100, 100), (100, 103), (104, 104), (104, 100), (99, 99)];
    let seconds = run("ten", "10s", 10, &prices);
    let minutes = run("minute", "1m", 60, &prices);

    assert_eq!(seconds["interval"], "10s");
    assert_eq!(seconds["fills"][0]["price"], 104);
    assert_eq!(
        seconds["fills"][0]["bar_close_time"],
        "1970-01-01T09:00:30+09:00"
    );
    assert_eq!(seconds["fills"][1]["price"], 99);
    assert_eq!(seconds["return_pct"], minutes["return_pct"]);
    assert_eq!(seconds["trade_count"], minutes["trade_count"]);
}

#[test]
fn one_second_bars_run() {
    let report = run("one", "1s", 1, &[(100, 100), (100, 103), (104, 104)]);
    assert_eq!(report["interval"], "1s");
    assert_eq!(report["fills"][0]["price"], 104);
}

#[test]
fn bars_of_another_length_are_rejected() {
    let report = run("length", "10s", 60, &[(100, 100)]);
    assert_eq!(report["ok"], false);
    let message = report["errors"][0]["message"].as_str().unwrap();
    assert!(
        message.contains("봉 길이가 전략 주기와 다릅니다"),
        "{message}"
    );
}

#[test]
fn saved_modules_keep_the_bar_length() {
    let cases = [
        ("10s", "ALCHEMY 1 10s "),
        ("90s", "ALCHEMY 1 90s "),
        // 분은 예전 파일과 같은 모양으로 적는다.
        ("5m", "ALCHEMY 1 5 "),
        ("60s", "ALCHEMY 1 1 "),
    ];
    for (period, header) in cases {
        let module = compile(&create_strategy(period)).unwrap();
        let text = module.to_text().unwrap();
        assert!(text.starts_with(header), "{text}");
        assert!(Module::load(&text).unwrap().period == module.period);
    }
}

#[test]
fn broken_bar_lengths_are_rejected() {
    for period in ["0s", "0m", "3932101s", "65536m", "10"] {
        let message = read_error(&create_strategy(period));
        assert!(message.contains("주기는 1m이나 10s처럼"), "{message}");
    }
    assert!(read_error(&create_strategy("1.5s")).contains("정수"));
    for period in ["0", "0s", "x", "10ss", "-1", "4294967295"] {
        let text = format!("ALCHEMY 1 {period} 0\nOUTPUTS\n");
        assert!(Module::load(&text).is_err(), "{period}");
    }
}

#[test]
fn within_still_looks_back_in_minutes() {
    let create_source =
        |time| format!("on candle(10s) {{\n    signal vi = within(stock.vi.started, {time})\n}}\n");
    assert!(compile(&create_source("1m")).is_ok());
    assert!(compile(&create_source("60s")).is_ok());
    assert!(read_error(&create_source("30s")).contains("10m처럼"));
}
