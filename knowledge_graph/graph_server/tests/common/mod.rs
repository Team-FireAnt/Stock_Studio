//! 파이썬이 만든 답 파일을 읽는다. 시험 여러 개가 함께 쓴다.

use graph_server::graph::Graph;
use graph_server::relation::Relation;

pub const ANSWER_PATH: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/python_answers.tsv");

pub fn read_graph(rows: &[Vec<&str>]) -> Graph {
    let mut data_start = None;
    let (mut stocks, mut relations) = (Vec::new(), Vec::new());
    for row in rows {
        match row[..] {
            ["start", start] => data_start = Some(start.parse().unwrap()),
            ["stock", stock] => stocks.push((stock.to_string(), stock.to_string())),
            ["relation", seller, buyer, contract, status, known, hidden, evidence, url] => {
                relations.push(Relation {
                    seller: seller.into(),
                    buyer: buyer.into(),
                    contract_id: contract.into(),
                    is_active: status == "active",
                    known_at: known.parse().unwrap(),
                    hidden_at: hidden.parse().unwrap(),
                    known_on: String::new(),
                    valid_until: String::new(),
                    evidence: evidence.into(),
                    source_url: url.into(),
                    keywords: vec![],
                });
            }
            _ => {}
        }
    }
    Graph::new(data_start.unwrap(), stocks, relations)
}
