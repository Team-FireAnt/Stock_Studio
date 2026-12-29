//! 설명할 때 쓴 예시 그대로 답하는지 본다. 시각은 알아보기 쉽게 날짜 번호를 쓴다.

use graph_server::graph::Graph;
use graph_server::relation::Relation;

const HYNIX: &str = "000660";
const SAMSUNG: &str = "005930";
const HANMI: &str = "042700";
const OTHER: &str = "900002";
const DATA_START: i64 = 10;

fn create_line(seller: &str, buyer: &str, contract: &str, known: i64, hidden: i64) -> Relation {
    Relation {
        seller: seller.into(),
        buyer: buyer.into(),
        contract_id: contract.into(),
        is_active: true,
        known_at: known,
        known_on: String::new(),
        hidden_at: hidden,
        valid_until: "2026-04-01".into(),
        evidence: format!("{contract} 근거"),
        source_url: format!("https://example.com/{contract}"),
        keywords: vec![],
    }
}

fn create_cancellation(line: &Relation, known: i64) -> Relation {
    Relation {
        is_active: false,
        known_at: known,
        ..line.clone()
    }
}

fn create_graph(relations: Vec<Relation>) -> Graph {
    let stocks = [HYNIX, SAMSUNG, HANMI, OTHER].map(|stock| (stock.into(), stock.into()));
    Graph::new(DATA_START, stocks, relations)
}

#[test]
fn suppliers_change_with_time() {
    let graph = create_graph(vec![
        create_line(HANMI, HYNIX, "1", 20, 50),
        create_line(OTHER, HYNIX, "2", 40, 90),
    ]);
    assert_eq!(graph.find_suppliers(HYNIX, 19), Some(vec![]));
    assert_eq!(graph.find_suppliers(HYNIX, 20), Some(vec![HANMI]));
    assert_eq!(graph.find_suppliers(HYNIX, 49), Some(vec![HANMI, OTHER]));
    assert_eq!(graph.find_suppliers(HYNIX, 50), Some(vec![OTHER]));
    assert_eq!(graph.find_suppliers(HYNIX, 90), Some(vec![]));
}

#[test]
fn customers_are_found_the_other_way() {
    let graph = create_graph(vec![
        create_line(HANMI, HYNIX, "1", 20, 50),
        create_line(HANMI, SAMSUNG, "2", 30, 90),
    ]);
    assert_eq!(graph.find_customers(HANMI, 20), Some(vec![HYNIX]));
    assert_eq!(graph.find_customers(HANMI, 30), Some(vec![HYNIX, SAMSUNG]));
    assert_eq!(graph.find_customers(HYNIX, 30), Some(vec![]));
}

#[test]
fn unknown_is_not_the_same_as_none() {
    let graph = create_graph(vec![]);
    assert_eq!(graph.find_suppliers(HYNIX, DATA_START), Some(vec![]));
    assert_eq!(graph.find_suppliers(HYNIX, DATA_START - 1), None);
    assert_eq!(graph.find_customers(HYNIX, DATA_START - 1), None);
    assert_eq!(graph.find_suppliers("999999", 20), None);
}

#[test]
fn cancelled_contract_disappears_but_other_contract_stays() {
    let first = create_line(HANMI, HYNIX, "1", 20, 90);
    let graph = create_graph(vec![
        first.clone(),
        create_line(HANMI, HYNIX, "2", 20, 60),
        create_cancellation(&first, 40),
    ]);
    assert_eq!(graph.find_evidence(HANMI, HYNIX, 39).len(), 2);
    assert_eq!(graph.find_evidence(HANMI, HYNIX, 40)[0].contract_id, "2");
    assert_eq!(graph.find_suppliers(HYNIX, 40), Some(vec![HANMI]));
    assert_eq!(graph.find_suppliers(HYNIX, 60), Some(vec![]));
}

#[test]
fn correction_replaces_the_end_date() {
    let graph = create_graph(vec![
        create_line(HANMI, HYNIX, "1", 20, 90),
        create_line(HANMI, HYNIX, "1", 30, 40),
    ]);
    assert_eq!(graph.find_suppliers(HYNIX, 29), Some(vec![HANMI]));
    // 앞 줄은 90까지지만 정정된 뒤에는 쓰지 않는다.
    assert_eq!(graph.find_suppliers(HYNIX, 40), Some(vec![]));
}

#[test]
fn later_line_wins_when_known_at_the_same_time() {
    let first = create_line(HANMI, HYNIX, "1", 20, 90);
    let cancelled = create_cancellation(&first, 20);
    let graph = create_graph(vec![first.clone(), cancelled.clone()]);
    assert_eq!(graph.find_suppliers(HYNIX, 20), Some(vec![]));
    let graph = create_graph(vec![cancelled, first]);
    assert_eq!(graph.find_suppliers(HYNIX, 20), Some(vec![HANMI]));
}

#[test]
fn changed_stock_code_of_seller_leaves_no_old_customer() {
    let graph = create_graph(vec![
        create_line(OTHER, HYNIX, "1", 20, 90),
        create_line(HANMI, HYNIX, "1", 30, 90),
    ]);
    assert_eq!(graph.find_customers(OTHER, 29), Some(vec![HYNIX]));
    assert_eq!(graph.find_customers(OTHER, 30), Some(vec![]));
    assert_eq!(graph.find_customers(HANMI, 30), Some(vec![HYNIX]));
}

#[test]
fn evidence_has_the_text_and_the_link() {
    let graph = create_graph(vec![create_line(HANMI, HYNIX, "1", 20, 90)]);
    let found = graph.find_evidence(HANMI, HYNIX, 20);
    assert_eq!(found[0].evidence, "1 근거");
    assert_eq!(found[0].source_url, "https://example.com/1");
    assert!(graph.find_evidence(HYNIX, HANMI, 20).is_empty());
    assert!(graph.find_evidence(HANMI, HYNIX, 90).is_empty());
}
