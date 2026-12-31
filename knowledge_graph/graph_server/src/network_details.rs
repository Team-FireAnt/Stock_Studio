//! 화면 그림에 덧붙이는 것. 계약과 공시, 그 키워드, 함께 움직인 정도다.
//!
//! 칸 이름과 뜻은 `knowledge_graph/guide/data.md`에 있다.

use std::cmp::Reverse;
use std::collections::BTreeMap;

use serde::Serialize;

use crate::co_movement::PairScore;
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
pub struct Contract<'a> {
    from: &'a str,
    to: &'a str,
    /// 공시에 적혀 있지 않으면 `None`이다.
    content: Option<&'a str>,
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
    hit_days: Option<Vec<String>>,
    miss_days: Option<Vec<String>>,
}

/// 키워드가 없는 계약까지 전부. 나중에 알려진 것이 앞이다.
pub fn create_contracts<'a>(contracts: &[ContractLines<'a>]) -> Vec<Contract<'a>> {
    let mut lines: Vec<_> = contracts.iter().collect();
    lines.sort_by_key(|line| create_newest_first_key(line));
    lines.into_iter().map(create_contract).collect()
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
            lines.sort_by_key(|line| create_newest_first_key(line));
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

fn create_newest_first_key<'a>((first, _): &ContractLines<'a>) -> Reverse<(i64, &'a str)> {
    Reverse((first.known_at, &first.contract_id))
}

fn create_contract<'a>((first, latest): &ContractLines<'a>) -> Contract<'a> {
    Contract {
        from: &latest.seller,
        to: &latest.buyer,
        content: latest.find_content(),
        link: &latest.source_url,
        since: &first.known_on,
    }
}

/// 가운데 회사가 오른 날을 기준으로 준다.
fn create_pair<'a>(from: &'a str, to: &'a str, center: &str, pair: &PairScore) -> Pair<'a> {
    let days = if to == center {
        &pair.when_buyer_rose
    } else {
        &pair.when_seller_rose
    };
    // 점수를 모르면 날짜도 모른다. 맞은 날이 없는 것으로 보이면 안 된다.
    let write = |days: &[i32]| pair.score.map(|_| days.iter().map(write_day).collect());
    Pair {
        from,
        to,
        score: pair.score.map(round_score),
        hit_days: write(&days.hits),
        miss_days: write(&days.misses),
    }
}

/// `20261201`을 `2026-12-01`로 쓴다.
fn write_day(day: &i32) -> String {
    format!(
        "{:04}-{:02}-{:02}",
        day / 10_000,
        day / 100 % 100,
        day % 100
    )
}

/// 0을 더하면 -0.0이 0.0이 된다.
fn round_score(score: f64) -> f64 {
    (score * 100.0).round() / 100.0 + 0.0
}
