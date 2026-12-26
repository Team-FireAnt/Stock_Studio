use std::collections::HashSet;
use std::env;
use std::fmt::{self, Display, Formatter};
use std::fs::{self, File};
use std::io::{BufRead, BufReader};
use std::path::Path;
use std::process::ExitCode;

use alchemy_vm::compiler::{self, Diagnostic};
use alchemy_vm::engine::{Bar, Engine, SCALE};
use alchemy_vm::event::Event;
use alchemy_vm::module::{Module, Node, Output, Result, Value};
use alchemy_vm::report::Report;

fn fixed(text: &str) -> Result<i64> {
    let unsigned = text.strip_prefix('-').unwrap_or(text);
    let (whole, fraction) = unsigned.split_once('.').unwrap_or((unsigned, ""));
    let parse_error = || format!("올바르지 않은 수치: {text}");
    if whole.is_empty()
        || fraction.len() > 6
        || !whole
            .bytes()
            .chain(fraction.bytes())
            .all(|b| b.is_ascii_digit())
        || (unsigned.ends_with('.'))
    {
        return Err(parse_error());
    }
    let whole: i64 = whole.parse().map_err(|_| parse_error())?;
    let fraction_value = if fraction.is_empty() {
        0
    } else {
        fraction.parse::<i128>().map_err(|_| parse_error())?
            * 10_i128.pow(6 - fraction.len() as u32)
    };
    let magnitude = i128::from(whole) * SCALE + fraction_value;
    i64::try_from(if text.starts_with('-') {
        -magnitude
    } else {
        magnitude
    })
    .map_err(|_| parse_error())
}

fn required_fields(module: &Module) -> HashSet<&str> {
    let mut names = HashSet::from(["bar_close_time"]);
    for node in &module.nodes {
        if let Node::Field(name) = node {
            match name.as_str() {
                "position.shares" | "position.avg_entry_price" => {}
                "position.return_pct" => {
                    names.insert("close");
                }
                "change_from_prev_close_pct" => {
                    names.extend(["close", "prev_day_close"]);
                }
                _ => {
                    names.insert(name);
                }
            }
        }
    }
    if module
        .outputs
        .iter()
        .any(|output| matches!(output, Output::Order(..)))
    {
        names.extend(["open", "close"]);
    }
    names
}

fn value(name: &str, input: &str) -> Result<Value> {
    if input.is_empty() {
        return Ok(Value::Missing);
    }
    if matches!(
        name,
        "stock.ticker" | "stock.exchange" | "market.name" | "market.sidecar.direction"
    ) {
        return Ok(Value::Text(input.into()));
    }
    if name.starts_with("stock.vi.") || name.starts_with("market.sidecar.") {
        return input
            .parse::<bool>()
            .map(Value::Bool)
            .map_err(|_| format!("{name}에는 true 또는 false가 필요합니다: {input}"));
    }
    if name == "bar_open_time" || name == "bar_close_time" {
        return input
            .parse::<i64>()
            .map(Value::Number)
            .map_err(|_| format!("잘못된 Unix 초: {input}"));
    }
    let value = fixed(input)?;
    if value < 0 || (matches!(name, "volume" | "day_volume") && i128::from(value) % SCALE != 0) {
        return Err(format!("{name}에 유효하지 않은 입력: {input}"));
    }
    if matches!(name, "open" | "close" | "high" | "low") && value == 0 {
        return Err(format!("{name}에는 양의 가격이 필요합니다."));
    }
    Ok(Value::Number(value))
}

enum Failure {
    Compile(Diagnostic),
    Run(String),
}

impl Failure {
    fn into_report(self) -> Report {
        match self {
            Failure::Compile(error) => Report::from_compile_error(error),
            Failure::Run(message) => Report::from_run_error(message),
        }
    }
}

impl Display for Failure {
    fn fmt(&self, output: &mut Formatter<'_>) -> fmt::Result {
        match self {
            Failure::Compile(error) => write!(output, "{error}"),
            Failure::Run(message) => write!(output, "{message}"),
        }
    }
}

fn load_strategy(path: &Path) -> std::result::Result<Module, Failure> {
    let text = fs::read_to_string(path).map_err(|e| Failure::Run(e.to_string()))?;
    if path
        .extension()
        .is_some_and(|ext| ext.eq_ignore_ascii_case("alc"))
    {
        compiler::compile(&text).map_err(Failure::Compile)
    } else {
        Module::load(&text).map_err(Failure::Run)
    }
}

/// `report`가 있으면 결과를 거기에 모으고, 없으면 탭 출력으로 바로 내보낸다.
fn run(
    strategy: &Path,
    input: &Path,
    report: Option<&mut Report>,
) -> std::result::Result<(), Failure> {
    let module = load_strategy(strategy)?;
    replay(&module, input, report).map_err(Failure::Run)
}

fn replay(module: &Module, input: &Path, mut report: Option<&mut Report>) -> Result<()> {
    let reader = BufReader::new(File::open(input).map_err(|e| e.to_string())?);
    let mut lines = reader.lines();
    let header = lines
        .next()
        .ok_or("입력 헤더가 없습니다.")?
        .map_err(|e| e.to_string())?;
    let columns = header
        .trim_start_matches('\u{feff}')
        .split('\t')
        .collect::<Vec<_>>();
    let unique = columns.iter().copied().collect::<HashSet<_>>();
    if unique.len() != columns.len() || unique.contains("") {
        return Err("중복되거나 비어 있는 입력 열 이름이 있습니다.".into());
    }
    let required = required_fields(module);
    let mut missing = required.difference(&unique).copied().collect::<Vec<_>>();
    missing.sort_unstable();
    if !missing.is_empty() {
        return Err(format!("필요한 입력 열: {}", missing.join(", ")));
    }
    let mut previous = None;
    let mut stream = None;
    let mut engine = Engine::new(module);
    let mut bar_count = 0;
    for (index, line) in lines.enumerate() {
        let line = line.map_err(|e| e.to_string())?;
        let cells = line.split('\t').collect::<Vec<_>>();
        let row = index + 2;
        if cells.len() != columns.len() {
            return Err(format!("입력 {row}행의 열 개수가 다릅니다."));
        }
        let mut bar = Bar::new();
        for (&name, cell) in columns.iter().zip(cells) {
            if required.contains(name)
                || matches!(
                    name,
                    "bar_open_time" | "stock.ticker" | "stock.exchange" | "market.name"
                )
            {
                bar.insert(
                    name.into(),
                    value(name, cell).map_err(|e| format!("입력 {row}행: {e}"))?,
                );
            }
        }
        let identity =
            ["stock.exchange", "stock.ticker", "market.name"].map(|name| bar.get(name).cloned());
        if stream.as_ref().is_some_and(|first| first != &identity) {
            return Err(format!(
                "입력 {row}행: 한 파일에는 같은 종목·시장의 봉을 사용하세요."
            ));
        }
        stream.get_or_insert(identity);
        let Some(&Value::Number(time)) = bar.get("bar_close_time") else {
            return Err(format!("입력 {row}행: 마감 시각이 필요합니다."));
        };
        if previous.is_some_and(|last| time <= last) {
            return Err(format!(
                "입력 {row}행: 마감 시각은 중복 없이 증가해야 합니다."
            ));
        }
        if let Some(&Value::Number(start)) = bar.get("bar_open_time") {
            if time.checked_sub(start) != Some(i64::from(module.minutes) * 60) {
                return Err(format!("입력 {row}행: 봉 길이가 전략 주기와 다릅니다."));
            }
        }
        previous = Some(time);
        bar_count = index + 1;
        let events = engine
            .step(&bar)
            .map_err(|e| format!("입력 {row}행, 마감 {time}: {e}"))?;
        write_events(report.as_deref_mut(), bar_count, time, events)?;
    }
    if let (Some(time), Some(event)) = (previous, engine.finish()) {
        write_events(report, bar_count, time, vec![event])?;
    }
    Ok(())
}

/// JSON은 끝까지 모아 한 번에 내보내고, 탭 출력은 봉마다 바로 내보낸다.
fn write_events(
    report: Option<&mut Report>,
    bar_number: usize,
    close_time: i64,
    events: Vec<Event>,
) -> Result<()> {
    if let Some(report) = report {
        return report.add_bar(close_time, events);
    }
    for event in events {
        println!("{bar_number}\t{close_time}\t{event}");
    }
    Ok(())
}

/// JSON은 성공해도 실패해도 표준 출력에 한 줄로 낸다. 화면이 에러도 같은 자리에서 읽게 하기 위해서다.
fn print_json(strategy: &Path, input: &Path) -> Result<ExitCode> {
    let mut report = Report::new();
    let result = run(strategy, input, Some(&mut report));
    let exit_code = match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(failure) => {
            report = failure.into_report();
            ExitCode::FAILURE
        }
    };
    println!("{}", report.to_json()?);
    Ok(exit_code)
}

fn print_text(strategy: &Path, input: &Path) -> Result<ExitCode> {
    run(strategy, input, None).map_err(|failure| failure.to_string())?;
    Ok(ExitCode::SUCCESS)
}

fn main() -> ExitCode {
    let arguments = env::args_os().skip(1).collect::<Vec<_>>();
    let result = match arguments.as_slice() {
        [strategy, input] => print_text(Path::new(strategy), Path::new(input)),
        [strategy, input, option] if option == "--json" => {
            print_json(Path::new(strategy), Path::new(input))
        }
        _ => Err("사용법: alchemy-vm <strategy.alc|module.albc> <bars.tsv> [--json]".into()),
    };
    result.unwrap_or_else(|error| {
        eprintln!("{error}");
        ExitCode::FAILURE
    })
}
