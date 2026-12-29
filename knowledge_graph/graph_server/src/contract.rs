//! 계약 하나에서 어느 시각에 맞는 줄을 고른다. `graph.rs`만 쓴다.

use std::collections::HashMap;

use crate::relation::Relation;

/// 계약 하나에서 사는 회사 하나에 대한 줄 전부. `known_at` 순서다.
pub(crate) struct Contract {
    pub(crate) lines: Vec<Relation>,
}

impl Contract {
    /// `at`까지 알려진 것 중 마지막 줄만 맞다. 그 앞 줄은 정정되기 전 내용이다.
    pub(crate) fn find_visible(&self, at: i64) -> Option<&Relation> {
        let known = self.lines.partition_point(|line| line.known_at <= at);
        let latest = self.lines[..known].last()?;
        latest.is_visible(at).then_some(latest)
    }
}

/// 계약 번호와 사는 회사가 같은 줄끼리 묶는다.
pub(crate) fn group_by_contract(relations: impl IntoIterator<Item = Relation>) -> Vec<Contract> {
    let mut numbers: HashMap<(String, String), usize> = HashMap::new();
    let mut contracts: Vec<Contract> = Vec::new();
    for relation in relations {
        let key = (relation.contract_id.clone(), relation.buyer.clone());
        let number = *numbers.entry(key).or_insert_with(|| {
            contracts.push(Contract { lines: Vec::new() });
            contracts.len() - 1
        });
        contracts[number].lines.push(relation);
    }
    for contract in &mut contracts {
        // 같은 시각이면 저장한 순서가 그대로 남는 정렬이다.
        contract.lines.sort_by_key(|line| line.known_at);
    }
    contracts
}
