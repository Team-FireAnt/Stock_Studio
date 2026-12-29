//! 브라우저에서 코드 검사와 백테스트를 한다. 파일과 서버를 쓰지 않고, 필요한 것을 모두 글자로 받는다.
//! 쓰는 법은 `alchemy/spec/browser.md`에 있다.

use std::collections::{HashMap, HashSet};
use std::fmt::Display;
use std::io::Cursor;

use chrono::DateTime;
use serde::Deserialize;
use serde_json::{json, Number};

use crate::account::Costs;
use crate::bars::{find_required_fields, BarReader};
use crate::compiler;
use crate::module::{is_stock_set_field, Module, Result};
use crate::replay::{parse_cash, parse_cost, Portfolio, Settings, TraceRequest};
use crate::report::Report;

// ---------------------------------------------------------------------------
// 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
// ---------------------------------------------------------------------------

/// 전략 코드가 맞는지 본다. 답은 시세 서버의 `/strategy/check`와 같은 JSON이다.
pub fn check(source: &str) -> String {
    let result = match compiler::compile(source) {
        Ok(module) => check_columns(&module)
            .map(|()| format!("{}m", module.minutes))
            .map_err(Report::from_run_error),
        Err(error) => Err(Report::from_compile_error(error)),
    };
    let (interval, errors) = match result {
        Ok(interval) => (Some(interval), json!([])),
        Err(report) => (None, json!(report)["errors"].take()),
    };
    json!({ "ok": interval.is_some(), "interval": interval, "errors": errors }).to_string()
}

/// 지난 봉으로 전략을 돌린다. `request`는 `/strategy/run`에 보내는 값에 `candles`와 `relations`를
/// 더한 JSON이고, 답은 `/strategy/run`과 같은 JSON이다. 실패해도 같은 모양으로 답한다.
pub fn run(request: &str) -> String {
    let report = match serde_json::from_str::<RunRequest>(request) {
        Ok(request) => run_request(&request),
        Err(error) => Report::from_run_error(format!("요청을 읽지 못했습니다: {error}")),
    };
    report.to_json().unwrap_or_else(|error| {
        json!({ "ok": false, "errors": [{ "message": error }] }).to_string()
    })
}

// ---------------------------------------------------------------------------
// 도우미
// ---------------------------------------------------------------------------

const BAR_COLUMNS: &str = "bar_open_time\tbar_close_time\topen\thigh\tlow\tclose\tvolume\ttraded_value\tprev_day_close\tstock.ticker";
const LEADER_COLUMNS: &str = "\tleader.ticker\tleader.close\tleader.prev_day_close";
const RELATION_COLUMNS: &str = "\tleader.suppliers\tleader.customers";

#[derive(Deserialize)]
struct RunRequest {
    source: String,
    /// 사고팔 종목. 같은 시각의 봉은 여기 적힌 순서대로 사고판다.
    codes: Vec<String>,
    leader: Option<String>,
    cash: Number,
    #[serde(default)]
    fee_pct: f64,
    #[serde(default)]
    tax_pct: f64,
    trace: Option<Trace>,
    /// 거짓이면 선, 표식, 기준선을 빈 목록으로 준다.
    #[serde(default = "draws_by_default")]
    drawings: bool,
    /// 사고팔 종목과 기준 종목의 끝난 봉.
    candles: Vec<Candle>,
    /// 기준 종목의 관계. 바뀔 때마다 하나씩 있다.
    relations: Option<Vec<Relation>>,
}

#[derive(Deserialize)]
struct Trace {
    code: String,
    from: String,
    to: String,
}

/// 시세 서버가 주는 봉(이슈 #57).
#[derive(Deserialize)]
struct Candle {
    code: String,
    time: String,
    bar_close_time: String,
    open: Number,
    high: Number,
    low: Number,
    close: Number,
    volume: Number,
    traded_value: Number,
    prev_close: Option<Number>,
}

/// `known_at`부터 다음 줄 전까지의 관계(이슈 #21). `null`이거나 칸이 없으면 모름이다.
#[derive(Deserialize)]
struct Relation {
    known_at: i64,
    suppliers: Option<Vec<String>>,
    customers: Option<Vec<String>>,
}

fn draws_by_default() -> bool {
    true
}

/// 봉을 넣기 전에도 알 수 있는, 전략에 필요한 값을 화면이 줄 수 없는 경우를 찾는다.
fn check_columns(module: &Module) -> Result<()> {
    let columns = [BAR_COLUMNS, LEADER_COLUMNS, RELATION_COLUMNS].concat();
    BarReader::new(Box::new(Cursor::new(columns)), module, false, true).map(|_| ())
}

fn run_request(request: &RunRequest) -> Report {
    match compiler::compile(&request.source) {
        Ok(module) => replay(&module, request).unwrap_or_else(Report::from_run_error),
        Err(error) => Report::from_compile_error(error),
    }
}

fn replay(module: &Module, request: &RunRequest) -> Result<Report> {
    let settings = create_settings(request)?;
    let needs_relations = find_required_fields(module)
        .iter()
        .any(|name| is_stock_set_field(name));
    if needs_relations && request.relations.is_none() {
        return Err("공급사나 고객사를 쓰는 전략에는 relations가 필요합니다.".into());
    }
    let table = Cursor::new(create_table(request)?);
    let mut bars = BarReader::new(Box::new(table), module, false, true)?;
    let mut report = Report::new();
    report.set_interval(module.minutes);
    if !request.drawings {
        report.skip_drawings();
    }
    let mut portfolio = Portfolio::new(module, None, &settings);
    while let Some(bar) = bars.read_next()? {
        portfolio.step(bar)?.add_to(&mut report)?;
    }
    for result in portfolio.finish() {
        result.add_to(&mut report)?;
    }
    Ok(report)
}

fn create_settings(request: &RunRequest) -> Result<Settings> {
    // f64를 그대로 적으면 1e-5처럼 나와 읽지 못한다.
    let parse_percent = |percent: f64| parse_cost(&format!("{percent:.6}"));
    let trace = match &request.trace {
        Some(trace) => Some(create_trace(trace, &request.codes)?),
        None => None,
    };
    Ok(Settings {
        cash: Some(parse_cash(&request.cash.to_string())?),
        costs: Costs {
            fee_pct: parse_percent(request.fee_pct)?,
            tax_pct: parse_percent(request.tax_pct)?,
        },
        trade_from: None,
        trace,
    })
}

fn create_trace(trace: &Trace, codes: &[String]) -> Result<TraceRequest> {
    if !codes.contains(&trace.code) {
        return Err("trace: codes에 있는 종목이어야 합니다.".into());
    }
    let (from, to) = (parse_time(&trace.from)?, parse_time(&trace.to)?);
    if from > to {
        return Err("trace: to는 from과 같거나 뒤여야 합니다.".into());
    }
    Ok(TraceRequest {
        stock_code: trace.code.clone(),
        close_times: from..=to,
    })
}

/// 시세 서버가 VM에 넣는 표와 같은 표를 만든다(`market_data/strategy.py`).
fn create_table(request: &RunRequest) -> Result<String> {
    let turns = read_turns(&request.codes)?;
    let mut targets = Vec::new();
    let mut leader_candles = Vec::new();
    for candle in &request.candles {
        let close_time = parse_time(&candle.bar_close_time)?;
        if let Some(turn) = turns.get(candle.code.as_str()) {
            targets.push((close_time, *turn, candle));
        }
        if request.leader.as_ref() == Some(&candle.code) {
            leader_candles.push((close_time, candle));
        }
    }
    check_every_stock_has_bars(&request.codes, &targets)?;
    targets.sort_by_key(|(close_time, turn, _)| (*close_time, *turn));
    leader_candles.sort_by_key(|(close_time, _)| *close_time);
    let relations = request.relations.as_ref().map(|relations| {
        let mut sorted = relations.iter().collect::<Vec<_>>();
        sorted.sort_by_key(|relation| relation.known_at);
        sorted
    });

    let mut table = String::from(BAR_COLUMNS);
    if request.leader.is_some() {
        table.push_str(LEADER_COLUMNS);
    }
    if relations.is_some() {
        table.push_str(RELATION_COLUMNS);
    }
    for (close_time, _, candle) in targets {
        write_candle(&mut table, candle, close_time)?;
        if let Some(leader) = &request.leader {
            // 거래가 없던 분에는 봉이 없으므로, 그때까지 끝난 마지막 봉을 쓴다.
            let latest = find_latest(&leader_candles, |(time, _)| *time <= close_time);
            write_cell(&mut table, Some(leader));
            write_cell(&mut table, latest.map(|(_, candle)| &candle.close));
            write_cell(
                &mut table,
                latest.and_then(|(_, candle)| candle.prev_close.as_ref()),
            );
        }
        if let Some(relations) = &relations {
            let known = find_latest(relations, |relation| relation.known_at <= close_time);
            let suppliers = known.and_then(|relation| relation.suppliers.as_ref());
            let customers = known.and_then(|relation| relation.customers.as_ref());
            for stocks in [suppliers, customers] {
                write_cell(&mut table, Some(json!(stocks)));
            }
        }
    }
    Ok(table)
}

fn read_turns(codes: &[String]) -> Result<HashMap<&str, usize>> {
    let turns = codes
        .iter()
        .enumerate()
        .map(|(turn, code)| (code.as_str(), turn))
        .collect::<HashMap<_, _>>();
    if turns.len() < codes.len() {
        return Err("codes: 같은 종목이 두 번 들어 있습니다.".into());
    }
    Ok(turns)
}

/// 봉이 없는 종목을 그냥 두면 살 때가 없었던 것처럼 보인다.
fn check_every_stock_has_bars(codes: &[String], targets: &[(i64, usize, &Candle)]) -> Result<()> {
    let traded = targets
        .iter()
        .map(|(_, _, candle)| candle.code.as_str())
        .collect::<HashSet<_>>();
    let missing = codes
        .iter()
        .map(String::as_str)
        .filter(|code| !traded.contains(code))
        .collect::<Vec<_>>();
    if missing.is_empty() && !codes.is_empty() {
        return Ok(());
    }
    Err(format!(
        "이 기간에는 봉이 없는 종목입니다: {}",
        missing.join(", ")
    ))
}

/// 시간순으로 놓인 것 가운데 `is_known`이 참인 마지막 것.
fn find_latest<T>(sorted: &[T], is_known: impl Fn(&T) -> bool) -> Option<&T> {
    let count = sorted.partition_point(is_known);
    count.checked_sub(1).map(|index| &sorted[index])
}

fn write_candle(table: &mut String, candle: &Candle, close_time: i64) -> Result<()> {
    table.push('\n');
    table.push_str(&parse_time(&candle.time)?.to_string());
    write_cell(table, Some(close_time));
    for value in [
        &candle.open,
        &candle.high,
        &candle.low,
        &candle.close,
        &candle.volume,
        &candle.traded_value,
    ] {
        write_cell(table, Some(value));
    }
    write_cell(table, candle.prev_close.as_ref());
    write_cell(table, Some(&candle.code));
    Ok(())
}

/// 모르는 값은 빈 칸으로 둔다.
fn write_cell(table: &mut String, value: Option<impl Display>) {
    table.push('\t');
    if let Some(value) = value {
        table.push_str(&value.to_string());
    }
}

fn parse_time(text: &str) -> Result<i64> {
    DateTime::parse_from_rfc3339(text)
        .map(|time| time.timestamp())
        .map_err(|_| format!("시각은 2026-12-24T09:01:00+09:00처럼 적어야 합니다: {text}"))
}
