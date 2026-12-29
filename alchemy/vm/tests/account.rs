//! 처음 가진 돈, 수수료와 세금, 여러 종목을 한 계좌로 돌린 결과를 확인한다.

use std::io::Write;
use std::process::{Command, Output, Stdio};

use serde_json::{json, Value};

const COSTS: [&str; 6] = ["--cash", "1000000", "--fee", "0.015", "--tax", "0.2"];
const STRATEGY: &str = "guard { stop_loss = 30% }
on candle(1m) {
    plot(close)
    if close == 10000원 or close >= 500000원 { buy(10주) }
    if close >= 12000원 and close < 500000원 { sell(4주) }
}
";
/// A는 사서 나눠 팔고, B는 10주에 500만 원이라 살 수 없다.
/// 그날 첫 봉에서는 사지 않으므로 조건이 맞지 않는 봉으로 시작한다.
const BARS: [&str; 10] = [
    "60\tA\t9000\t9000",
    "60\tB\t9000\t9000",
    "120\tA\t10000\t10000",
    "120\tB\t500000\t500000",
    "180\tA\t10000\t12000",
    "180\tB\t500000\t400000",
    "240\tA\t12500\t11000",
    "300\tA\t11000\t5000",
    "300\tB\t400000\t400000",
    "360\tA\t5000\t5000",
];

fn run(name: &str, options: &[&str], bars: &[&str]) -> Output {
    let path = std::env::temp_dir().join(format!("alchemy-{name}-{}.alc", std::process::id()));
    std::fs::write(&path, STRATEGY).unwrap();
    let mut child = Command::new(env!("CARGO_BIN_EXE_alchemy-vm"))
        .arg(&path)
        .arg("--stream")
        .args(options)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    let input = format!(
        "bar_close_time\tstock.ticker\topen\tclose\n{}\n",
        bars.join("\n")
    );
    // 옵션이나 봉이 틀리면 다 넣기 전에 꺼진다. 이유는 출력에서 읽는다.
    let _ = child.stdin.take().unwrap().write_all(input.as_bytes());
    let output = child.wait_with_output().unwrap();
    std::fs::remove_file(path).unwrap();
    output
}

fn run_stream(name: &str, options: &[&str], bars: &[&str]) -> Vec<Value> {
    let output = String::from_utf8(run(name, options, bars).stdout).unwrap();
    let lines = output.lines();
    lines
        .map(|line| serde_json::from_str(line).unwrap())
        .collect()
}

fn run_file(name: &str, options: &[&str], bars: &[&str]) -> Value {
    let folder = std::env::temp_dir();
    let strategy = folder.join(format!("alchemy-{name}-file-{}.alc", std::process::id()));
    let prices = strategy.with_extension("tsv");
    std::fs::write(&strategy, STRATEGY).unwrap();
    let text = format!(
        "bar_close_time\tstock.ticker\topen\tclose\n{}\n",
        bars.join("\n")
    );
    std::fs::write(&prices, text).unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_alchemy-vm"))
        .args([&strategy, &prices])
        .arg("--json")
        .args(options)
        .output()
        .unwrap();
    std::fs::remove_file(strategy).unwrap();
    std::fs::remove_file(prices).unwrap();
    serde_json::from_slice(&output.stdout).unwrap()
}

/// 목록의 항목마다 `fields`의 값만 뽑는다.
fn pick(items: &Value, fields: &[&str]) -> Value {
    let items = items.as_array().unwrap().iter();
    items
        .map(|item| fields.iter().map(|field| item[*field].clone()).collect())
        .collect::<Vec<Value>>()
        .into()
}

fn read_error(results: &[Value]) -> &str {
    let last = results.last().unwrap();
    assert_eq!(last["ok"], false);
    last["errors"][0]["message"].as_str().unwrap()
}

#[test]
fn stocks_share_one_account_and_pay_costs() {
    let result = run_file("costs", &COSTS, &BARS);
    assert_eq!(result["ok"], true, "{result}");
    assert_eq!(result["code"], Value::Null);
    let fields = ["code", "side", "shares", "price", "fee", "tax", "profit"];
    // 살 때 낸 수수료 15원은 4주에 6원, 6주에 9원씩 나눠 뺀다.
    let expected = json!([
        ["A", "buy", 10, 10000, 15, 0, null],
        ["A", "sell", 4, 12500, 7, 100, 9887],
        ["A", "sell", 6, 5000, 4, 60, -30073]
    ]);
    assert_eq!(pick(&result["fills"], &fields), expected);
    let unfilled = pick(&result["unfilled"], &["code", "shares", "reason"]);
    assert_eq!(unfilled, json!([["B", 10, "no_cash"]]));
    // 다 팔면 평가 금액은 처음 가진 돈에 손익을 모두 더한 값이다.
    let equity = [1_000_000, 1_000_000, 1_019_985, 1_015_878, 979_878, 979_814];
    assert_eq!(
        pick(&result["equity"], &["value"]),
        json!(equity.map(|value| [value]))
    );
    assert_eq!(result["return_pct"], json!(-20.182973));
    assert_eq!(result["trade_count"], 1);
    assert_eq!(pick(&result["plots"], &["code"]), json!([["A"], ["B"]]));
}

#[test]
fn merged_stream_matches_the_file_run() {
    let expected = run_file("merge", &COSTS, &BARS);
    assert_eq!(expected["ok"], true);
    let results = run_stream("merge", &COSTS, &BARS);
    for name in ["fills", "unfilled"] {
        let items = results
            .iter()
            .flat_map(|result| result[name].as_array().unwrap().clone());
        assert_eq!(Value::from_iter(items), expected[name], "{name}");
    }
    // 같은 시각의 평가 금액은 나중에 온 것으로 바꾼다.
    let mut equity: Vec<Value> = Vec::new();
    for point in results
        .iter()
        .flat_map(|result| result["equity"].as_array().unwrap())
    {
        equity.retain(|other| other["bar_close_time"] != point["bar_close_time"]);
        equity.push(point.clone());
    }
    assert_eq!(Value::from(equity), expected["equity"]);
}

#[test]
fn pending_order_belongs_to_the_stock_of_the_bar() {
    let results = run_stream("pending", &COSTS, &BARS[..6]);
    let sides = results[3..]
        .iter()
        .map(|result| result["pending_order"]["side"].clone())
        .collect::<Vec<_>>();
    assert_eq!(
        sides[..4],
        [json!("buy"), json!("buy"), json!("sell"), Value::Null]
    );
    assert_eq!(results[5]["fills"][0]["conditions"][0]["passed"], true);
}

#[test]
fn money_from_one_stock_buys_another() {
    let bars = [
        "60\tA\t9000\t9000",
        "60\tB\t9000\t9000",
        "120\tA\t10000\t10000",
        "180\tA\t10000\t5000",
        "180\tB\t10000\t10000",
        "240\tA\t5000\t5000",
        "240\tB\t10000\t10000",
    ];
    let buys_b = |cash| {
        let result = run_file(cash, &["--cash", cash], &bars);
        pick(&result["fills"], &["code"]) == json!([["A"], ["A"], ["B"]])
    };
    // A를 사고 남은 돈에 A를 판 5만 원을 더해야 B를 살 수 있다.
    assert!(buys_b("150000"));
    assert!(!buys_b("149999"));
}

#[test]
fn exact_cash_is_enough_only_with_the_fee() {
    let bars = [
        "60\tA\t9000\t9000",
        "120\tA\t10000\t10000",
        "180\tA\t10000\t10000",
    ];
    let count_fills = |cash| {
        let result = run_file(cash, &["--cash", cash, "--fee", "0.015"], &bars);
        result["fills"].as_array().unwrap().len()
    };
    assert_eq!(count_fills("100015"), 1);
    assert_eq!(count_fills("100014"), 0);
}

#[test]
fn wrong_options_and_bars_are_explained() {
    for options in [
        &["--fee", "0.015"][..],
        &["--cash", "0"],
        &["--cash", "1000", "--tax", "100"],
        &["--cash", "1000", "--fee", "-1"],
        &["--cash"],
    ] {
        assert!(!run("options", options, &BARS).status.success());
    }
    let results = run_stream("blank", &COSTS, &["60\t\t100\t100"]);
    assert!(read_error(&results).contains("stock.ticker"));
    let results = run_stream("order", &COSTS, &["180\tA\t100\t100", "120\tB\t100\t100"]);
    assert!(read_error(&results).contains("시각 순서"));
    let results = run_stream("many", &[], &BARS);
    assert!(read_error(&results).contains("같은 종목"));
}
