//! #21과 맞춘 예제 파일의 입력 계약만 확인한다. VM의 관계 조회는 별도 작업이다.
use serde::Deserialize;

#[derive(Deserialize)]
struct Snapshot {
    leader: String,
    known_at: i64,
    // 필드 누락과 명시적인 null을 구별하기 위해 Value로 읽는다.
    suppliers: serde_json::Value,
}

#[test]
fn supplier_example_distinguishes_unknown_known_and_empty() {
    let snapshots: Vec<Snapshot> = include_str!("../../examples/composition/suppliers.jsonl")
        .lines()
        .map(|line| serde_json::from_str(line).unwrap())
        .collect();
    let at = |leader: &str, time: i64| {
        snapshots
            .iter()
            .filter(|row| row.leader == leader && row.known_at <= time)
            .max_by_key(|row| row.known_at)
            .map(|row| &row.suppliers)
    };
    assert_eq!(at("000660", 1798075739), None);
    assert_eq!(at("042700", 1798075800), None);
    assert_eq!(at("000660", 1798075799), Some(&serde_json::Value::Null));
    assert_eq!(
        at("000660", 1798075800),
        Some(&serde_json::json!(["042700"]))
    );
    assert_eq!(at("000660", 1798075860), Some(&serde_json::json!([])));
}
