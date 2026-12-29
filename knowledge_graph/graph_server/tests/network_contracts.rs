//! 화면 그림에 덧붙이는 계약과 공시 목록을 본다. (검증 69)

use graph_server::graph::Graph;
use graph_server::network::write_network;
use graph_server::relation::Relation;
use graph_server::trading::TradingGap;
use serde_json::{json, Value};

const HYNIX: &str = "000660";
const HANMI: &str = "042700";
const TES: &str = "095610";

fn create_line(seller: &str, buyer: &str, contract: &str, day: i64) -> Relation {
    Relation {
        seller: seller.into(),
        buyer: buyer.into(),
        contract_id: contract.into(),
        is_active: true,
        known_at: day,
        known_on: format!("2026-12-{day}"),
        hidden_at: 90,
        valid_until: "2027-01-01".into(),
        evidence: format!("2026-12-01 공시, 파는 회사: 가, 사는 회사: 나, 내용: {contract} 장비"),
        source_url: format!("https://example.com/{contract}/{day}"),
        keywords: vec![],
    }
}

fn create_graph(relations: Vec<Relation>) -> Graph {
    let stocks = [(HYNIX, "SK하이닉스"), (HANMI, "한미반도체"), (TES, "테스")];
    let stocks = stocks.map(|(code, name)| (code.to_string(), name.to_string()));
    Graph::new(10, stocks, relations)
}

fn read_contracts(graph: &Graph, center: &str, at: i64) -> Value {
    let text = write_network(graph, center, at).unwrap();
    serde_json::from_str::<Value>(&text).unwrap()["contracts"].clone()
}

fn find_links(contracts: &Value) -> Vec<&str> {
    let contracts = contracts.as_array().unwrap().iter();
    contracts
        .map(|contract| contract["link"].as_str().unwrap())
        .collect()
}

#[test]
fn v69_contract_without_keywords_has_exactly_the_agreed_shape() {
    let mut unwritten = create_line(HYNIX, HANMI, "C2", 21);
    unwritten.evidence = "2026-12-01 공시, 파는 회사: 가, 사는 회사: 나".into();
    let graph = create_graph(vec![create_line(TES, HYNIX, "C1", 20), unwritten]);
    assert_eq!(
        read_contracts(&graph, HYNIX, 30),
        json!([
            {"from": HYNIX, "to": HANMI, "content": null,
             "link": "https://example.com/C2/21", "since": "2026-12-21"},
            {"from": TES, "to": HYNIX, "content": "C1 장비",
             "link": "https://example.com/C1/20", "since": "2026-12-20"},
        ])
    );
}

#[test]
fn v69_every_contract_of_one_pair_is_listed_once() {
    let mut both_words = create_line(TES, HYNIX, "C2", 22);
    both_words.keywords = vec!["제조장비".into(), "HBM".into()];
    let graph = create_graph(vec![
        create_line(TES, HYNIX, "C1", 20),
        both_words,
        create_line(TES, HYNIX, "C3", 21),
        create_line(TES, HYNIX, "C1", 25),
    ]);
    // 정정된 C1은 처음 알려진 20일 자리에, 정정한 공시 링크로 나온다.
    let contracts = read_contracts(&graph, HYNIX, 30);
    assert_eq!(
        find_links(&contracts),
        ["C2/22", "C3/21", "C1/25"].map(|end| format!("https://example.com/{end}"))
    );
    assert_eq!(contracts[2]["since"], "2026-12-20");
    // 그때 알려지지 않은 계약은 없다.
    let earlier = read_contracts(&graph, HYNIX, 20);
    assert_eq!(find_links(&earlier), ["https://example.com/C1/20"]);
}

#[test]
fn v69_hidden_unknown_and_empty_are_not_mixed() {
    let lines = vec![
        create_line(TES, HYNIX, "C1", 20),
        create_line(HANMI, HYNIX, "C2", 20),
    ];
    let graph = create_graph(lines).with_gaps([TradingGap {
        stock: HANMI.into(),
        closed_at: 20,
        reopened_at: None,
    }]);
    assert_eq!(
        find_links(&read_contracts(&graph, HYNIX, 20)),
        ["https://example.com/C1/20"]
    );
    assert_eq!(read_contracts(&graph, HYNIX, 15), json!([]));
    for (center, at) in [("999999", 20), (HYNIX, 9), (HANMI, 20)] {
        assert_eq!(read_contracts(&graph, center, at), Value::Null);
    }
}

#[test]
fn v69_contracts_are_the_same_disclosures_as_evidence() {
    let mut cancelled = create_line(TES, HYNIX, "C3", 25);
    cancelled.is_active = false;
    let mut ended = create_line(TES, HYNIX, "C4", 20);
    ended.hidden_at = 28;
    let graph = create_graph(vec![
        create_line(TES, HYNIX, "C1", 20),
        create_line(TES, HYNIX, "C2", 21),
        create_line(TES, HYNIX, "C2", 26),
        create_line(TES, HYNIX, "C3", 22),
        cancelled,
        ended,
        create_line(HANMI, HYNIX, "C5", 20),
        create_line(HYNIX, TES, "C6", 20),
    ]);
    let contracts = read_contracts(&graph, HYNIX, 30);
    for (seller, buyer, count) in [(TES, HYNIX, 2), (HANMI, HYNIX, 1), (HYNIX, TES, 1)] {
        let mut listed: Vec<_> = contracts.as_array().unwrap().iter().collect();
        listed.retain(|contract| contract["from"] == seller && contract["to"] == buyer);
        let mut listed: Vec<_> = listed
            .iter()
            .map(|one| one["link"].as_str().unwrap())
            .collect();
        let evidence = graph.find_evidence(seller, buyer, 30);
        let mut evidence: Vec<_> = evidence
            .iter()
            .map(|line| line.source_url.as_str())
            .collect();
        listed.sort_unstable();
        evidence.sort_unstable();
        assert_eq!(listed, evidence);
        assert_eq!(listed.len(), count);
    }
}
