//! 화면이 관계 그림을 그릴 때 쓰는 JSON을 만든다.
//!
//! 칸 이름과 뜻은 화면 팀이 정했다(#88의 5번).

use std::collections::{BTreeMap, BTreeSet};

use serde::Serialize;

use crate::graph::Graph;
use crate::network_details::{
    create_co_movement, create_contracts, create_keywords, CoMovement, Contract, ContractLines,
    Keyword,
};
use crate::relation::Relation;

// ---------------------------------------------------------------------------
// 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
// ---------------------------------------------------------------------------

/// `at`에 `center`와 사고파는 회사 전부. 모르면 `edges`가 `null`이다.
///
/// 그때 거래가 끊긴 회사는 뺀다. `center`가 끊겼으면 "없음"이 아니라 `null`이다.
pub fn write_network(graph: &Graph, center: &str, at: i64) -> serde_json::Result<String> {
    let is_shown = graph.is_known(center, at) && graph.is_trading(center, at);
    let contracts = is_shown.then(|| find_shown_contracts(graph, center, at));
    let edges = contracts.as_deref().map(create_edges);
    let nodes = create_nodes(graph, center, edges.as_deref().unwrap_or_default());
    let pairs = edges
        .as_ref()
        .map(|edges| edges.iter().map(|edge| (edge.from, edge.to)).collect());
    let co_movement = pairs.and_then(|pairs: Vec<_>| create_co_movement(graph, center, &pairs, at));
    serde_json::to_string(&Network {
        center,
        nodes,
        edges,
        contracts: contracts.as_deref().map(create_contracts),
        keywords: contracts.as_deref().map(create_keywords),
        co_movement,
    })
}

// ---------------------------------------------------------------------------
// 도우미: 이 파일 안에서만 쓴다.
// ---------------------------------------------------------------------------

#[derive(Serialize)]
struct Network<'a> {
    center: &'a str,
    nodes: Vec<Node<'a>>,
    edges: Option<Vec<Edge<'a>>>,
    contracts: Option<Vec<Contract<'a>>>,
    keywords: Option<Vec<Keyword<'a>>>,
    co_movement: Option<CoMovement<'a>>,
}

#[derive(Serialize)]
struct Node<'a> {
    code: &'a str,
    name: &'a str,
}

#[derive(Serialize)]
struct Edge<'a> {
    from: &'a str,
    to: &'a str,
    kind: &'static str,
    label: &'a str,
    source: &'static str,
    link: &'a str,
    since: &'a str,
}

const NO_CONTENT: &str = "공급 계약";

fn find_shown_contracts<'a>(graph: &'a Graph, center: &str, at: i64) -> Vec<ContractLines<'a>> {
    let contracts = graph.find_contracts(center, at).into_iter();
    contracts
        .filter(|(_, line)| is_pair_trading(graph, line, at))
        .collect()
}

/// 회사 한 쌍에 선은 하나다. 계약이 여럿이면 내용과 링크는 가장 최근 계약,
/// `since`는 가장 먼저 알려진 계약의 것이다.
fn create_edges<'a>(contracts: &[ContractLines<'a>]) -> Vec<Edge<'a>> {
    let mut pairs: BTreeMap<_, Vec<ContractLines>> = BTreeMap::new();
    for &(first, latest) in contracts {
        let pair = (latest.seller.as_str(), latest.buyer.as_str());
        pairs.entry(pair).or_default().push((first, latest));
    }
    let edges = pairs.into_values().filter_map(|mut contracts| {
        contracts.sort_by_key(|(first, _)| (first.known_at, &first.contract_id));
        let (oldest, _) = contracts.first()?;
        let (_, newest) = contracts.last()?;
        Some(Edge {
            from: &newest.seller,
            to: &newest.buyer,
            kind: "supplies",
            label: newest.find_content().unwrap_or(NO_CONTENT),
            source: "공시",
            link: &newest.source_url,
            since: &oldest.known_on,
        })
    });
    edges.collect()
}

fn is_pair_trading(graph: &Graph, line: &Relation, at: i64) -> bool {
    graph.is_trading(&line.seller, at) && graph.is_trading(&line.buyer, at)
}

/// 가운데 회사가 맨 앞이다. 회사 목록에 없는 종목은 넣지 않는다.
fn create_nodes<'a>(graph: &'a Graph, center: &'a str, edges: &[Edge<'a>]) -> Vec<Node<'a>> {
    let mut others: BTreeSet<_> = edges.iter().flat_map(|edge| [edge.from, edge.to]).collect();
    others.remove(center);
    let codes = std::iter::once(center).chain(others);
    codes
        .filter_map(|code| {
            let name = graph.find_name(code)?;
            Some(Node { code, name })
        })
        .collect()
}
