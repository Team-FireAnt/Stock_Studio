//! 화면에 주는 JSON이 #88의 5번과 같은 모양인지 본다. (검증 11, 13, 14, 26)

use graph_server::graph::Graph;
use graph_server::network::write_network;
use graph_server::relation::Relation;
use graph_server::trading::TradingGap;
use serde_json::Value;

const HYNIX: &str = "000660";
const HANMI: &str = "042700";
const TES: &str = "095610";

fn create_line(seller: &str, buyer: &str, contract: &str, day: i64, content: &str) -> Relation {
    Relation {
        seller: seller.into(),
        buyer: buyer.into(),
        contract_id: contract.into(),
        is_active: true,
        known_at: day,
        known_on: format!("2026-12-{day}"),
        hidden_at: 90,
        valid_until: "2027-01-01".into(),
        evidence: format!("2026-12-01 공시, 파는 회사: 가, 사는 회사: 나{content}"),
        source_url: format!("https://example.com/{contract}/{day}"),
        keywords: vec![],
    }
}

fn create_graph(relations: Vec<Relation>) -> Graph {
    let stocks = [(HYNIX, "SK하이닉스"), (HANMI, "한미반도체"), (TES, "테스")];
    let stocks = stocks.map(|(code, name)| (code.to_string(), name.to_string()));
    Graph::new(10, stocks, relations)
}

fn read(graph: &Graph, center: &str, at: i64) -> Value {
    serde_json::from_str(&write_network(graph, center, at).unwrap()).unwrap()
}

#[test]
fn v11_shape_is_the_one_the_screen_asked_for() {
    let line = create_line(HANMI, HYNIX, "C1", 20, ", 내용: 장비 납품");
    let text = write_network(&create_graph(vec![line]), HYNIX, 20).unwrap();
    let expected = concat!(
        r#"{"center":"000660","nodes":[{"code":"000660","name":"SK하이닉스"},"#,
        r#"{"code":"042700","name":"한미반도체"}],"#,
        r#""edges":[{"from":"042700","to":"000660","kind":"supplies","#,
        r#""label":"장비 납품","source":"공시","#,
        r#""link":"https://example.com/C1/20","since":"2026-12-20"}],"#,
        // 여기부터는 뒤에 덧붙인 칸이다. 모르는 화면은 그냥 넘긴다.
        r#""contracts":[{"from":"042700","to":"000660","content":"장비 납품","#,
        r#""link":"https://example.com/C1/20","since":"2026-12-20"}],"#,
        r#""keywords":[],"co_movement":null}"#
    );
    assert_eq!(text, expected);
}

#[test]
fn v12_suppliers_and_customers_come_together() {
    let graph = create_graph(vec![
        create_line(TES, HYNIX, "C1", 20, ""),
        create_line(HYNIX, HANMI, "C2", 20, ""),
    ]);
    let network = read(&graph, HYNIX, 20);
    let edges = network["edges"].as_array().unwrap();
    let pairs: Vec<_> = edges
        .iter()
        .map(|edge| (&edge["from"], &edge["to"]))
        .collect();
    let expected =
        [(HYNIX, HANMI), (TES, HYNIX)].map(|(from, to)| (Value::from(from), Value::from(to)));
    let pairs: Vec<_> = pairs
        .into_iter()
        .map(|(from, to)| (from.clone(), to.clone()))
        .collect();
    assert_eq!(pairs, expected);
    assert_eq!(network["nodes"].as_array().unwrap().len(), 3);
}

#[test]
fn v13_many_contracts_make_one_line() {
    let graph = create_graph(vec![
        create_line(TES, HYNIX, "C1", 20, ", 내용: 첫째"),
        create_line(TES, HYNIX, "C2", 25, ", 내용: 둘째"),
        // 옛 계약이 나중에 정정돼도 가장 최근 계약은 둘째다.
        create_line(TES, HYNIX, "C1", 28, ", 내용: 첫째 정정"),
    ]);
    let edges = &read(&graph, HYNIX, 30)["edges"];
    assert_eq!(edges.as_array().unwrap().len(), 1);
    assert_eq!(edges[0]["label"], "둘째");
    assert_eq!(edges[0]["link"], "https://example.com/C2/25");
    assert_eq!(edges[0]["since"], "2026-12-20");
    // 둘째가 알려지기 전에는 첫째를 보여 준다.
    assert_eq!(read(&graph, HYNIX, 24)["edges"][0]["label"], "첫째");
}

#[test]
fn v14_none_and_unknown_are_different() {
    let graph = create_graph(vec![]);
    assert_eq!(read(&graph, HYNIX, 20)["edges"], serde_json::json!([]));
    assert_eq!(read(&graph, HYNIX, 20)["nodes"][0]["name"], "SK하이닉스");
    assert_eq!(read(&graph, HYNIX, 9)["edges"], Value::Null);
    let missing = read(&graph, "999999", 20);
    assert_eq!(missing["edges"], Value::Null);
    assert_eq!(missing["nodes"], serde_json::json!([]));
}

#[test]
fn label_has_only_what_is_sold() {
    let label = |content| {
        let graph = create_graph(vec![create_line(TES, HYNIX, "C1", 20, content)]);
        read(&graph, HYNIX, 20)["edges"][0]["label"].clone()
    };
    assert_eq!(label(", 내용: 장비, 부품, 자회사 다의 계약"), "장비, 부품");
    assert_eq!(label(", 내용: 자회사 지원 장비"), "자회사 지원 장비");
    assert_eq!(label(""), "공급 계약");
}

fn create_gap(stock: &str, closed_at: i64, reopened_at: Option<i64>) -> TradingGap {
    TradingGap {
        stock: stock.into(),
        closed_at,
        reopened_at,
    }
}

fn count_edges(graph: &Graph, center: &str, at: i64) -> usize {
    read(graph, center, at)["edges"].as_array().unwrap().len()
}

#[test]
fn v26_closed_company_is_hidden_only_while_closed() {
    // 테스는 SK하이닉스에 팔고, SK하이닉스는 한미반도체에 판다.
    let lines = || {
        vec![
            create_line(TES, HYNIX, "C1", 20, ""),
            create_line(HYNIX, HANMI, "C2", 20, ""),
        ]
    };
    for closed in [TES, HANMI] {
        let gaps = [
            create_gap(closed, 30, Some(40)),
            create_gap(closed, 50, None),
        ];
        let graph = create_graph(lines()).with_gaps(gaps);
        for (at, expected) in [
            (29, 2),
            (30, 1),
            (39, 1),
            (40, 2),
            (49, 2),
            (50, 1),
            (80, 1),
        ] {
            assert_eq!(count_edges(&graph, HYNIX, at), expected, "{closed} {at}");
        }
        // 선이 없는 회사의 점도 남지 않는다.
        assert_eq!(
            read(&graph, HYNIX, 30)["nodes"].as_array().unwrap().len(),
            2
        );
    }
}

#[test]
fn v26_closed_center_is_unknown_not_empty() {
    let graph = create_graph(vec![create_line(TES, HYNIX, "C1", 20, "")]);
    let graph = graph.with_gaps([create_gap(HYNIX, 30, Some(40))]);
    assert_eq!(read(&graph, HYNIX, 35)["edges"], Value::Null);
    assert_eq!(count_edges(&graph, HYNIX, 40), 1);
}

#[test]
fn v27_answers_for_the_vm_do_not_change() {
    let graph = create_graph(vec![create_line(TES, HYNIX, "C1", 20, "")]);
    let graph = graph.with_gaps([create_gap(TES, 30, None), create_gap(HYNIX, 30, None)]);
    assert_eq!(graph.find_suppliers(HYNIX, 35), Some(vec![TES]));
    assert_eq!(graph.find_customers(TES, 35), Some(vec![HYNIX]));
    assert_eq!(graph.find_evidence(TES, HYNIX, 35).len(), 1);
}
