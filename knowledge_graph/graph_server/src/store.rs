//! PostgreSQL에 저장된 관계를 읽어 메모리에 올린다. 읽기만 한다.
//!
//! 표의 모양은 `knowledge_graph/supply/schema.sql`에 있다.

use std::collections::HashMap;
use std::error::Error;

use postgres::{Client, IsolationLevel, NoTls, Row, Transaction};

use crate::co_movement::{CoMovementLine, RiseDays};
use crate::graph::Graph;
use crate::relation::Relation;
use crate::trading::TradingGap;

// ---------------------------------------------------------------------------
// 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
// ---------------------------------------------------------------------------

/// `url`에는 비밀번호가 있어서 오류 글자에 넣지 않는다.
pub fn load_graph(url: &str) -> Result<Graph, String> {
    let mut client = Client::connect(url, NoTls).map_err(describe)?;
    read_graph(&mut client)
}

pub fn read_graph(client: &mut Client) -> Result<Graph, String> {
    // 읽는 사이에 관계가 통째로 바뀌어도 한 시점의 내용만 읽는다.
    let mut transaction = client
        .build_transaction()
        .isolation_level(IsolationLevel::RepeatableRead)
        .read_only(true)
        .start()
        .map_err(describe)?;
    let data_start = read_data_start(&mut transaction)?;
    let stocks = transaction
        .query("SELECT stock_code, company_name FROM stocks", &[])
        .map_err(describe)?;
    let relations = transaction.query(RELATION_QUERY, &[]).map_err(describe)?;
    let keywords = read_optional(&mut transaction, "relation_keywords", KEYWORD_QUERY)?;
    let co_movements = read_optional(&mut transaction, "co_movements", CO_MOVEMENT_QUERY)?
        .iter()
        .map(create_co_movement)
        .collect::<Result<Vec<_>, _>>()?;
    let gaps = transaction.query(GAP_QUERY, &[]).map_err(describe)?;
    let graph = Graph::new(
        data_start,
        stocks.iter().map(|row| (row.get(0), row.get(1))),
        create_relations(&relations, &keywords),
    );
    Ok(graph
        .with_gaps(gaps.iter().map(create_gap))
        .with_co_movements(co_movements))
}

// ---------------------------------------------------------------------------
// 도우미: 이 파일 안에서만 쓴다.
// ---------------------------------------------------------------------------

/// 날짜는 한국 시간 0시로 바꾼다. 종료일은 그날까지 보이므로 다음 날 0시다.
/// `known_at`은 올림한다. 내리면 저장되기 전에 보이게 된다.
const RELATION_QUERY: &str = "
    SELECT from_id, to_id, contract_id, status = 'active',
           ceil(extract(epoch FROM known_at))::bigint,
           extract(epoch FROM
               (valid_until + 1)::timestamp AT TIME ZONE 'Asia/Seoul')::bigint,
           to_char(valid_until, 'YYYY-MM-DD'), evidence, source_url,
           to_char(known_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD'), relation_id
    FROM relations
    WHERE relation_type = 'supply'
    ORDER BY line_no";

const KEYWORD_QUERY: &str = "
    SELECT relation_id, keyword FROM relation_keywords ORDER BY relation_id, position";

/// 날짜 목록은 글자로 받아 `read_days`가 나눈다. DB에서 하나씩 바꾸면 느리다.
const CO_MOVEMENT_QUERY: &str = "
    SELECT to_char(started_on, 'YYYY-MM-DD'), window_days, threshold,
           ceil(extract(epoch FROM known_at))::bigint, seller, buyer, score,
           seller_hit_days::text, seller_miss_days::text,
           buyer_hit_days::text, buyer_miss_days::text
    FROM co_movements JOIN co_movement_parameters USING (parameter_no)";

/// 끊긴 날과 다시 열린 날도 한국 시간 0시다.
const GAP_QUERY: &str = "
    SELECT stock_code,
           extract(epoch FROM closed_on::timestamp AT TIME ZONE 'Asia/Seoul')::bigint,
           extract(epoch FROM reopened_on::timestamp AT TIME ZONE 'Asia/Seoul')::bigint
    FROM trading_gaps";

const DATA_START_QUERY: &str = "
    SELECT extract(epoch FROM
        data_start::timestamp AT TIME ZONE 'Asia/Seoul')::bigint
    FROM graph_info";

fn read_data_start(transaction: &mut Transaction) -> Result<i64, String> {
    transaction
        .query_opt(DATA_START_QUERY, &[])
        .map_err(describe)?
        .map(|row| row.get(0))
        .ok_or_else(|| "expected a saved graph but graph_info is empty".into())
}

/// 화면에만 쓰는 표다. 아직 안 만든 서버에서도 켜지게, 없으면 빈 것으로 본다.
fn read_optional(
    transaction: &mut Transaction,
    table: &str,
    query: &str,
) -> Result<Vec<Row>, String> {
    let found = transaction
        .query_one("SELECT to_regclass($1) IS NOT NULL", &[&table])
        .map_err(describe)?;
    if !found.get::<_, bool>(0) {
        return Ok(Vec::new());
    }
    transaction.query(query, &[]).map_err(describe)
}

fn create_relations(relations: &[Row], keywords: &[Row]) -> Vec<Relation> {
    let mut found: HashMap<&str, Vec<String>> = HashMap::new();
    for row in keywords {
        found.entry(row.get(0)).or_default().push(row.get(1));
    }
    let relations = relations.iter().map(|row| {
        let keywords = found.remove(row.get::<_, &str>(10)).unwrap_or_default();
        create_relation(row, keywords)
    });
    relations.collect()
}

fn create_co_movement(row: &Row) -> Result<CoMovementLine, String> {
    Ok(CoMovementLine {
        started_on: row.get(0),
        window_days: row.get(1),
        threshold: row.get(2),
        known_at: row.get(3),
        seller: row.get(4),
        buyer: row.get(5),
        score: row.get(6),
        when_buyer_rose: RiseDays {
            hits: read_days(row.get(7))?,
            misses: read_days(row.get(8))?,
        },
        when_seller_rose: RiseDays {
            hits: read_days(row.get(9))?,
            misses: read_days(row.get(10))?,
        },
    })
}

/// `{2026-12-01,2026-12-02}`를 `[20261201, 20261202]`로. 날짜 순서다.
fn read_days(text: &str) -> Result<Vec<i32>, String> {
    let days = text.trim_matches(['{', '}']).split_terminator(',');
    let mut days = days
        .map(|day| day.replace('-', "").parse())
        .collect::<Result<Vec<_>, _>>()
        .map_err(|_| format!("expected days like {{2026-12-01}} but got {text:?}"))?;
    days.sort_unstable();
    Ok(days)
}

fn create_relation(row: &Row, keywords: Vec<String>) -> Relation {
    Relation {
        seller: row.get(0),
        buyer: row.get(1),
        contract_id: row.get(2),
        is_active: row.get(3),
        known_at: row.get(4),
        hidden_at: row.get(5),
        valid_until: row.get(6),
        evidence: row.get(7),
        source_url: row.get(8),
        known_on: row.get(9),
        keywords,
    }
}

fn create_gap(row: &Row) -> TradingGap {
    TradingGap {
        stock: row.get(0),
        closed_at: row.get(1),
        reopened_at: row.get(2),
    }
}

/// 자세한 이유는 안쪽 오류에 있어서 함께 적는다.
pub(crate) fn describe(error: postgres::Error) -> String {
    match error.source() {
        Some(source) => format!("postgres: {error}: {source}"),
        None => format!("postgres: {error}"),
    }
}
