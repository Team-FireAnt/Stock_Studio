use std::collections::HashSet;
use std::env;
use std::fs::{self, File};
use std::io::{BufRead, BufReader};
use std::path::Path;

use alchemy_vm::compiler;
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

fn load_strategy(path: &Path) -> Result<Module> {
    let text = fs::read_to_string(path).map_err(|e| e.to_string())?;
    if path
        .extension()
        .is_some_and(|ext| ext.eq_ignore_ascii_case("alc"))
    {
        compiler::compile(&text).map_err(|e| e.to_string())
    } else {
        Module::load(&text)
    }
}

fn run() -> Result<()> {
    let args = env::args_os().skip(1).collect::<Vec<_>>();
    let (strategy, input, mut report) = match args.as_slice() {
        [strategy, input] => (strategy, input, None),
        [strategy, input, option] if option == "--json" => (strategy, input, Some(Report::new())),
        _ => {
            return Err("사용법: alchemy-vm <strategy.alc|module.albc> <bars.tsv> [--json]".into())
        }
    };
    let module = load_strategy(Path::new(strategy))?;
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
    let required = required_fields(&module);
    let mut missing = required.difference(&unique).copied().collect::<Vec<_>>();
    missing.sort_unstable();
    if !missing.is_empty() {
        return Err(format!("필요한 입력 열: {}", missing.join(", ")));
    }
    let mut previous = None;
    let mut stream = None;
    let mut engine = Engine::new(&module);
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
        write_events(report.as_mut(), bar_count, time, events)?;
    }
    if let (Some(time), Some(event)) = (previous, engine.finish()) {
        write_events(report.as_mut(), bar_count, time, vec![event])?;
    }
    if let Some(report) = report {
        println!("{}", report.to_json()?);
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

fn main() {
    if let Err(error) = run() {
        eprintln!("{error}");
        std::process::exit(1);
    }
}
