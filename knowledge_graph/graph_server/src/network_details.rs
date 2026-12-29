//! 화면 그림에 덧붙이는 것. 공시의 키워드와 함께 움직인 정도다.
//!
//! 칸 이름과 뜻은 `knowledge_graph/guide/data.md`에 있다.

use std::cmp::Reverse;
use std::collections::BTreeMap;

use serde::Serialize;

use crate::co_movement::{HitCount, PairScore};
use crate::graph::Graph;
use crate::relation::Relation;

/// (처음 알려진 줄, 지금 맞는 줄)
pub type ContractLines<'a> = (&'a Relation, &'a Relation);

#[derive(Serialize)]
pub struct Keyword<'a> {
    name: &'a str,
    contracts: Vec<Contract<'a>>,
}

#[derive(Serialize)]
struct Contract<'a> {
    from: &'a str,
    to: &'a str,
    content: &'a str,
    link: &'a str,
    since: &'a str,
}

#[derive(Serialize)]
pub struct CoMovement<'a> {
    started_on: &'a str,
    window_days: i32,
    threshold: f64,
    pairs: Vec<Pair<'a>>,
}

#[derive(Serialize)]
struct Pair<'a> {
    from: &'a str,
    to: &'a str,
    score: Option<f64>,
    center_rises: Option<i32>,
    partner_hits: Option<i32>,
}

/// 계약이 많은 키워드가 앞이고, 계약은 나중에 알려진 것이 앞이다.
pub fn create_keywords<'a>(contracts: &[ContractLines<'a>]) -> Vec<Keyword<'a>> {
    let mut groups: BTreeMap<&str, Vec<&ContractLines>> = BTreeMap::new();
    for contract in contracts {
        for keyword in &contract.1.keywords {
            groups.entry(keyword).or_default().push(contract);
        }
    }
    let mut keywords: Vec<_> = groups
        .into_iter()
        .map(|(name, mut lines)| {
            lines.sort_by_key(|(first, _)| Reverse((first.known_at, &first.contract_id)));
            let contracts = lines.into_iter().map(create_contract).collect();
            Keyword { name, contracts }
        })
        .collect();
    keywords.sort_by_key(|keyword| Reverse(keyword.contracts.len()));
    keywords
}

/// 그때 쓸 점수가 아예 없으면 `None`이다. `pairs`는 (파는 회사, 사는 회사)다.
pub fn create_co_movement<'a>(
    graph: &'a Graph,
    center: &str,
    pairs: &[(&'a str, &'a str)],
    at: i64,
) -> Option<CoMovement<'a>> {
    let month = graph.find_co_movement(at)?;
    let pairs = pairs.iter().filter_map(|&(from, to)| {
        let pair = month.find_pair(from, to)?;
        Some(create_pair(from, to, center, pair))
    });
    Some(CoMovement {
        started_on: &month.started_on,
        window_days: month.window_days,
        threshold: month.threshold,
        pairs: pairs.collect(),
    })
}

fn create_contract<'a>((first, latest): &ContractLines<'a>) -> Contract<'a> {
    Contract {
        from: &latest.seller,
        to: &latest.buyer,
        content: latest.find_content().unwrap_or_default(),
        link: &latest.source_url,
        since: &first.known_on,
    }
}

/// 횟수는 가운데 회사가 오른 날을 기준으로 준다.
fn create_pair<'a>(from: &'a str, to: &'a str, center: &str, pair: &PairScore) -> Pair<'a> {
    let HitCount { rises, hits } = if to == center {
        pair.when_buyer_rose
    } else {
        pair.when_seller_rose
    };
    // 점수를 모르면 횟수도 주지 않는다. 0번으로 보이면 안 된다.
    let count = pair.score.map(|_| (rises, hits));
    Pair {
        from,
        to,
        score: pair.score.map(round_score),
        center_rises: count.map(|(rises, _)| rises),
        partner_hits: count.map(|(_, hits)| hits),
    }
}

/// 0을 더하면 -0.0이 0.0이 된다.
fn round_score(score: f64) -> f64 {
    (score * 100.0).round() / 100.0 + 0.0
}
