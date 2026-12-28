//! 전략 하나를 시세 파일로 끝까지 실행하고 결과를 탭 출력이나 JSON으로 낸다.

use std::collections::HashSet;
use std::env;
use std::ffi::OsString;
use std::fmt::{self, Display, Formatter};
use std::fs::{self, File};
use std::io::{BufRead, BufReader, Lines};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use alchemy_vm::compiler::{self, Diagnostic};
use alchemy_vm::engine::{Bar, Engine, SCALE};
use alchemy_vm::event::Event;
use alchemy_vm::halts::Halts;
use alchemy_vm::module::{Module, Node, Output, Result, Value};
use alchemy_vm::report::Report;

const USAGE: &str =
    "사용법: alchemy-vm <strategy.alc|module.albc> <bars.tsv> [--halts <halts.tsv>] [--json]";
/// 거래가 정지돼 체결되지 않은 주문의 이유.
const HALTED: &str = "halted";
const FRACTION_DIGITS: usize = 6;
const IDENTITY_FIELDS: [&str; 3] = ["stock.exchange", "stock.ticker", "market.name"];

fn main() -> ExitCode {
    let result = Arguments::parse(env::args_os().skip(1)).and_then(|arguments| {
        if arguments.is_json {
            print_json(&arguments)
        } else {
            print_text(&arguments)
        }
    });
    result.unwrap_or_else(|error| {
        eprintln!("{error}");
        ExitCode::FAILURE
    })
}

struct Arguments {
    strategy: PathBuf,
    bars: PathBuf,
    halts: Option<PathBuf>,
    is_json: bool,
}

impl Arguments {
    fn parse(mut inputs: impl Iterator<Item = OsString>) -> Result<Self> {
        let (Some(strategy), Some(bars)) = (inputs.next(), inputs.next()) else {
            return Err(USAGE.into());
        };
        let mut arguments = Self {
            strategy: strategy.into(),
            bars: bars.into(),
            halts: None,
            is_json: false,
        };
        while let Some(option) = inputs.next() {
            match option.to_str() {
                Some("--json") => arguments.is_json = true,
                Some("--halts") => {
                    arguments.halts = Some(inputs.next().ok_or(USAGE)?.into());
                }
                _ => return Err(USAGE.into()),
            }
        }
        Ok(arguments)
    }
}

fn print_text(arguments: &Arguments) -> Result<ExitCode> {
    run(arguments, None).map_err(|failure| failure.to_string())?;
    Ok(ExitCode::SUCCESS)
}

/// JSON은 성공해도 실패해도 표준 출력에 한 줄로 낸다. 화면이 에러도 같은 자리에서 읽게 하기 위해서다.
fn print_json(arguments: &Arguments) -> Result<ExitCode> {
    let mut report = Report::new();
    let result = run(arguments, Some(&mut report));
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

/// `report`가 있으면 결과를 거기에 모으고, 없으면 탭 출력으로 바로 내보낸다.
fn run(arguments: &Arguments, report: Option<&mut Report>) -> std::result::Result<(), Failure> {
    let module = load_strategy(&arguments.strategy)?;
    replay(&module, arguments, report).map_err(Failure::Run)
}

fn load_strategy(path: &Path) -> std::result::Result<Module, Failure> {
    let text = fs::read_to_string(path).map_err(|error| Failure::Run(error.to_string()))?;
    if path
        .extension()
        .is_some_and(|extension| extension.eq_ignore_ascii_case("alc"))
    {
        compiler::compile(&text).map_err(Failure::Compile)
    } else {
        Module::load(&text).map_err(Failure::Run)
    }
}

fn replay(module: &Module, arguments: &Arguments, mut report: Option<&mut Report>) -> Result<()> {
    let mut bars = BarReader::open(&arguments.bars, module)?;
    let halts = load_halts(arguments.halts.as_deref(), &bars)?;
    let mut engine = Engine::new(module);
    let mut last_bar = None;
    while let Some(InputBar { row, time, bar }) = bars.read_next()? {
        if arguments.halts.is_some() {
            check_stock_code(&bars)?;
        }
        let bar_number = row - 1;
        let mut events = Vec::new();
        if let Some((_, ordered_at)) = last_bar {
            let next_open = Some(time - bars.bar_seconds);
            if is_halted(&halts, &bars, ordered_at, next_open) {
                events.extend(engine.cancel_order(HALTED));
            }
        }
        let bar_events = engine
            .step(&bar)
            .map_err(|error| format!("입력 {row}행, 마감 {time}: {error}"))?;
        events.extend(bar_events);
        write_events(report.as_deref_mut(), bar_number, time, events)?;
        last_bar = Some((bar_number, time));
    }
    if let Some(report) = report.as_deref_mut() {
        report.set_market(bars.stock_code(), module.minutes);
    }
    let Some((bar_number, time)) = last_bar else {
        return Ok(());
    };
    let unfilled = if is_halted(&halts, &bars, time, None) {
        engine.cancel_order(HALTED)
    } else {
        engine.finish()
    };
    match unfilled {
        Some(event) => write_events(report, bar_number, time, vec![event]),
        None => Ok(()),
    }
}

fn load_halts(path: Option<&Path>, bars: &BarReader) -> Result<Halts> {
    let Some(path) = path else {
        return Ok(Halts::default());
    };
    if !bars.columns.iter().any(|column| column == "stock.ticker") {
        return Err("거래정지를 확인하려면 시세 파일에 stock.ticker 열이 필요합니다.".into());
    }
    Halts::parse(&fs::read_to_string(path).map_err(|error| error.to_string())?)
}

/// 종목 코드를 모르면 정지 기록을 찾을 수 없다. 그대로 두면 정지가 없던 것처럼 체결된다.
fn check_stock_code(bars: &BarReader) -> Result<()> {
    let has_code = bars
        .stock_code()
        .is_some_and(|code| !code.trim().is_empty());
    if has_code {
        return Ok(());
    }
    Err(format!(
        "입력 {}행: stock.ticker가 비어 있어 거래정지를 확인할 수 없습니다.",
        bars.row
    ))
}

fn is_halted(halts: &Halts, bars: &BarReader, ordered_at: i64, next_open: Option<i64>) -> bool {
    bars.stock_code().is_some_and(|stock_code| {
        halts.has_blocked_order(&stock_code, ordered_at, bars.bar_seconds, next_open)
    })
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

struct InputBar {
    /// 시세 파일의 줄 번호. 첫 줄은 열 이름이라 첫 봉이 2다.
    row: usize,
    time: i64,
    bar: Bar,
}

/// 시세 파일을 한 봉씩 읽으면서 순서와 종목이 맞는지 확인한다.
struct BarReader<'a> {
    lines: Lines<BufReader<File>>,
    columns: Vec<String>,
    required: HashSet<&'a str>,
    bar_seconds: i64,
    row: usize,
    identity: Option<[Option<Value>; 3]>,
    previous_time: Option<i64>,
}

impl<'a> BarReader<'a> {
    fn open(path: &Path, module: &'a Module) -> Result<Self> {
        let file = File::open(path).map_err(|error| error.to_string())?;
        let mut lines = BufReader::new(file).lines();
        let header = lines
            .next()
            .ok_or("입력 헤더가 없습니다.")?
            .map_err(|error| error.to_string())?;
        let columns = parse_columns(&header)?;
        let required = find_required_fields(module);
        check_required_columns(&columns, &required)?;
        Ok(Self {
            lines,
            columns,
            required,
            bar_seconds: i64::from(module.minutes) * 60,
            row: 1,
            identity: None,
            previous_time: None,
        })
    }

    fn stock_code(&self) -> Option<String> {
        let [_, ticker, _] = self.identity.as_ref()?;
        match ticker {
            Some(Value::Text(code)) => Some(code.clone()),
            _ => None,
        }
    }

    fn read_next(&mut self) -> Result<Option<InputBar>> {
        let Some(line) = self.lines.next() else {
            return Ok(None);
        };
        self.row += 1;
        let row = self.row;
        let bar = self.parse_bar(&line.map_err(|error| error.to_string())?)?;
        self.check_identity(&bar)?;
        let time = self.check_time(&bar)?;
        Ok(Some(InputBar { row, time, bar }))
    }

    fn parse_bar(&self, line: &str) -> Result<Bar> {
        let row = self.row;
        let cells = line.split('\t').collect::<Vec<_>>();
        if cells.len() != self.columns.len() {
            return Err(format!("입력 {row}행의 열 개수가 다릅니다."));
        }
        let mut bar = Bar::new();
        for (name, cell) in self.columns.iter().zip(cells) {
            if self.is_used(name) {
                let value =
                    parse_value(name, cell).map_err(|error| format!("입력 {row}행: {error}"))?;
                bar.insert(name.clone(), value);
            }
        }
        Ok(bar)
    }

    /// 전략이 쓰지 않아도 봉을 확인하는 데 필요한 열은 읽는다.
    fn is_used(&self, name: &str) -> bool {
        self.required.contains(name) || name == "bar_open_time" || IDENTITY_FIELDS.contains(&name)
    }

    fn check_identity(&mut self, bar: &Bar) -> Result<()> {
        let identity = IDENTITY_FIELDS.map(|name| bar.get(name).cloned());
        if *self.identity.get_or_insert_with(|| identity.clone()) != identity {
            return Err(format!(
                "입력 {}행: 한 파일에는 같은 종목·시장의 봉을 사용하세요.",
                self.row
            ));
        }
        Ok(())
    }

    fn check_time(&mut self, bar: &Bar) -> Result<i64> {
        let row = self.row;
        let Some(&Value::Number(time)) = bar.get("bar_close_time") else {
            return Err(format!("입력 {row}행: 마감 시각이 필요합니다."));
        };
        if self.previous_time.is_some_and(|previous| time <= previous) {
            return Err(format!(
                "입력 {row}행: 마감 시각은 중복 없이 증가해야 합니다."
            ));
        }
        if let Some(&Value::Number(open_time)) = bar.get("bar_open_time") {
            if time.checked_sub(open_time) != Some(self.bar_seconds) {
                return Err(format!("입력 {row}행: 봉 길이가 전략 주기와 다릅니다."));
            }
        }
        self.previous_time = Some(time);
        Ok(time)
    }
}

fn parse_columns(header: &str) -> Result<Vec<String>> {
    let columns = header
        .trim_start_matches('\u{feff}')
        .split('\t')
        .map(String::from)
        .collect::<Vec<_>>();
    let unique = columns.iter().collect::<HashSet<_>>();
    if unique.len() != columns.len() || columns.iter().any(String::is_empty) {
        return Err("중복되거나 비어 있는 입력 열 이름이 있습니다.".into());
    }
    Ok(columns)
}

fn find_required_fields(module: &Module) -> HashSet<&str> {
    let mut names = HashSet::from(["bar_close_time"]);
    for node in &module.nodes {
        if let Node::Field(name) = node {
            names.extend(find_source_columns(name));
        }
    }
    let has_order = module
        .outputs
        .iter()
        .any(|output| matches!(output, Output::Order(..) | Output::SellExpr { .. }));
    if has_order {
        names.extend(["open", "close"]);
    }
    names
}

/// 전략이 쓰는 이름을 계산하는 데 필요한 시세 열. 보유 정보는 VM이 알고 있어 열이 없다.
fn find_source_columns(name: &str) -> Vec<&str> {
    match name {
        "position.shares" | "position.avg_entry_price" => vec![],
        "position.return_pct" => vec!["close"],
        "change_from_prev_close_pct" => vec!["close", "prev_day_close"],
        _ => vec![name],
    }
}

fn check_required_columns(columns: &[String], required: &HashSet<&str>) -> Result<()> {
    let mut missing = required
        .iter()
        .copied()
        .filter(|name| !columns.iter().any(|column| column == name))
        .collect::<Vec<_>>();
    if missing.is_empty() {
        return Ok(());
    }
    missing.sort_unstable();
    Err(format!("필요한 입력 열: {}", missing.join(", ")))
}

fn parse_value(name: &str, input: &str) -> Result<Value> {
    if input.is_empty() {
        return Ok(Value::Missing);
    }
    if IDENTITY_FIELDS.contains(&name) || name == "market.sidecar.direction" {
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
    parse_market_number(name, input).map(Value::Number)
}

fn parse_market_number(name: &str, input: &str) -> Result<i64> {
    let number = parse_scaled(input)?;
    let is_count = matches!(name, "volume" | "day_volume");
    let has_fraction = i128::from(number) % SCALE != 0;
    if number < 0 || (is_count && has_fraction) {
        return Err(format!("{name}에 유효하지 않은 입력: {input}"));
    }
    if matches!(name, "open" | "close" | "high" | "low") && number == 0 {
        return Err(format!("{name}에는 양의 가격이 필요합니다."));
    }
    Ok(number)
}

/// 소수를 VM이 쓰는 백만 배 정수로 바꾼다. 부동소수점을 거치면 값이 달라질 수 있다.
fn parse_scaled(text: &str) -> Result<i64> {
    let create_error = || format!("올바르지 않은 수치: {text}");
    let unsigned = text.strip_prefix('-').unwrap_or(text);
    let (whole, fraction) = unsigned.split_once('.').unwrap_or((unsigned, ""));
    let has_only_digits = whole
        .bytes()
        .chain(fraction.bytes())
        .all(|byte| byte.is_ascii_digit());
    if whole.is_empty()
        || fraction.len() > FRACTION_DIGITS
        || unsigned.ends_with('.')
        || !has_only_digits
    {
        return Err(create_error());
    }
    let whole = whole.parse::<i64>().map_err(|_| create_error())?;
    let fraction = format!("{fraction:0<FRACTION_DIGITS$}")
        .parse::<i128>()
        .map_err(|_| create_error())?;
    let magnitude = i128::from(whole) * SCALE + fraction;
    let signed = if text.starts_with('-') {
        -magnitude
    } else {
        magnitude
    };
    i64::try_from(signed).map_err(|_| create_error())
}
