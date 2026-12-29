//! 브라우저에서 부르는 `check`와 `run`이 명령어로 돌린 VM과 같은 답을 내는지 확인한다.

use std::path::{Path, PathBuf};
use std::process::Command;

use alchemy_vm::browser;
use chrono::DateTime;
use serde_json::{json, Value};

const LEADER: &str = "000660";
const TARGET: &str = "042700";

fn find_example(name: &str) -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../examples/supplier")
        .join(name)
}

fn read_example(name: &str) -> String {
    std::fs::read_to_string(find_example(name)).unwrap()
}

fn format_time(seconds: &str) -> String {
    let time = DateTime::from_timestamp(seconds.parse().unwrap(), 0).unwrap();
    time.to_rfc3339()
}

/// 시세 서버의 `/candles`가 주는 모양으로 바꾼다.
fn read_candles(code: &str) -> Vec<Value> {
    let text = read_example(&format!("{code}.tsv"));
    let rows = text.lines().skip(1);
    rows.map(|row| {
        let cells = row.split('\t').collect::<Vec<_>>();
        let number = |index: usize| cells[index].parse::<i64>().unwrap();
        json!({
            "code": code, "time": format_time(cells[0]), "bar_close_time": format_time(cells[1]),
            "open": number(2), "high": number(3), "low": number(4), "close": number(5),
            "volume": number(6), "traded_value": 0, "prev_close": number(7),
        })
    })
    .collect()
}

fn read_relations() -> Vec<Value> {
    let text = read_example("relations.jsonl");
    let lines = text.lines().map(|line| serde_json::from_str(line).unwrap());
    lines
        .filter(|line: &Value| line["leader"] == LEADER)
        .collect()
}

fn create_request() -> Value {
    let candles = [read_candles(LEADER), read_candles(TARGET)].concat();
    json!({
        "source": read_example("supplier.alc"), "codes": [TARGET], "leader": LEADER,
        "from": "2026-12-18", "to": "2026-12-18",
        "cash": 10_000_000, "fee_pct": 0.015, "tax_pct": 0.2,
        "candles": candles, "relations": read_relations(),
    })
}

fn run(request: &Value) -> Value {
    serde_json::from_str(&browser::run(&request.to_string())).unwrap()
}

fn read_error(request: &Value) -> String {
    let result = run(request);
    assert_eq!(result["ok"], false, "{result}");
    result["errors"][0]["message"].as_str().unwrap().into()
}

/// 기준 종목의 값과 공급사를 붙인 표를 명령어로 돌린다.
fn run_command() -> String {
    let leader = read_example("000660.tsv");
    let leader = leader
        .lines()
        .skip(1)
        .map(|row| row.split('\t').collect::<Vec<_>>())
        .collect::<Vec<_>>();
    let relations = read_relations();
    let mut table = String::new();
    for (index, row) in read_example("042700.tsv").lines().enumerate() {
        let extra = if index == 0 {
            "leader.ticker\tleader.close\tleader.prev_day_close\tleader.suppliers".into()
        } else {
            let time = row.split('\t').nth(1).unwrap().parse::<i64>().unwrap();
            let is_past = |cells: &&Vec<&str>| cells[1].parse::<i64>().unwrap() <= time;
            let latest = leader.iter().rev().find(is_past);
            let known = relations
                .iter()
                .rev()
                .find(|line| line["known_at"].as_i64().unwrap() <= time);
            format!(
                "{LEADER}\t{}\t{}\t{}",
                latest.map_or("", |cells| cells[5]),
                latest.map_or("", |cells| cells[7]),
                known.map_or(&Value::Null, |line| &line["suppliers"])
            )
        };
        table.push_str(&format!("{row}\t{extra}\n"));
    }
    let bars = std::env::temp_dir().join(format!("alchemy-browser-{}.tsv", std::process::id()));
    std::fs::write(&bars, table).unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_alchemy-vm"))
        .args([&find_example("supplier.alc"), &bars])
        .args(["--json", "--cash", "10000000"])
        .args(["--fee", "0.015", "--tax", "0.2"])
        .output()
        .unwrap();
    std::fs::remove_file(bars).unwrap();
    String::from_utf8(output.stdout).unwrap()
}

#[test]
fn run_answers_exactly_like_the_command() {
    let answer = browser::run(&create_request().to_string());
    assert_eq!(answer, run_command().trim_end());

    let result: Value = serde_json::from_str(&answer).unwrap();
    let fills = result["fills"].as_array().unwrap().iter();
    let trades = fills
        .map(|fill| json!([fill["side"], fill["price"]]))
        .collect::<Vec<_>>();
    assert_eq!(trades, [json!(["buy", 80_400]), json!(["sell", 79_100])]);
}

#[test]
fn order_of_candles_does_not_matter() {
    let request = create_request();
    let mut reversed = request.clone();
    reversed["candles"].as_array_mut().unwrap().reverse();
    reversed["relations"].as_array_mut().unwrap().reverse();
    assert_eq!(run(&request), run(&reversed));
}

#[test]
fn trace_covers_only_the_requested_bars() {
    let mut request = create_request();
    let close_times = read_candles(TARGET);
    let (from, to) = (
        &close_times[10]["bar_close_time"],
        &close_times[12]["bar_close_time"],
    );
    request["trace"] = json!({ "code": TARGET, "from": from, "to": to });
    assert_eq!(run(&request)["trace"].as_array().unwrap().len(), 3);

    request["trace"]["code"] = LEADER.into();
    assert!(read_error(&request).starts_with("trace:"));
}

#[test]
fn unknown_relations_are_not_reported_as_no_trade() {
    let mut request = create_request();
    request["relations"] = Value::Null;
    assert!(read_error(&request).contains("relations"));

    // 관계를 모르는 때만 있으면 사지 않는다.
    request["relations"] = json!([{ "known_at": 0, "suppliers": null }]);
    let result = run(&request);
    assert_eq!(
        (&result["ok"], &result["fills"]),
        (&json!(true), &json!([]))
    );
}

#[test]
fn wrong_requests_say_what_is_wrong() {
    let mut request = create_request();
    request["codes"] = json!([TARGET, "900001"]);
    assert_eq!(
        read_error(&request),
        "이 기간에는 봉이 없는 종목입니다: 900001"
    );
    request["codes"] = json!([TARGET, TARGET]);
    assert!(read_error(&request).starts_with("codes:"));

    let mut request = create_request();
    request["cash"] = 0.into();
    assert!(read_error(&request).contains("0보다 큰 금액"));
    assert!(read_error(&json!({})).starts_with("요청을 읽지 못했습니다"));
}

#[test]
fn check_reports_the_interval_or_the_place_of_the_error() {
    let check = |source: &str| -> Value { serde_json::from_str(&browser::check(source)).unwrap() };
    assert_eq!(
        check(&read_example("supplier.alc")),
        json!({ "ok": true, "interval": "1m", "errors": [] })
    );
    let wrong =
        check("guard { stop_loss = 3% }\non candle(1m) {\n    if nothing > 1 { buy(1주) }\n}\n");
    assert_eq!(
        (&wrong["ok"], &wrong["interval"]),
        (&json!(false), &Value::Null)
    );
    assert_eq!(
        (&wrong["errors"][0]["line"], &wrong["errors"][0]["type"]),
        (&json!(3), &json!("E_NAME"))
    );
}

#[test]
fn drawings_are_left_out_only_when_asked() {
    let mut request = create_request();
    request["source"] =
        json!("guard { stop_loss = 3% }\non candle(1m) {\n    plot(close)\n    hline(100원)\n}\n");
    let mut expected = run(&request);
    for name in ["plots", "hlines"] {
        assert_ne!(expected[name], json!([]), "{name}");
        expected[name] = json!([]);
    }
    request["drawings"] = json!(false);
    assert_eq!(run(&request), expected);
}
