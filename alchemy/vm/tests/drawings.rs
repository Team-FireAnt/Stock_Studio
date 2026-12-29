//! `--no-drawings`가 선, 표식, 기준선만 빼고 나머지 결과는 그대로 두는지 확인한다.

use std::process::{Command, Output};

use serde_json::{json, Value};

const STRATEGY: &str = "guard { stop_loss = 3% }
on candle(1m) {
    average = sma(close, 2)
    rising = close > average
    signal up = rising
    plot(average)
    marker(rising, \"상승\")
    hline(100원)
    if rising { buy(5주) }
}
";
const BARS: &str = "bar_close_time\tstock.ticker\topen\tclose
60\tA\t100\t100
120\tA\t100\t102
180\tA\t102\t104
240\tA\t104\t90
300\tA\t90\t95
";

fn run(name: &str, options: &[&str]) -> Output {
    let folder = std::env::temp_dir();
    let strategy = folder.join(format!(
        "alchemy-drawings-{name}-{}.alc",
        std::process::id()
    ));
    let prices = strategy.with_extension("tsv");
    std::fs::write(&strategy, STRATEGY).unwrap();
    std::fs::write(&prices, BARS).unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_alchemy-vm"))
        .args([&strategy, &prices])
        .args(options)
        .output()
        .unwrap();
    std::fs::remove_file(strategy).unwrap();
    std::fs::remove_file(prices).unwrap();
    output
}

fn run_json(name: &str, options: &[&str]) -> Value {
    let options = [&["--json", "--cash", "10000"], options].concat();
    serde_json::from_slice(&run(name, &options).stdout).unwrap()
}

#[test]
fn only_the_drawings_are_left_out() {
    let mut expected = run_json("all", &[]);
    assert_eq!(expected["fills"].as_array().unwrap().len(), 2, "{expected}");
    for name in ["plots", "markers", "hlines"] {
        assert_ne!(expected[name], json!([]), "{name}");
        expected[name] = json!([]);
    }
    assert_ne!(expected["signals"], json!([]));
    assert_eq!(run_json("none", &["--no-drawings"]), expected);
}

#[test]
fn text_output_does_not_take_the_option() {
    assert!(!run("text", &["--no-drawings"]).status.success());
}
