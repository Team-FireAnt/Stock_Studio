//! VM이 쓸 것과 같은 `redis` 라이브러리로 물어본다.

mod common;

use std::net::TcpListener;
use std::sync::Arc;
use std::thread;

use common::{read_graph, ANSWER_PATH};
use graph_server::graph::Graph;
use graph_server::live_graph::LiveGraph;
use graph_server::relation::Relation;
use graph_server::server::serve;
use redis::{Connection, RedisResult};

const KNOWN_AT: i64 = 1_768_402_800;
const HIDDEN_AT: i64 = 1_775_055_600;

fn start_server(graph: Graph) -> (redis::Client, Arc<LiveGraph>) {
    let graph = Arc::new(LiveGraph::new(graph));
    let served = Arc::clone(&graph);
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let address = listener.local_addr().unwrap();
    thread::spawn(move || serve(listener, served));
    let client = redis::Client::open(format!("redis://{address}")).unwrap();
    (client, graph)
}

fn connect(graph: Graph) -> Connection {
    start_server(graph).0.get_connection().unwrap()
}

fn create_hanmi_graph() -> Graph {
    let relation = Relation {
        seller: "042700".into(),
        buyer: "000660".into(),
        contract_id: "20260114800028".into(),
        is_active: true,
        known_at: KNOWN_AT,
        known_on: "2026-01-15".into(),
        hidden_at: HIDDEN_AT,
        valid_until: "2026-04-01".into(),
        evidence: "\"TC BONDER\" 장비 수주".into(),
        source_url: "https://example.com".into(),
        keywords: vec![],
    };
    let stocks = ["000660", "042700"].map(|stock| (stock.into(), stock.into()));
    Graph::new(1_420_124_400, stocks, [relation])
}

fn ask(connection: &mut Connection, name: &str, stock: &str, at: i64) -> Option<Vec<String>> {
    let mut command = redis::cmd(name);
    command.arg(stock).arg(at).query(connection).unwrap()
}

#[test]
fn suppliers_and_customers_are_answered() {
    let mut connection = connect(create_hanmi_graph());
    let suppliers = ask(&mut connection, "SUPPLIERS", "000660", KNOWN_AT);
    assert_eq!(suppliers, Some(vec!["042700".to_string()]));
    let customers = ask(&mut connection, "customers", "042700", KNOWN_AT);
    assert_eq!(customers, Some(vec!["000660".to_string()]));
}

#[test]
fn none_and_unknown_are_different() {
    let mut connection = connect(create_hanmi_graph());
    let mut find = |stock, at| ask(&mut connection, "SUPPLIERS", stock, at);
    assert_eq!(find("000660", HIDDEN_AT), Some(vec![]));
    assert_eq!(find("042700", KNOWN_AT), Some(vec![]));
    assert_eq!(find("999999", KNOWN_AT), None);
    assert_eq!(find("000660", 1_400_000_000), None);
}

#[test]
fn evidence_is_json_for_each_contract() {
    let mut connection = connect(create_hanmi_graph());
    let mut find = |at: i64| -> Vec<String> {
        let mut command = redis::cmd("EVIDENCE");
        command.arg("042700").arg("000660").arg(at);
        command.query(&mut connection).unwrap()
    };
    assert_eq!(
        find(KNOWN_AT),
        [concat!(
            r#"{"contract_id":"20260114800028","evidence":"\"TC BONDER\" 장비 수주","#,
            r#""source_url":"https://example.com","known_at":1768402800,"#,
            r#""valid_until":"2026-04-01"}"#
        )]
    );
    assert!(find(HIDDEN_AT).is_empty());
}

#[test]
fn wrong_question_is_an_error_and_connection_stays() {
    let mut connection = connect(create_hanmi_graph());
    let wrong: [&[&str]; 7] = [
        &["NOTHING"],
        &["SUPPLIERS"],
        &["SUPPLIERS", "000660"],
        &["SUPPLIERS", "000660", "2026-01-15"],
        // 밀리초를 보낸 경우
        &["SUPPLIERS", "000660", "1768402800000"],
        &["SUPPLIERS", "000660", "-1"],
        &["EVIDENCE", "042700", "1768402800"],
    ];
    for words in wrong {
        let mut command = redis::cmd(words[0]);
        let result: RedisResult<Option<Vec<String>>> =
            command.arg(&words[1..]).query(&mut connection);
        assert!(result.is_err(), "{words:?}");
        let suppliers = ask(&mut connection, "SUPPLIERS", "000660", KNOWN_AT);
        assert_eq!(suppliers, Some(vec!["042700".to_string()]), "{words:?}");
    }
}

#[test]
fn questions_sent_together_are_answered_in_order() {
    let mut connection = connect(create_hanmi_graph());
    let answers: (Option<Vec<String>>, Option<Vec<String>>) = redis::pipe()
        .cmd("SUPPLIERS")
        .arg("000660")
        .arg(KNOWN_AT)
        .cmd("SUPPLIERS")
        .arg("999999")
        .arg(KNOWN_AT)
        .query(&mut connection)
        .unwrap();
    assert_eq!(answers, (Some(vec!["042700".to_string()]), None));
}

#[test]
fn answers_are_the_same_as_python_through_redis() {
    let text = std::fs::read_to_string(ANSWER_PATH).unwrap();
    let rows: Vec<Vec<&str>> = text
        .lines()
        .map(|line| line.split('\t').collect())
        .collect();
    let mut connection = connect(read_graph(&rows));
    let mut count = 0;
    for row in &rows {
        let [name @ ("suppliers" | "customers"), stock, at, expected] = row[..] else {
            continue;
        };
        let answer = ask(&mut connection, name, stock, at.parse().unwrap());
        let answer = answer.map_or("null".into(), |found| found.join(","));
        assert_eq!(answer, expected, "{row:?}");
        count += 1;
    }
    assert!(count >= 700);
}

#[test]
fn hundred_connections_get_right_answers_while_graph_changes() {
    let text = std::fs::read_to_string(ANSWER_PATH).unwrap();
    let rows: Vec<Vec<&str>> = text
        .lines()
        .map(|line| line.split('\t').collect())
        .collect();
    let (client, live) = start_server(read_graph(&rows));
    thread::scope(|scope| {
        let workers: Vec<_> = (0..100)
            .map(|_| {
                scope.spawn(|| {
                    let mut connection = client.get_connection().unwrap();
                    for row in rows.iter().filter(|row| row[0] == "suppliers") {
                        let at = row[2].parse().unwrap();
                        let answer = ask(&mut connection, "SUPPLIERS", row[1], at);
                        let answer = answer.map_or("null".into(), |found| found.join(","));
                        assert_eq!(answer, row[3], "{row:?}");
                    }
                })
            })
            .collect();
        // 같은 내용으로 계속 바꾼다. 바뀌는 순간에 반쯤 된 답이 나오면 안 된다.
        while workers.iter().any(|worker| !worker.is_finished()) {
            live.replace(read_graph(&rows));
        }
    });
}
