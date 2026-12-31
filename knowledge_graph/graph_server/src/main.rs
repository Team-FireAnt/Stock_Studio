//! 저장된 관계를 메모리에 올리고 질문에 답한다.
//!
//! - `graph-server --serve 주소:포트`: 켜 두고 다른 프로그램의 질문에 답한다.
//! - `graph-server 종목코드 [Unix 초]`: 종목 하나. 시각이 없으면 지금이다.
//! - `graph-server --all Unix초...`: 모든 종목. 파이썬의 답과 비교할 때 쓴다.

use std::io::{self, BufWriter, Write};
use std::net::TcpListener;
use std::process::ExitCode;
use std::sync::Arc;
use std::thread;
use std::time::{SystemTime, UNIX_EPOCH};

use graph_server::graph::Graph;
use graph_server::live_graph::LiveGraph;
use graph_server::server::serve;
use graph_server::store::load_graph;
use graph_server::watcher::Watcher;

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
    let first = arguments
        .next()
        .ok_or("expected --serve, --all or a stock code but got nothing")?;
    let others: Vec<String> = arguments.collect();
    if first == "--serve" {
        return run_server(&others);
    }
    let moments = others
        .iter()
        .map(|text| parse_time(text))
        .collect::<Result<Vec<_>, _>>()?;
    let graph = load_graph(&read_database_url()?)?;
    if first == "--all" {
        return print_all(&graph, &moments).map_err(|error| error.to_string());
    }
    let at = moments.first().copied().unwrap_or_else(get_current_time);
    println!("공급사: {}", describe(graph.find_suppliers(&first, at)));
    println!("고객사: {}", describe(graph.find_customers(&first, at)));
    Ok(())
}

fn run_server(arguments: &[String]) -> Result<(), String> {
    let [address] = arguments else {
        return Err("expected --serve <address:port>".into());
    };
    let (watcher, graph) = Watcher::start(&read_database_url()?)?;
    let graph = Arc::new(LiveGraph::new(graph));
    let watched = Arc::clone(&graph);
    thread::spawn(move || watcher.run(&watched));
    let listener = TcpListener::bind(address).map_err(|error| format!("{address}: {error}"))?;
    eprintln!("{address}에서 질문을 기다림");
    serve(listener, graph);
    Ok(())
}

fn read_database_url() -> Result<String, String> {
    std::env::var(DATABASE_VARIABLE)
        .map_err(|_| format!("expected {DATABASE_VARIABLE} but it is not set"))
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
