//! 진짜 PostgreSQL에 넣고 읽어 본다. `TEST_DATABASE_URL`이 없으면 건너뛴다.
//!
//! 표는 임시로 만들어서, 접속을 끊으면 사라진다.

use graph_server::network::write_network;
use graph_server::store::{load_graph, read_graph};
use postgres::{Client, NoTls};

const SCHEMA: &str = include_str!("../../supply/schema.sql");
/// 2026-01-15 0시(한국 시간). 1월 14일 공시를 알게 되는 시각이다.
const KNOWN_AT: i64 = 1_768_402_800;
/// 2026-04-02 0시(한국 시간). 4월 1일에 끝나는 계약이 빠지는 시각이다.
const HIDDEN_AT: i64 = 1_775_055_600;

fn connect() -> Option<Client> {
    let Ok(url) = std::env::var("TEST_DATABASE_URL") else {
        eprintln!("skipped: TEST_DATABASE_URL is not set");
        return None;
    };
    let mut client = Client::connect(&url, NoTls).unwrap();
    // 서버의 시간대가 무엇이든 답이 같아야 한다.
    let setup = "SET search_path TO pg_temp; SET TIME ZONE 'America/New_York';";
    client.batch_execute(setup).unwrap();
    client.batch_execute(SCHEMA).unwrap();
    Some(client)
}

fn insert_company_data(client: &mut Client) {
    client
        .batch_execute(
            "INSERT INTO graph_info (data_start) VALUES ('2015-01-02');
             INSERT INTO stocks VALUES ('000660', 'SK하이닉스'), ('042700', '한미반도체');",
        )
        .unwrap();
}

fn insert_line(client: &mut Client, id: &str, status: &str, known_at: &str) {
    client
        .execute(
            "INSERT INTO relations (relation_id, relation_type, from_id, to_id, contract_id,
                 status, known_at, valid_until, evidence, source_url)
             VALUES ($1, 'supply', '042700', '000660', 'C1', $2, $3::text::timestamptz,
                 '2026-04-01', '근거 문장', 'https://example.com')",
            &[&id, &status, &known_at],
        )
        .unwrap();
}

#[test]
fn dates_become_korean_midnight() {
    let Some(mut client) = connect() else { return };
    insert_company_data(&mut client);
    insert_line(&mut client, "R1", "active", "2026-01-15T00:00:00+09:00");
    let graph = read_graph(&mut client).unwrap();
    assert_eq!((graph.count_relations(), graph.count_stocks()), (1, 2));
    let find = |at| graph.find_suppliers("000660", at);
    assert_eq!(find(KNOWN_AT - 1), Some(vec![]));
    assert_eq!(find(KNOWN_AT), Some(vec!["042700"]));
    assert_eq!(find(HIDDEN_AT - 1), Some(vec!["042700"]));
    assert_eq!(find(HIDDEN_AT), Some(vec![]));
    // 2015-01-02 0시(한국 시간)
    assert_eq!(find(1_420_124_400), Some(vec![]));
    assert_eq!(find(1_420_124_399), None);
    let evidence = graph.find_evidence("042700", "000660", KNOWN_AT);
    assert_eq!(evidence[0].evidence, "근거 문장");
    assert_eq!(evidence[0].valid_until, "2026-04-01");
    assert_eq!(evidence[0].known_on, "2026-01-15");
    assert_eq!(graph.find_name("000660"), Some("SK하이닉스"));
}

#[test]
fn later_saved_line_wins() {
    let Some(mut client) = connect() else { return };
    insert_company_data(&mut client);
    insert_line(&mut client, "R1", "active", "2026-01-15T00:00:00+09:00");
    insert_line(&mut client, "R2", "cancelled", "2026-01-15T00:00:00+09:00");
    let graph = read_graph(&mut client).unwrap();
    assert_eq!(graph.find_suppliers("000660", KNOWN_AT), Some(vec![]));
}

#[test]
fn part_of_a_second_is_rounded_up() {
    let Some(mut client) = connect() else { return };
    insert_company_data(&mut client);
    insert_line(&mut client, "R1", "active", "2026-01-15T00:00:00.4+09:00");
    let graph = read_graph(&mut client).unwrap();
    assert_eq!(graph.find_suppliers("000660", KNOWN_AT), Some(vec![]));
    let next = graph.find_suppliers("000660", KNOWN_AT + 1);
    assert_eq!(next, Some(vec!["042700"]));
}

#[test]
fn v26_gap_days_become_korean_midnight() {
    let Some(mut client) = connect() else { return };
    insert_company_data(&mut client);
    client
        .batch_execute(
            "INSERT INTO trading_gaps VALUES
                 ('042700', '2026-01-15', '2026-04-02', '거래정지'),
                 ('000660', '1970-01-01', NULL, '코넥스');",
        )
        .unwrap();
    let graph = read_graph(&mut client).unwrap();
    let is_trading = |at| graph.is_trading("042700", at);
    assert!(is_trading(KNOWN_AT - 1) && !is_trading(KNOWN_AT));
    assert!(!is_trading(HIDDEN_AT - 1) && is_trading(HIDDEN_AT));
    assert!(!graph.is_trading("000660", 0));
}

#[test]
fn empty_database_is_an_error() {
    let Some(mut client) = connect() else { return };
    let error = read_graph(&mut client).err().unwrap();
    assert!(error.contains("graph_info is empty"), "{error}");
}

#[test]
fn connection_error_does_not_show_the_password() {
    let error = load_graph("postgresql://graph:secret@127.0.0.1:1/graph").err();
    let error = error.unwrap();
    assert!(error.starts_with("postgres:"), "{error}");
    assert!(!error.contains("secret"), "{error}");
}

const CO_MOVEMENT_SCHEMA: &str = include_str!("../../co_movement/schema.sql");

fn read_hynix(client: &mut Client, at: i64) -> serde_json::Value {
    let graph = read_graph(client).unwrap();
    let text = write_network(&graph, "000660", at).unwrap();
    serde_json::from_str(&text).unwrap()
}

#[test]
fn v68_server_starts_without_tables_only_the_screen_uses() {
    let Some(mut client) = connect() else { return };
    insert_company_data(&mut client);
    insert_line(&mut client, "R1", "active", "2026-01-15T00:00:00+09:00");
    client
        .batch_execute("DROP TABLE relation_keywords")
        .unwrap();
    let network = read_hynix(&mut client, KNOWN_AT);
    assert_eq!(network["edges"].as_array().unwrap().len(), 1);
    assert_eq!(network["keywords"], serde_json::json!([]));
    assert_eq!(network["co_movement"], serde_json::Value::Null);
}

#[test]
fn v68_reads_keywords_in_order_and_scores() {
    let Some(mut client) = connect() else { return };
    insert_company_data(&mut client);
    insert_line(&mut client, "R1", "active", "2026-01-15T00:00:00+09:00");
    client.batch_execute(CO_MOVEMENT_SCHEMA).unwrap();
    client
        .batch_execute(
            "INSERT INTO relation_keywords VALUES ('R1', 1, 'HBM'), ('R1', 0, '제조장비');
             INSERT INTO co_movement_parameters
                 VALUES (1, 120, 0.3, '2024-12-31', '2025-01-01', '2026-12-29');
             INSERT INTO co_movements VALUES
                 ('2026-01-02', '042700', '000660', 0.5,
                  '{2026-01-02,2025-12-30}', '{2025-11-03}', '{2025-12-01}', '{}',
                  '2026-01-15T00:00:00.5+09:00', true, 1);",
        )
        .unwrap();
    let graph = read_graph(&mut client).unwrap();
    let evidence = graph.find_evidence("042700", "000660", KNOWN_AT);
    assert_eq!(evidence[0].keywords, ["제조장비", "HBM"]);
    // 저장되기 전에 보이면 안 되므로 올림한다.
    assert!(graph.find_co_movement(KNOWN_AT).is_none());
    let movement = read_hynix(&mut client, KNOWN_AT + 1)["co_movement"].clone();
    assert_eq!(movement["started_on"], "2026-01-02");
    let pair = &movement["pairs"][0];
    assert_eq!(
        pair["hit_days"],
        serde_json::json!(["2025-12-30", "2026-01-02"])
    );
    assert_eq!(pair["miss_days"], serde_json::json!(["2025-11-03"]));
    let graph = read_graph(&mut client).unwrap();
    let text = write_network(&graph, "042700", KNOWN_AT + 1).unwrap();
    assert!(
        text.contains(r#""hit_days":["2025-12-01"],"miss_days":[]"#),
        "{text}"
    );
}
