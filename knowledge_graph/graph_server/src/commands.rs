//! 질문 하나에 답한다. VM이 쓰는 질문과 답의 모양은
//! `knowledge_graph/vm-guide.md`에 있다.

use serde::Serialize;

use crate::graph::Graph;
use crate::network::write_network;
use crate::relation::Relation;
use crate::resp::Reply;

// ---------------------------------------------------------------------------
// 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
// ---------------------------------------------------------------------------

pub fn answer(graph: &Graph, words: &[String]) -> Reply {
    let words: Vec<&str> = words.iter().map(String::as_str).collect();
    let Some((name, arguments)) = words.split_first() else {
        return Reply::Error("expected a command but got nothing".into());
    };
    let name = name.to_ascii_uppercase();
    let result = match name.as_str() {
        "SUPPLIERS" => answer_companies(arguments, |stock, at| graph.find_suppliers(stock, at)),
        "CUSTOMERS" => answer_companies(arguments, |stock, at| graph.find_customers(stock, at)),
        "EVIDENCE" => answer_evidence(graph, arguments),
        "RELATIONS" => answer_network(graph, arguments),
        "PING" => Ok(Reply::Pong),
        // redis 라이브러리가 연결하자마자 자기 이름을 알려 준다. 쓰지 않는다.
        "CLIENT" => Ok(Reply::Ok),
        _ => Err(format!("unknown command {name:?}")),
    };
    result.unwrap_or_else(Reply::Error)
}

// ---------------------------------------------------------------------------
// 도우미: 이 파일 안에서만 쓴다.
// ---------------------------------------------------------------------------

/// 5138년이다. 이보다 크면 초가 아니라 밀리초를 보낸 것이다. 그대로 찾으면
/// 모든 계약이 끝난 것으로 보여 "없음"이라고 잘못 답한다.
const MAX_SECONDS: i64 = 100_000_000_000;

#[derive(Serialize)]
struct Evidence<'a> {
    contract_id: &'a str,
    evidence: &'a str,
    source_url: &'a str,
    known_at: i64,
    valid_until: &'a str,
}

fn answer_companies<'a>(
    arguments: &[&str],
    find: impl FnOnce(&str, i64) -> Option<Vec<&'a str>>,
) -> Result<Reply, String> {
    let [stock, time] = arguments else {
        return Err("expected: SUPPLIERS or CUSTOMERS <stock> <unix seconds>".into());
    };
    let companies = find(stock, parse_time(time)?);
    let companies = companies.map(|found| found.into_iter().map(String::from).collect());
    Ok(Reply::List(companies))
}

fn answer_evidence(graph: &Graph, arguments: &[&str]) -> Result<Reply, String> {
    let [seller, buyer, time] = arguments else {
        return Err("expected: EVIDENCE <seller> <buyer> <unix seconds>".into());
    };
    let found = graph.find_evidence(seller, buyer, parse_time(time)?);
    let lines = found.into_iter().map(write_evidence);
    Ok(Reply::List(Some(lines.collect::<Result<_, _>>()?)))
}

fn answer_network(graph: &Graph, arguments: &[&str]) -> Result<Reply, String> {
    let [stock, time] = arguments else {
        return Err("expected: RELATIONS <stock> <unix seconds>".into());
    };
    let network = write_network(graph, stock, parse_time(time)?);
    network.map(Reply::Text).map_err(|error| error.to_string())
}

fn parse_time(text: &str) -> Result<i64, String> {
    text.parse()
        .ok()
        .filter(|seconds| (0..MAX_SECONDS).contains(seconds))
        .ok_or_else(|| format!("expected Unix seconds but got {text:?}"))
}

fn write_evidence(relation: &Relation) -> Result<String, String> {
    let evidence = Evidence {
        contract_id: &relation.contract_id,
        evidence: &relation.evidence,
        source_url: &relation.source_url,
        known_at: relation.known_at,
        valid_until: &relation.valid_until,
    };
    serde_json::to_string(&evidence).map_err(|error| error.to_string())
}
