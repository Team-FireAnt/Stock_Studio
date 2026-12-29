//! 화면 그림에 덧붙이는 키워드와 함께 움직인 정도를 본다. (검증 66, 67)

use graph_server::co_movement::{CoMovementLine, RiseDays};
use graph_server::graph::Graph;
use graph_server::network::write_network;
use graph_server::relation::Relation;
use graph_server::trading::TradingGap;
use serde_json::{json, Value};

const HYNIX: &str = "000660";
const HANMI: &str = "042700";
const TES: &str = "095610";

fn create_line(seller: &str, buyer: &str, contract: &str, day: i64, words: &[&str]) -> Relation {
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
        keywords: words.iter().map(|word| word.to_string()).collect(),
    }
}

fn create_days(hits: &[i32], misses: &[i32]) -> RiseDays {
    RiseDays {
        hits: hits.to_vec(),
        misses: misses.to_vec(),
    }
}

fn create_score(month: &str, known_at: i64, seller: &str, score: Option<f64>) -> CoMovementLine {
    CoMovementLine {
        started_on: month.into(),
        window_days: 120,
        threshold: 0.3,
        known_at,
        seller: seller.into(),
        buyer: HYNIX.into(),
        score,
        when_buyer_rose: create_days(&[20260903, 20261130], &[20261005]),
        when_seller_rose: create_days(&[20260904], &[]),
    }
}

fn create_graph(relations: Vec<Relation>, scores: Vec<CoMovementLine>) -> Graph {
    let stocks = [(HYNIX, "SK하이닉스"), (HANMI, "한미반도체"), (TES, "테스")];
    let stocks = stocks.map(|(code, name)| (code.to_string(), name.to_string()));
    Graph::new(10, stocks, relations).with_co_movements(scores)
}

fn read(graph: &Graph, center: &str, at: i64) -> Value {
    serde_json::from_str(&write_network(graph, center, at).unwrap()).unwrap()
}

#[test]
fn v66_keywords_group_contracts_with_their_disclosures() {
    let graph = create_graph(
        vec![
            create_line(TES, HYNIX, "C1", 20, &["제조장비"]),
            create_line(TES, HYNIX, "C2", 21, &["제조장비", "HBM"]),
            create_line(HYNIX, HANMI, "C3", 22, &["제조장비"]),
            create_line(HANMI, HYNIX, "C4", 23, &[]),
        ],
        vec![],
    );
    let keywords = &read(&graph, HYNIX, 30)["keywords"];
    let names: Vec<_> = (0..2).map(|i| keywords[i]["name"].clone()).collect();
    assert_eq!(names, ["제조장비", "HBM"]);
    assert_eq!(keywords.as_array().unwrap().len(), 2);
    let links: Vec<_> = (0..3)
        .map(|i| keywords[0]["contracts"][i]["link"].clone())
        .collect();
    assert_eq!(
        links,
        ["C3/22", "C2/21", "C1/20"].map(|end| format!("https://example.com/{end}"))
    );
    assert_eq!(
        keywords[1]["contracts"],
        json!([{"from": TES, "to": HYNIX, "content": "C2 장비",
                "link": "https://example.com/C2/21", "since": "2026-12-21"}])
    );
    // 알려지기 전의 계약은 키워드에도 없다.
    assert_eq!(
        read(&graph, HYNIX, 20)["keywords"][0]["contracts"]
            .as_array()
            .unwrap()
            .len(),
        1
    );
}

#[test]
fn v66_corrected_contract_uses_words_of_the_correction() {
    let graph = create_graph(
        vec![
            create_line(TES, HYNIX, "C1", 20, &["옛말"]),
            create_line(TES, HYNIX, "C1", 25, &["새말"]),
        ],
        vec![],
    );
    let contract = &read(&graph, HYNIX, 30)["keywords"][0];
    assert_eq!(contract["name"], "새말");
    assert_eq!(contract["contracts"][0]["since"], "2026-12-20");
    assert_eq!(read(&graph, HYNIX, 24)["keywords"][0]["name"], "옛말");
}

#[test]
fn v67_score_has_exactly_the_agreed_shape() {
    let line = create_line(TES, HYNIX, "C1", 20, &[]);
    let graph = create_graph(
        vec![line],
        vec![create_score("2026-12-01", 20, TES, Some(0.6149))],
    );
    assert_eq!(
        read(&graph, HYNIX, 20)["co_movement"],
        json!({"started_on": "2026-12-01", "window_days": 120, "threshold": 0.3,
               "pairs": [{"from": TES, "to": HYNIX, "score": 0.61,
                          "hit_days": ["2026-09-03", "2026-11-30"], "miss_days": ["2026-10-05"]}]})
    );
    // 파는 회사를 가운데에 놓으면 그 회사가 오른 날이 나온다.
    let pair = &read(&graph, TES, 20)["co_movement"]["pairs"][0];
    assert_eq!(pair["hit_days"], json!(["2026-09-04"]));
    assert_eq!(pair["miss_days"], json!([]));
}

#[test]
fn v67_uses_latest_month_known_at_that_time() {
    let line = create_line(TES, HYNIX, "C1", 12, &[]);
    let scores = vec![
        create_score("2026-12-01", 30, TES, Some(0.5)),
        create_score("2026-11-02", 15, TES, Some(0.2)),
    ];
    let graph = create_graph(vec![line], scores);
    let find = |at| read(&graph, HYNIX, at)["co_movement"].clone();
    assert_eq!(find(14), Value::Null);
    assert_eq!(find(15)["started_on"], "2026-11-02");
    assert_eq!(find(29)["pairs"][0]["score"], 0.2);
    assert_eq!(find(30)["started_on"], "2026-12-01");
}

#[test]
fn v67_unknown_score_is_not_zero() {
    let lines = vec![
        create_line(TES, HYNIX, "C1", 20, &[]),
        create_line(HANMI, HYNIX, "C2", 20, &[]),
    ];
    let scores = vec![create_score("2026-12-01", 20, TES, None)];
    let movement = read(&create_graph(lines, scores), HYNIX, 20)["co_movement"].clone();
    // 이달에 점수를 매기지 않은 한미반도체는 목록에 없다.
    assert_eq!(
        movement["pairs"],
        json!([{"from": TES, "to": HYNIX, "score": null,
                "hit_days": null, "miss_days": null}])
    );
    let line = create_line(TES, HYNIX, "C1", 20, &[]);
    let scores = vec![create_score("2026-12-01", 20, TES, Some(-0.003))];
    let text = write_network(&create_graph(vec![line], scores), HYNIX, 20).unwrap();
    assert!(text.contains(r#""score":0.0,"#), "{text}");
}

#[test]
fn v67_only_shown_pairs_have_scores_and_keywords() {
    let lines = vec![
        create_line(TES, HYNIX, "C1", 20, &["제조장비"]),
        create_line(HANMI, HYNIX, "C2", 20, &["제조장비"]),
    ];
    let scores = vec![
        create_score("2026-12-01", 20, TES, Some(0.5)),
        create_score("2026-12-01", 20, HANMI, Some(0.6)),
    ];
    let graph = create_graph(lines, scores).with_gaps([TradingGap {
        stock: HANMI.into(),
        closed_at: 20,
        reopened_at: None,
    }]);
    let network = read(&graph, HYNIX, 20);
    assert_eq!(network["co_movement"]["pairs"].as_array().unwrap().len(), 1);
    assert_eq!(
        network["keywords"][0]["contracts"]
            .as_array()
            .unwrap()
            .len(),
        1
    );
    // 관계를 모르는 회사는 덧붙인 칸도 "모름"이다.
    for (center, at) in [("999999", 20), (HYNIX, 9), (HANMI, 20)] {
        let unknown = read(&graph, center, at);
        assert_eq!(unknown["keywords"], Value::Null);
        assert_eq!(unknown["co_movement"], Value::Null);
    }
}
