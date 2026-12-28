//! 언어 팀에 주는 테스트 데이터가 정답 표대로 답하는지 본다.
//!
//! `TEST_DATABASE_URL`이 없으면 건너뛴다. 표는 임시로 만든다.

use graph_server::commands::answer;
use graph_server::resp::Reply;
use graph_server::store::read_graph;
use postgres::{Client, NoTls};
use serde_json::Value;

const SCHEMA: &str = include_str!("../../supply/schema.sql");
const DATA: &str = include_str!("../test_server/test_data.sql");
const ANSWERS: &str = include_str!("../test_server/answers.tsv");

fn create_json(reply: Reply, is_evidence: bool) -> Value {
    let Reply::List(items) = reply else {
        panic!("expected a list but got {reply:?}");
    };
    let read = |text: String| match is_evidence {
        true => serde_json::from_str(&text).unwrap(),
        false => Value::String(text),
    };
    items.map_or(Value::Null, |items| items.into_iter().map(read).collect())
}

#[test]
fn test_server_answers_match_the_table() {
    let Ok(url) = std::env::var("TEST_DATABASE_URL") else {
        eprintln!("skipped: TEST_DATABASE_URL is not set");
        return;
    };
    let mut client = Client::connect(&url, NoTls).unwrap();
    client.batch_execute("SET search_path TO pg_temp").unwrap();
    client.batch_execute(SCHEMA).unwrap();
    client.batch_execute(DATA).unwrap();
    let graph = read_graph(&mut client).unwrap();
    let mut count = 0;
    for line in ANSWERS.lines().skip(1) {
        let [question, _, expected, _] = line.split('\t').collect::<Vec<_>>()[..] else {
            panic!("expected 4 columns but got {line:?}");
        };
        let words: Vec<String> = question.split(' ').map(String::from).collect();
        let reply = create_json(answer(&graph, &words), words[0] == "EVIDENCE");
        let expected: Value = serde_json::from_str(expected).unwrap();
        assert_eq!(reply, expected, "{question}");
        count += 1;
    }
    assert!(count >= 20);
}
