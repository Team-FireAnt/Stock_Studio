//! 봉을 한 줄 넣을 때마다 결과가 한 줄 나오는지, 합치면 파일로 돌린 결과와 같은지 확인한다.

use std::fs;
use std::io::{BufRead, BufReader, Lines, Write};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};

use serde_json::Value;

const EXAMPLES: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/../examples");
const LISTS: [&str; 5] = ["markers", "hlines", "signals", "fills", "unfilled"];

struct Stream {
    child: Child,
    input: Option<ChildStdin>,
    output: Lines<BufReader<ChildStdout>>,
}

impl Stream {
    fn start(strategy: &str) -> Self {
        let mut child = Command::new(env!("CARGO_BIN_EXE_alchemy-vm"))
            .arg(format!("{EXAMPLES}/{strategy}"))
            .arg("--stream")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .unwrap();
        let input = child.stdin.take();
        let output = BufReader::new(child.stdout.take().unwrap()).lines();
        Self {
            child,
            input,
            output,
        }
    }

    fn send(&mut self, line: &str) -> Value {
        writeln!(self.input.as_mut().unwrap(), "{line}").unwrap();
        self.read().unwrap()
    }

    fn read(&mut self) -> Option<Value> {
        let line = self.output.next()?.unwrap();
        Some(serde_json::from_str(&line).unwrap())
    }

    /// 입력을 닫고 남은 줄과 성공 여부를 돌려준다.
    fn finish(mut self) -> (Option<Value>, bool) {
        self.input = None;
        let last = self.read();
        assert!(self.read().is_none());
        (last, self.child.wait().unwrap().success())
    }
}

fn read_bars(path: &str) -> Vec<String> {
    let text = fs::read_to_string(format!("{EXAMPLES}/{path}")).unwrap();
    text.lines().map(String::from).collect()
}

fn run_file(strategy: &str, bars: &str) -> Value {
    let output = Command::new(env!("CARGO_BIN_EXE_alchemy-vm"))
        .arg(format!("{EXAMPLES}/{strategy}"))
        .arg(format!("{EXAMPLES}/{bars}"))
        .arg("--json")
        .output()
        .unwrap();
    serde_json::from_slice(&output.stdout).unwrap()
}

/// 화면이 할 일과 같다. 목록은 뒤에 붙이고, 나머지는 새 값으로 바꾼다.
fn merge(total: &mut Value, mut update: Value) {
    for name in LISTS {
        let items = update[name].as_array_mut().unwrap();
        total[name].as_array_mut().unwrap().append(items);
    }
    let plots = total["plots"].as_array_mut().unwrap();
    for (index, plot) in update["plots"].as_array().unwrap().iter().enumerate() {
        if index == plots.len() {
            plots.push(plot.clone());
            continue;
        }
        let points = plots[index]["points"].as_array_mut().unwrap();
        points.extend(plot["points"].as_array().unwrap().iter().cloned());
    }
    for name in ["code", "return_pct", "trade_count"] {
        total[name] = update[name].take();
    }
}

#[test]
fn only_a_confirmed_customer_places_an_order() {
    let mut stream = Stream::start("supplier/customer.alc");
    let lines = read_bars("supplier/customer-bars.tsv");
    let results: Vec<_> = lines.iter().map(|line| stream.send(line)).collect();
    assert_eq!(stream.finish(), (None, true));
    for result in &results[..4] {
        assert_eq!(result["ok"], true);
        assert!(result.get("pending_order").is_none());
    }
    assert_eq!(results[4]["pending_order"]["shares"], 2);
    assert_eq!(results[5]["fills"][0]["price"], 105);
    assert_eq!(results[5]["fills"][0]["conditions"][0]["passed"], true);
}

#[test]
fn merged_lines_match_the_file_run() {
    let cases = [
        ("supplier/customer.alc", "supplier/customer-bars.tsv"),
        ("expected/trade.alc", "expected/bars.tsv"),
        ("expected/alert.alc", "expected/bars.tsv"),
        ("expected/chart.alc", "expected/bars.tsv"),
        ("composition/half_sell.alc", "expected/bars.tsv"),
        ("stop_loss.alc", "seven-bars.tsv"),
        ("expected/overlap.alc", "expected/bars.tsv"),
    ];
    for (strategy, bars) in cases {
        let expected = run_file(strategy, bars);
        if expected["ok"] == false {
            panic!("{strategy}: {expected}");
        }
        let mut stream = Stream::start(strategy);
        let lines = read_bars(bars);
        let mut total = stream.send(&lines[0]);
        for line in &lines[1..] {
            merge(&mut total, stream.send(line));
        }
        let (last, is_success) = stream.finish();
        if let Some(last) = last {
            merge(&mut total, last);
        }
        assert!(is_success);
        assert_eq!(total, expected, "{strategy}");
    }
}

#[test]
fn order_is_shown_before_the_next_bar_fills_it() {
    let mut stream = Stream::start("expected/trade.alc");
    let lines = read_bars("expected/bars.tsv");
    let results: Vec<_> = lines[..6].iter().map(|line| stream.send(line)).collect();
    assert_eq!(results[4]["pending_order"]["side"], "buy");
    assert_eq!(results[4]["pending_order"]["shares"], 5);
    assert_eq!(results[4]["fills"].as_array().unwrap().len(), 0);
    assert!(results[5].get("pending_order").is_none());
    assert_eq!(results[5]["fills"][0]["price"], 103);
}

#[test]
fn waiting_order_is_unfilled_when_the_input_ends() {
    let mut stream = Stream::start("expected/trade.alc");
    for line in &read_bars("expected/bars.tsv")[..5] {
        stream.send(line);
    }
    let (last, is_success) = stream.finish();
    assert_eq!(last.unwrap()["unfilled"][0]["reason"], "end_of_data");
    assert!(is_success);
}

#[test]
fn feeding_the_same_bars_again_restores_the_state() {
    let lines = read_bars("expected/bars.tsv");
    let mut first = Stream::start("expected/trade.alc");
    let expected: Vec<_> = lines.iter().map(|line| first.send(line)).collect();
    let mut stopped = Stream::start("expected/trade.alc");
    for line in &lines[..7] {
        stopped.send(line);
    }
    stopped.child.kill().unwrap();
    stopped.child.wait().unwrap();
    let mut restarted = Stream::start("expected/trade.alc");
    let results: Vec<_> = lines.iter().map(|line| restarted.send(line)).collect();
    assert_eq!(results, expected);
}

#[test]
fn broken_strategy_is_reported_before_any_bar() {
    let mut stream = Stream::start("expected/no_stop.alc");
    let result = stream.read().unwrap();
    assert_eq!(result["errors"][0]["type"], "E_GUARD");
    assert_eq!(stream.finish(), (None, false));
}

#[test]
fn repeated_bar_stops_the_run() {
    let mut stream = Stream::start("expected/trade.alc");
    let lines = read_bars("expected/bars.tsv");
    stream.send(&lines[0]);
    stream.send(&lines[1]);
    let result = stream.send(&lines[1]);
    assert_eq!(result["ok"], false);
    assert_eq!(result["errors"][0]["type"], "E_RUN");
    assert_eq!(stream.finish(), (None, false));
}
