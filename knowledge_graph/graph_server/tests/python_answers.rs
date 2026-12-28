//! 같은 질문에 파이썬과 똑같이 답하는지 본다.
//!
//! 답 파일은 `create_python_answers.py`가 만든다. `PYTHON_ANSWERS`에 다른
//! 파일을 넣으면 그것과 비교한다.

use std::time::Instant;

use graph_server::graph::Graph;
use graph_server::relation::Relation;

fn read_graph(rows: &[Vec<&str>]) -> Graph {
    let mut data_start = None;
    let (mut stocks, mut relations) = (Vec::new(), Vec::new());
    for row in rows {
        match row[..] {
            ["start", start] => data_start = Some(start.parse().unwrap()),
            ["stock", stock] => stocks.push(stock.to_string()),
            ["relation", seller, buyer, contract, status, known, hidden, evidence, url] => {
                relations.push(Relation {
                    seller: seller.into(),
                    buyer: buyer.into(),
                    contract_id: contract.into(),
                    is_active: status == "active",
                    known_at: known.parse().unwrap(),
                    hidden_at: hidden.parse().unwrap(),
                    evidence: evidence.into(),
                    source_url: url.into(),
                });
            }
            _ => {}
        }
    }
    Graph::new(data_start.unwrap(), stocks, relations)
}

fn write_companies(answer: Option<Vec<&str>>) -> String {
    answer.map_or("null".into(), |companies| companies.join(","))
}

#[test]
fn answers_are_the_same_as_python() {
    let path = std::env::var("PYTHON_ANSWERS")
        .unwrap_or(concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/python_answers.tsv").into());
    let text = std::fs::read_to_string(path).unwrap();
    let rows: Vec<Vec<&str>> = text
        .lines()
        .map(|line| line.split('\t').collect())
        .collect();
    let graph = read_graph(&rows);
    let started = Instant::now();
    let mut count = 0;
    for row in &rows {
        let (answer, expected) = match row[..] {
            ["suppliers", stock, at, expected] => (
                write_companies(graph.find_suppliers(stock, at.parse().unwrap())),
                expected,
            ),
            ["customers", stock, at, expected] => (
                write_companies(graph.find_customers(stock, at.parse().unwrap())),
                expected,
            ),
            ["evidence", seller, buyer, at, expected] => {
                let found = graph.find_evidence(seller, buyer, at.parse().unwrap());
                let texts: Vec<_> = found.iter().map(|line| line.evidence.as_str()).collect();
                (texts.join(","), expected)
            }
            _ => continue,
        };
        assert_eq!(answer, expected, "{row:?}");
        count += 1;
    }
    println!("{count} answers in {:?}", started.elapsed());
    assert!(count >= 1000);
}
