//! 그래프 서버에 물은 답으로 사고파는지, 서버가 답하지 않을 때 어떻게 되는지 확인한다.

use std::collections::BTreeMap;
use std::io::{BufRead, BufReader, Write};
use std::net::{TcpListener, TcpStream};
use std::process::{Command, Output, Stdio};
use std::thread;

use serde_json::Value;

const EXAMPLES: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/../examples");
const HEADER: &str =
    "bar_close_time\tstock.ticker\topen\tclose\tleader.ticker\tleader.close\tleader.prev_day_close";

/// 답은 Redis 통신 방식의 글자 그대로다.
const UNKNOWN: &str = "*-1\r\n";
const EMPTY: &str = "*0\r\n";
const HYNIX: &str = "*1\r\n$6\r\n000660\r\n";

/// 물을 때마다 `answer`가 답하는 서버. `None`이면 답하지 않고 연결을 끊는다.
fn start_server(answer: impl Fn(&[String]) -> Option<String> + Send + 'static) -> String {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let address = format!("redis://{}", listener.local_addr().unwrap());
    thread::spawn(move || {
        for stream in listener.incoming() {
            serve(stream.unwrap(), &answer);
        }
    });
    address
}

fn serve(stream: TcpStream, answer: &impl Fn(&[String]) -> Option<String>) {
    let mut output = stream.try_clone().unwrap();
    let mut input = BufReader::new(stream);
    while let Some(words) = read_command(&mut input) {
        let reply = match words[0].as_str() {
            "CLIENT" => Some("+OK\r\n".into()),
            _ => answer(&words),
        };
        let Some(reply) = reply else {
            return;
        };
        output.write_all(reply.as_bytes()).unwrap();
    }
}

fn read_command(input: &mut impl BufRead) -> Option<Vec<String>> {
    let count = read_line(input)?.trim_start_matches('*').parse().unwrap();
    let read_word = |_| {
        read_line(input)?;
        read_line(input)
    };
    (0..count).map(read_word).collect()
}

fn read_line(input: &mut impl BufRead) -> Option<String> {
    let mut line = String::new();
    let size = input.read_line(&mut line).ok()?;
    (size > 0).then(|| line.trim_end().into())
}

fn run(strategy: &str, options: &[&str], input: &str) -> Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_alchemy-vm"))
        .arg(format!("{EXAMPLES}/{strategy}"))
        .args(options)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    // 전략이나 열이 틀리면 다 넣기 전에 꺼진다. 이유는 출력에서 읽는다.
    let _ = child.stdin.take().unwrap().write_all(input.as_bytes());
    child.wait_with_output().unwrap()
}

fn run_stream(address: &str, input: &str) -> (Vec<Value>, String) {
    let output = run(
        "supplier/customer.alc",
        &["--stream", "--graph", address],
        input,
    );
    let lines = String::from_utf8(output.stdout).unwrap();
    let results = lines
        .lines()
        .map(|line| serde_json::from_str(line).unwrap())
        .collect();
    (results, String::from_utf8(output.stderr).unwrap())
}

/// `prices`는 봉마다의 `(시가, 종가)`다. 기준 종목은 늘 전날보다 6% 올라 있다.
fn create_bars(prices: &[(i64, i64)]) -> String {
    let rows = prices.iter().enumerate().map(|(index, (open, close))| {
        let time = (index + 1) * 60;
        format!("{time}\t000660\t{open}\t{close}\t042700\t106\t100\n")
    });
    format!("{HEADER}\n{}", rows.collect::<String>())
}

/// 관계 예시 파일에서 그 시각에 알려진 공급사를 찾아 답한다.
fn find_suppliers(words: &[String]) -> Option<String> {
    let [command, leader, time] = words else {
        panic!("{words:?}");
    };
    assert_eq!(command, "SUPPLIERS");
    let time = time.parse::<i64>().unwrap();
    let suppliers = include_str!("../../examples/supplier/relations.jsonl")
        .lines()
        .map(|line| serde_json::from_str::<Value>(line).unwrap())
        .filter(|line| line["leader"] == **leader && line["known_at"].as_i64().unwrap() <= time)
        .max_by_key(|line| line["known_at"].as_i64())
        .map(|line| line["suppliers"].clone());
    Some(match suppliers {
        Some(Value::Array(codes)) => encode_codes(&codes),
        _ => UNKNOWN.into(),
    })
}

fn encode_codes(codes: &[Value]) -> String {
    let words = codes.iter().map(|code| {
        let code = code.as_str().unwrap();
        format!("${}\r\n{code}\r\n", code.len())
    });
    format!("*{}\r\n{}", codes.len(), words.collect::<String>())
}

/// 거래가 없던 분에는 봉이 없으므로, 그때까지 끝난 기준 종목의 마지막 봉을 옆에 붙인다.
fn join_leader_prices() -> String {
    let leader_prices = include_str!("../../examples/supplier/000660.tsv")
        .lines()
        .skip(1)
        .map(|row| row.split('\t').collect::<Vec<_>>())
        .map(|cells| (cells[1].parse::<i64>().unwrap(), (cells[5], cells[7])))
        .collect::<BTreeMap<_, _>>();
    let mut rows = include_str!("../../examples/supplier/042700.tsv").lines();
    let header = rows.next().unwrap();
    let mut bars = format!("{header}\tleader.ticker\tleader.close\tleader.prev_day_close\n");
    for row in rows {
        let time = row.split('\t').nth(1).unwrap().parse::<i64>().unwrap();
        let last_price = leader_prices.range(..=time).next_back();
        let (close, previous) = last_price.map_or(("", ""), |(_, prices)| *prices);
        bars += &format!("{row}\t000660\t{close}\t{previous}\n");
    }
    bars
}

#[test]
fn supplier_strategy_matches_the_expected_trades() {
    let address = start_server(find_suppliers);
    let bars = std::env::temp_dir().join(format!("alchemy-graph-{}.tsv", std::process::id()));
    std::fs::write(&bars, join_leader_prices()).unwrap();
    let options = [bars.to_str().unwrap(), "--graph", &address];
    let output = run("supplier/supplier.alc", &options, "");
    std::fs::remove_file(&bars).unwrap();
    assert!(output.status.success());
    let expected =
        include_str!("../../examples/supplier/042700.expected.tsv").replace("\r\n", "\n");
    assert_eq!(String::from_utf8(output.stdout).unwrap(), expected);
}

#[test]
fn asks_with_the_leader_and_the_close_time_of_each_bar() {
    let address = start_server(|words| {
        assert_eq!(words[..2], ["CUSTOMERS", "042700"]);
        let answers = [("60", UNKNOWN), ("120", EMPTY), ("180", HYNIX)];
        let (_, answer) = answers.iter().find(|(time, _)| *time == words[2])?;
        Some(answer.to_string())
    });
    let (results, errors) = run_stream(&address, &create_bars(&[(100, 100); 3]));
    assert_eq!(errors, "");
    let counts = results[1..4]
        .iter()
        .map(|result| result["plots"][0]["points"][0]["value"].clone())
        .collect::<Vec<_>>();
    assert_eq!(counts, [Value::Null, 0.into(), 1.into()]);
    assert!(results[2].get("pending_order").is_none());
    assert_eq!(results[3]["pending_order"]["shares"], 2);
}

#[test]
fn live_run_keeps_the_stop_loss_and_reconnects_after_the_server_drops() {
    let address = start_server(|words| match words[2].as_str() {
        "180" | "240" | "300" => None,
        _ => Some(HYNIX.into()),
    });
    let bars = create_bars(&[
        (100, 100),
        (100, 100),
        (100, 90),
        (90, 90),
        (90, 90),
        (90, 90),
    ]);
    let (results, errors) = run_stream(&address, &bars);
    assert_eq!(results[2]["pending_order"]["side"], "buy");
    assert_eq!(results[3]["pending_order"]["side"], "sell");
    assert_eq!(results[4]["fills"][0]["reason"], "stop_loss");
    assert!(results[4].get("pending_order").is_none());
    assert!(results[5].get("pending_order").is_none());
    assert_eq!(results[6]["pending_order"]["side"], "buy");
    assert_eq!(errors.lines().count(), 1, "{errors}");
}

#[test]
fn error_reply_is_unknown_in_a_live_run() {
    let address = start_server(|_| Some("-ERR 모르는 명령\r\n".into()));
    let (results, errors) = run_stream(&address, &create_bars(&[(100, 100); 2]));
    assert_eq!(results.len(), 3);
    assert!(results[2].get("pending_order").is_none());
    assert!(errors.contains("leader.customers"), "{errors}");
}

#[test]
fn relation_columns_and_the_server_cannot_be_mixed() {
    let bars = format!("{EXAMPLES}/supplier/customer-bars.tsv");
    let options = [bars.as_str(), "--graph", "redis://127.0.0.1:1"];
    let output = run("supplier/customer.alc", &options, "");
    let error = String::from_utf8(output.stderr).unwrap();
    assert!(error.contains("하나만 쓰세요"), "{error}");
}

#[test]
fn replay_stops_when_the_server_does_not_answer() {
    let address = start_server(|_| None);
    let bars = std::env::temp_dir().join(format!("alchemy-down-{}.tsv", std::process::id()));
    std::fs::write(&bars, create_bars(&[(100, 100); 2])).unwrap();
    let options = [bars.to_str().unwrap(), "--graph", &address];
    let output = run("supplier/customer.alc", &options, "");
    std::fs::remove_file(&bars).unwrap();
    assert!(!output.status.success());
    let error = String::from_utf8(output.stderr).unwrap();
    assert!(error.contains("받지 못했습니다"), "{error}");
}

#[test]
fn wrong_options_are_explained_before_the_first_bar() {
    let bars = create_bars(&[(100, 100)]);
    let (results, _) = run_stream("그래프서버", &bars);
    assert_eq!(results[0]["ok"], false);
    let message = results[0]["errors"][0]["message"].as_str().unwrap();
    assert!(message.contains("redis://"), "{message}");

    let (results, _) = run_stream("redis://127.0.0.1:1", "bar_close_time\topen\tclose\n");
    let message = results[0]["errors"][0]["message"].as_str().unwrap();
    assert!(message.contains("leader.ticker"), "{message}");
    assert!(!message.contains("leader.customers"), "{message}");

    let output = run("supplier/customer.alc", &["--stream", "--graph"], "");
    assert!(!output.status.success());
}
