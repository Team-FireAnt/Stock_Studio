//! 같은 질문에 파이썬과 똑같이 답하는지 본다.
//!
//! 답 파일은 `create_python_answers.py`가 만든다. `PYTHON_ANSWERS`에 다른
//! 파일을 넣으면 그것과 비교한다.

use std::time::Instant;

mod common;

use common::{read_graph, ANSWER_PATH};

fn write_companies(answer: Option<Vec<&str>>) -> String {
    answer.map_or("null".into(), |companies| companies.join(","))
}

#[test]
fn answers_are_the_same_as_python() {
    let path = std::env::var("PYTHON_ANSWERS").unwrap_or(ANSWER_PATH.into());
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
