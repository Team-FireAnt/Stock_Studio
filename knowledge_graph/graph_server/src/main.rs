//! 저장된 관계를 메모리에 올리고, 물어본 종목의 답을 화면에 보여 준다.
//!
//! - `graph-server 종목코드 [Unix 초]`: 종목 하나. 시각이 없으면 지금이다.
//! - `graph-server --all Unix초...`: 모든 종목. 파이썬의 답과 비교할 때 쓴다.
//!
//! 다른 프로그램이 묻는 통신은 아직 없다.

use std::io::{self, BufWriter, Write};
use std::process::ExitCode;
use std::time::{Instant, SystemTime, UNIX_EPOCH};

use graph_server::graph::Graph;
use graph_server::store::load_graph;

const DATABASE_VARIABLE: &str = "GRAPH_DATABASE_URL";

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("error: {error}");
            ExitCode::FAILURE
        }
    }
}

fn run() -> Result<(), String> {
    let mut arguments = std::env::args().skip(1);
    let stock = arguments
        .next()
        .ok_or("expected a stock code or --all but got nothing")?;
    let moments = arguments
        .map(|text| parse_time(&text))
        .collect::<Result<Vec<_>, _>>()?;
    let url = std::env::var(DATABASE_VARIABLE)
        .map_err(|_| format!("expected {DATABASE_VARIABLE} but it is not set"))?;
    let started = Instant::now();
    let graph = load_graph(&url)?;
    if stock == "--all" {
        return print_all(&graph, &moments).map_err(|error| error.to_string());
    }
    println!(
        "관계 {}줄, 종목 {}개를 메모리에 올림 ({}ms)",
        graph.count_relations(),
        graph.count_stocks(),
        started.elapsed().as_millis()
    );
    let at = moments.first().copied().unwrap_or_else(get_current_time);
    println!("공급사: {}", describe(graph.find_suppliers(&stock, at)));
    println!("고객사: {}", describe(graph.find_customers(&stock, at)));
    Ok(())
}

fn parse_time(text: &str) -> Result<i64, String> {
    text.parse()
        .map_err(|_| format!("expected Unix seconds but got {text:?}"))
}

fn get_current_time() -> i64 {
    let elapsed = SystemTime::now().duration_since(UNIX_EPOCH);
    elapsed.map_or(0, |time| time.as_secs() as i64)
}

fn describe(answer: Option<Vec<&str>>) -> String {
    match answer {
        None => "모름".into(),
        Some(companies) => format!("{}곳 {}", companies.len(), companies.join(",")),
    }
}

fn print_all(graph: &Graph, moments: &[i64]) -> io::Result<()> {
    let mut output = BufWriter::new(io::stdout().lock());
    let join = |answer: Option<Vec<&str>>| answer.map_or("null".into(), |found| found.join(","));
    for &at in moments {
        for stock in graph.list_stocks() {
            let suppliers = join(graph.find_suppliers(stock, at));
            let customers = join(graph.find_customers(stock, at));
            writeln!(output, "{at}\t{stock}\t{suppliers}\t{customers}")?;
        }
    }
    output.flush()
}
