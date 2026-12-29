//! 전략 하나를 시세로 실행하고 결과를 탭 출력이나 JSON으로 낸다. 시세는 파일이나 표준 입력에서 읽는다.

use std::cell::RefCell;
use std::collections::{BTreeMap, HashMap, HashSet};
use std::env;
use std::ffi::OsString;
use std::fmt::{self, Display, Formatter};
use std::fs::{self, File};
use std::io::{self, BufRead, BufReader, BufWriter, Lines, Write};
use std::ops::RangeInclusive;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::rc::Rc;

use alchemy_vm::account::{Account, Costs};
use alchemy_vm::compiler::{self, Diagnostic};
use alchemy_vm::engine::{Bar, Engine, SCALE};
use alchemy_vm::event::Event;
use alchemy_vm::graph::GraphServer;
use alchemy_vm::halts::Halts;
use alchemy_vm::module::{is_stock_set_field, Module, Node, Output, Result, Value};
use alchemy_vm::report::Report;

const USAGE: &str =
    "사용법: alchemy-vm <strategy.alc|module.albc> <bars.tsv> [--halts <halts.tsv>] [--graph <address>] [--json [--no-drawings]] [계좌] [기간]\n        alchemy-vm <strategy.alc|module.albc> --stream [--no-drawings] [--graph <address>] [계좌] [기간]\n        계좌: --cash <won> [--fee <percent>] [--tax <percent>]\n        기간: [--trade-from <unix seconds>] [--trace <code> <from> <to>]";
/// 거래가 정지돼 체결되지 않은 주문의 이유.
const HALTED: &str = "halted";
const FRACTION_DIGITS: usize = 6;
const MAX_COST_PCT: i64 = 100 * SCALE as i64;
const TICKER: &str = "stock.ticker";
const IDENTITY_FIELDS: [&str; 4] = ["stock.exchange", TICKER, "market.name", "leader.ticker"];

fn main() -> ExitCode {
    let arguments = match Arguments::parse(env::args_os().skip(1)) {
        Ok(arguments) => arguments,
        Err(error) => {
            eprintln!("{error}");
            return ExitCode::FAILURE;
        }
    };
    let mut writer = Writer::new(arguments.format, arguments.skips_drawings);
    let result = run(&arguments, &mut writer);
    let exit_code = match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(_) => ExitCode::FAILURE,
    };
    if let Err(error) = writer.close(result) {
        eprintln!("{error}");
        return ExitCode::FAILURE;
    }
    exit_code
}

struct Arguments {
    strategy: PathBuf,
    /// 없으면 표준 입력에서 읽는다.
    bars: Option<PathBuf>,
    halts: Option<PathBuf>,
    /// 그래프 서버 주소. 없으면 관계도 시세의 열에서 읽는다.
    graph: Option<String>,
    /// 처음에 가진 돈. 없으면 돈을 따지지 않고 종목 하나만 돌린다.
    cash: Option<i64>,
    costs: Costs,
    /// 이 시각부터 끝난 봉에서만 주문한다.
    trade_from: Option<i64>,
    trace: Option<TraceRequest>,
    /// 결과에서 선, 표식, 기준선을 뺀다.
    skips_drawings: bool,
    format: Format,
}

/// 조건 값을 봉마다 볼 종목과 봉의 마감 시각.
struct TraceRequest {
    stock_code: String,
    close_times: RangeInclusive<i64>,
}

#[derive(Clone, Copy)]
enum Format {
    Text,
    Json,
    /// 봉을 하나 받을 때마다 JSON 한 줄을 바로 낸다.
    Stream,
}

impl Arguments {
    fn parse(mut inputs: impl Iterator<Item = OsString>) -> Result<Self> {
        let (Some(strategy), Some(bars)) = (inputs.next(), inputs.next()) else {
            return Err(USAGE.into());
        };
        let is_stream = bars == "--stream";
        let mut arguments = Self {
            strategy: strategy.into(),
            bars: (!is_stream).then(|| bars.into()),
            halts: None,
            graph: None,
            cash: None,
            costs: Costs::default(),
            trade_from: None,
            trace: None,
            skips_drawings: false,
            format: if is_stream {
                Format::Stream
            } else {
                Format::Text
            },
        };
        let mut has_costs = false;
        while let Some(option) = inputs.next() {
            match option.to_str() {
                Some("--json") if !is_stream => arguments.format = Format::Json,
                // 정지 파일은 켤 때 한 번만 읽어서 장중에 생긴 정지를 알 수 없다.
                Some("--halts") if !is_stream => {
                    arguments.halts = Some(inputs.next().ok_or(USAGE)?.into());
                }
                Some("--graph") => arguments.graph = Some(read_text(inputs.next())?),
                Some("--cash") => arguments.cash = Some(parse_cash(&read_text(inputs.next())?)?),
                Some("--fee") => {
                    arguments.costs.fee_pct = parse_cost(&read_text(inputs.next())?)?;
                    has_costs = true;
                }
                Some("--tax") => {
                    arguments.costs.tax_pct = parse_cost(&read_text(inputs.next())?)?;
                    has_costs = true;
                }
                Some("--no-drawings") => arguments.skips_drawings = true,
                Some("--trade-from") => {
                    arguments.trade_from = Some(parse_time(&read_text(inputs.next())?)?);
                }
                Some("--trace") => arguments.trace = Some(read_trace(&mut inputs)?),
                _ => return Err(USAGE.into()),
            }
        }
        if arguments.skips_drawings && matches!(arguments.format, Format::Text) {
            return Err("--no-drawings는 --json이나 --stream과 함께 써야 합니다.".into());
        }
        if has_costs && arguments.cash.is_none() {
            return Err("--fee와 --tax는 --cash와 함께 써야 합니다.".into());
        }
        Ok(arguments)
    }

    fn create_account(&self) -> Account {
        match self.cash {
            Some(cash) => Account::new(cash, self.costs),
            None => Account::default(),
        }
    }
}

fn read_text(input: Option<OsString>) -> Result<String> {
    input
        .and_then(|text| text.into_string().ok())
        .ok_or_else(|| USAGE.into())
}

fn read_trace(inputs: &mut impl Iterator<Item = OsString>) -> Result<TraceRequest> {
    let stock_code = read_text(inputs.next())?;
    let from = parse_time(&read_text(inputs.next())?)?;
    let to = parse_time(&read_text(inputs.next())?)?;
    if from > to {
        return Err(format!("--trace의 시작이 끝보다 늦습니다: {from}, {to}"));
    }
    Ok(TraceRequest {
        stock_code,
        close_times: from..=to,
    })
}

fn parse_time(text: &str) -> Result<i64> {
    text.parse()
        .map_err(|_| format!("시각은 Unix 초로 적어야 합니다: {text}"))
}

fn parse_cash(text: &str) -> Result<i64> {
    match parse_scaled(text)? {
        cash if cash > 0 => Ok(cash),
        _ => Err(format!("--cash에는 0보다 큰 금액이 필요합니다: {text}")),
    }
}

fn parse_cost(text: &str) -> Result<i64> {
    match parse_scaled(text)? {
        percent if (0..MAX_COST_PCT).contains(&percent) => Ok(percent),
        _ => Err(format!(
            "수수료와 세금은 0 이상 100 미만의 %여야 합니다: {text}"
        )),
    }
}

/// 결과를 표준 출력에 쓴다. JSON은 실패해도 표준 출력에 낸다. 화면이 에러도 같은 자리에서 읽게 하기 위해서다.
enum Writer {
    Text,
    Json(Report),
    Stream(Report),
}

impl Writer {
    fn new(format: Format, skips_drawings: bool) -> Self {
        let mut report = Report::new();
        if skips_drawings {
            report.skip_drawings();
        }
        match format {
            Format::Text => Self::Text,
            Format::Json => Self::Json(report),
            Format::Stream => Self::Stream(report),
        }
    }

    fn set_interval(&mut self, minutes: u16) {
        if let Self::Json(report) | Self::Stream(report) = self {
            report.set_interval(minutes);
        }
    }

    /// 봉을 받기 전에 전략과 열 이름이 맞았다고 알린다.
    fn write_ready(&mut self) -> Result<()> {
        match self {
            Self::Stream(report) => write_line(&report.take_json()?),
            Self::Text | Self::Json(_) => Ok(()),
        }
    }

    /// 탭 출력은 시험용이라 종목과 평가 금액을 적지 않는다.
    fn write_bar(&mut self, bar: BarResult) -> Result<()> {
        match self {
            Self::Text => {
                for event in bar.events {
                    println!("{}\t{}\t{event}", bar.number, bar.close_time);
                }
                Ok(())
            }
            Self::Json(report) => bar.add_to(report),
            Self::Stream(report) => {
                bar.add_to(report)?;
                write_line(&report.take_json()?)
            }
        }
    }

    fn close(self, result: std::result::Result<(), Failure>) -> Result<()> {
        match (self, result) {
            (Self::Json(report), Ok(())) => write_report(&report),
            (Self::Text | Self::Stream(_), Ok(())) => Ok(()),
            (Self::Text, Err(failure)) => {
                eprintln!("{failure}");
                Ok(())
            }
            (Self::Json(_) | Self::Stream(_), Err(failure)) => {
                write_line(&failure.into_report().to_json()?)
            }
        }
    }
}

struct BarResult {
    number: usize,
    close_time: i64,
    stock: Option<String>,
    /// 한 봉에서 나온 사건 전부여야 한다.
    events: Vec<Event>,
    /// 이 봉까지 넣은 뒤 계좌의 평가 금액. 처음 가진 돈을 정하지 않았으면 없다.
    equity: Option<i128>,
}

impl BarResult {
    fn add_to(self, report: &mut Report) -> Result<()> {
        report.set_stock(self.stock);
        report.add_bar(self.close_time, self.events)?;
        match self.equity {
            Some(value) => report.set_equity(self.close_time, value),
            None => Ok(()),
        }
    }
}

/// 받는 프로그램이 기다리지 않게 바로 내보낸다.
fn write_line(text: &str) -> Result<()> {
    let mut output = io::stdout().lock();
    writeln!(output, "{text}")
        .and_then(|()| output.flush())
        .map_err(|error| error.to_string())
}

fn write_report(report: &Report) -> Result<()> {
    let mut output = BufWriter::new(io::stdout().lock());
    report.write_json(&mut output)?;
    writeln!(output)
        .and_then(|()| output.flush())
        .map_err(|error| error.to_string())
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

fn run(arguments: &Arguments, writer: &mut Writer) -> std::result::Result<(), Failure> {
    let module = load_strategy(&arguments.strategy)?;
    replay(&module, arguments, writer).map_err(Failure::Run)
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

fn replay<'a>(module: &'a Module, arguments: &'a Arguments, writer: &mut Writer) -> Result<()> {
    let mut relations = RelationReader::open(arguments, module)?;
    let input = open_bars(arguments.bars.as_deref())?;
    let mut bars = BarReader::new(input, module, relations.is_some(), arguments.cash.is_some())?;
    let halts = load_halts(arguments.halts.as_deref(), &bars)?;
    writer.set_interval(module.minutes);
    writer.write_ready()?;
    let mut portfolio = Portfolio::new(module, halts, arguments);
    while let Some(mut input) = bars.read_next()? {
        if let Some(relations) = &mut relations {
            relations.fill(&mut input.bar, input.time)?;
        }
        if arguments.halts.is_some() || arguments.cash.is_some() {
            check_stock_code(&input)?;
        }
        writer.write_bar(portfolio.step(input)?)?;
    }
    for result in portfolio.finish() {
        writer.write_bar(result)?;
    }
    Ok(())
}

/// 한 계좌로 여러 종목을 돌린다. 종목마다 지표와 보유 주식은 따로이고 돈만 함께 쓴다.
struct Portfolio<'a> {
    module: &'a Module,
    halts: Halts,
    bar_seconds: i64,
    account: Rc<RefCell<Account>>,
    traders: BTreeMap<Option<String>, Trader<'a>>,
    arguments: &'a Arguments,
}

/// 종목 하나를 맡는다.
struct Trader<'a> {
    engine: Engine<'a>,
    /// 마지막 봉의 번호와 마감 시각.
    last_bar: Option<(usize, i64)>,
}

impl<'a> Portfolio<'a> {
    fn new(module: &'a Module, halts: Halts, arguments: &'a Arguments) -> Self {
        Self {
            module,
            halts,
            bar_seconds: i64::from(module.minutes) * 60,
            account: Rc::new(RefCell::new(arguments.create_account())),
            traders: BTreeMap::new(),
            arguments,
        }
    }

    fn step(&mut self, input: InputBar) -> Result<BarResult> {
        let InputBar { row, time, bar } = input;
        let stock = read_stock_code(&bar);
        if !self.traders.contains_key(&stock) {
            let trader = self.create_trader(stock.as_deref());
            self.traders.insert(stock.clone(), trader);
        }
        let trader = self
            .traders
            .get_mut(&stock)
            .ok_or("종목을 찾지 못했습니다.")?;
        let mut events = Vec::new();
        if let Some((_, ordered_at)) = trader.last_bar {
            let next_open = Some(time - self.bar_seconds);
            if is_halted(&self.halts, &stock, ordered_at, self.bar_seconds, next_open) {
                events.extend(trader.engine.cancel_order(HALTED));
            }
        }
        let bar_events = trader
            .engine
            .step(&bar)
            .map_err(|error| format!("입력 {row}행, 마감 {time}: {error}"))?;
        events.extend(bar_events);
        let number = row - 1;
        trader.last_bar = Some((number, time));
        Ok(BarResult {
            number,
            close_time: time,
            stock,
            events,
            equity: self.calculate_equity(),
        })
    }

    fn create_trader(&self, stock: Option<&str>) -> Trader<'a> {
        let mut engine = Engine::with_account(self.module, Rc::clone(&self.account));
        if let Some(time) = self.arguments.trade_from {
            engine.set_trade_from(time);
        }
        if let Some(trace) = &self.arguments.trace {
            if stock == Some(trace.stock_code.as_str()) {
                engine.set_trace_times(trace.close_times.clone());
            }
        }
        Trader {
            engine,
            last_bar: None,
        }
    }

    /// 다음 봉이 없어 체결되지 못한 주문을 취소한다. 취소할 것이 없으면 비어 있다.
    fn finish(self) -> Vec<BarResult> {
        let mut results = Vec::new();
        for (stock, mut trader) in self.traders {
            let Some((number, close_time)) = trader.last_bar else {
                continue;
            };
            let cancelled = if is_halted(&self.halts, &stock, close_time, self.bar_seconds, None) {
                trader.engine.cancel_order(HALTED)
            } else {
                trader.engine.finish()
            };
            results.extend(cancelled.map(|event| BarResult {
                number,
                close_time,
                stock,
                events: vec![event],
                equity: None,
            }));
        }
        results
    }

    fn calculate_equity(&self) -> Option<i128> {
        let cash = self.account.borrow().cash()?;
        let traders = self.traders.values();
        Some(
            cash + traders
                .map(|trader| trader.engine.market_value())
                .sum::<i128>(),
        )
    }
}

fn open_bars(path: Option<&Path>) -> Result<Box<dyn BufRead>> {
    let Some(path) = path else {
        return Ok(Box::new(BufReader::new(io::stdin())));
    };
    let file = File::open(path).map_err(|error| error.to_string())?;
    Ok(Box::new(BufReader::new(file)))
}

fn load_halts(path: Option<&Path>, bars: &BarReader) -> Result<Halts> {
    let Some(path) = path else {
        return Ok(Halts::default());
    };
    if !bars.columns.iter().any(|column| column == TICKER) {
        return Err("거래정지를 확인하려면 시세 파일에 stock.ticker 열이 필요합니다.".into());
    }
    Halts::parse(&fs::read_to_string(path).map_err(|error| error.to_string())?)
}

/// 종목 코드를 모르면 정지 기록을 찾거나 종목을 나눌 수 없다. 그대로 두면 틀린 결과가 맞는 것처럼 나온다.
fn check_stock_code(input: &InputBar) -> Result<()> {
    if read_stock_code(&input.bar).is_some_and(|code| !code.trim().is_empty()) {
        return Ok(());
    }
    Err(format!(
        "입력 {}행: stock.ticker가 비어 있어 거래정지나 종목별 보유 주식을 확인할 수 없습니다.",
        input.row
    ))
}

fn read_stock_code(bar: &Bar) -> Option<String> {
    match bar.get(TICKER) {
        Some(Value::Text(code)) => Some(code.clone()),
        _ => None,
    }
}

fn is_halted(
    halts: &Halts,
    stock: &Option<String>,
    ordered_at: i64,
    bar_seconds: i64,
    next_open: Option<i64>,
) -> bool {
    stock.as_ref().is_some_and(|stock_code| {
        halts.has_blocked_order(stock_code, ordered_at, bar_seconds, next_open)
    })
}

/// 전략이 쓰는 관계를 봉마다 그래프 서버에 물어 채운다.
struct RelationReader<'a> {
    server: GraphServer,
    fields: Vec<&'a str>,
    /// 실시간에서는 서버가 답하지 않아도 손절해야 하므로, 멈추지 않고 모름으로 둔다.
    is_live: bool,
    is_failing: bool,
}

impl<'a> RelationReader<'a> {
    fn open(arguments: &Arguments, module: &'a Module) -> Result<Option<Self>> {
        let Some(address) = &arguments.graph else {
            return Ok(None);
        };
        let mut fields = find_required_fields(module)
            .into_iter()
            .filter(|name| is_stock_set_field(name))
            .collect::<Vec<_>>();
        fields.sort_unstable();
        Ok(Some(Self {
            server: GraphServer::new(address)?,
            fields,
            is_live: arguments.bars.is_none(),
            is_failing: false,
        }))
    }

    fn fill(&mut self, bar: &mut Bar, time: i64) -> Result<()> {
        // 기준 종목을 모르면 물을 수 없다. 넣지 않은 값은 값없음으로 읽힌다.
        let Some(Value::Text(leader)) = bar.get("leader.ticker").cloned() else {
            return Ok(());
        };
        for field in self.fields.clone() {
            let stocks = self.find_stocks(field, &leader, time)?;
            bar.insert(field.into(), stocks);
        }
        Ok(())
    }

    fn find_stocks(&mut self, field: &str, leader: &str, time: i64) -> Result<Value> {
        match self.server.find_stocks(field, leader, time) {
            Ok(stocks) => {
                self.is_failing = false;
                Ok(stocks)
            }
            // 지난 시세에서 모름으로 넘어가면 안 산 이유가 전략인지 서버인지 알 수 없다.
            Err(error) if !self.is_live => Err(error),
            Err(error) => {
                self.report_failure(&error);
                Ok(Value::Missing)
            }
        }
    }

    /// 봉마다 같은 말을 되풀이하지 않게, 답이 끊긴 순간에만 알린다.
    fn report_failure(&mut self, error: &str) {
        if !self.is_failing {
            eprintln!("{error} 답이 올 때까지 관계를 모르는 것으로 봅니다.");
        }
        self.is_failing = true;
    }
}

struct InputBar {
    /// 시세 파일의 줄 번호. 첫 줄은 열 이름이라 첫 봉이 2다.
    row: usize,
    time: i64,
    bar: Bar,
}

/// 시세 파일을 한 봉씩 읽으면서 순서와 종목이 맞는지 확인한다.
struct BarReader<'a> {
    lines: Lines<Box<dyn BufRead>>,
    columns: Vec<String>,
    required: HashSet<&'a str>,
    bar_seconds: i64,
    row: usize,
    /// 여러 종목의 봉을 시간순으로 섞어 받는지.
    allows_many_stocks: bool,
    identity: Option<[Option<Value>; IDENTITY_FIELDS.len()]>,
    /// 종목마다 마지막으로 읽은 마감 시각.
    previous_times: HashMap<Option<String>, i64>,
    latest_time: Option<i64>,
}

impl<'a> BarReader<'a> {
    /// `asks_graph`면 관계는 그래프 서버가 채우므로 시세의 열에서 읽지 않는다.
    fn new(
        input: Box<dyn BufRead>,
        module: &'a Module,
        asks_graph: bool,
        allows_many_stocks: bool,
    ) -> Result<Self> {
        let mut lines = input.lines();
        let header = lines
            .next()
            .ok_or("입력 헤더가 없습니다.")?
            .map_err(|error| error.to_string())?;
        let columns = parse_columns(&header)?;
        let mut required = find_required_fields(module);
        if asks_graph {
            replace_relation_fields(&columns, &mut required)?;
        }
        if allows_many_stocks {
            required.insert(TICKER);
        }
        check_required_columns(&columns, &required)?;
        Ok(Self {
            lines,
            columns,
            required,
            bar_seconds: i64::from(module.minutes) * 60,
            row: 1,
            allows_many_stocks,
            identity: None,
            previous_times: HashMap::new(),
            latest_time: None,
        })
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
        let identity = IDENTITY_FIELDS.map(|name| {
            let can_change = self.allows_many_stocks && name == TICKER;
            bar.get(name).filter(|_| !can_change).cloned()
        });
        if *self.identity.get_or_insert_with(|| identity.clone()) != identity {
            return Err(format!(
                "입력 {}행: 한 파일에는 같은 {}의 봉을 사용하세요.",
                self.row,
                if self.allows_many_stocks {
                    "시장·기준 종목"
                } else {
                    "종목·시장"
                }
            ));
        }
        Ok(())
    }

    fn check_time(&mut self, bar: &Bar) -> Result<i64> {
        let row = self.row;
        let Some(&Value::Number(time)) = bar.get("bar_close_time") else {
            return Err(format!("입력 {row}행: 마감 시각이 필요합니다."));
        };
        let previous = self.previous_times.insert(read_stock_code(bar), time);
        if previous.is_some_and(|previous| time <= previous) {
            return Err(format!(
                "입력 {row}행: 마감 시각은 중복 없이 증가해야 합니다."
            ));
        }
        // 뒤의 봉에서 번 돈으로 앞의 봉에서 사면 안 된다.
        if self.latest_time.is_some_and(|latest| time < latest) {
            return Err(format!(
                "입력 {row}행: 여러 종목의 봉은 마감 시각 순서로 섞어 넣어야 합니다."
            ));
        }
        if let Some(&Value::Number(open_time)) = bar.get("bar_open_time") {
            if time.checked_sub(open_time) != Some(self.bar_seconds) {
                return Err(format!("입력 {row}행: 봉 길이가 전략 주기와 다릅니다."));
            }
        }
        self.latest_time = Some(time);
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

/// 관계 열 대신, 서버에 물을 때 필요한 기준 종목 코드를 요구한다.
fn replace_relation_fields(columns: &[String], required: &mut HashSet<&str>) -> Result<()> {
    if let Some(column) = columns.iter().find(|column| is_stock_set_field(column)) {
        return Err(format!(
            "{column} 열과 --graph 중 하나만 쓰세요. 어느 쪽 관계를 쓸지 알 수 없습니다."
        ));
    }
    let field_count = required.len();
    required.retain(|name| !is_stock_set_field(name));
    if required.len() < field_count {
        required.insert("leader.ticker");
    }
    Ok(())
}

/// 전략이 쓰는 이름을 계산하는 데 필요한 시세 열. 보유 정보는 VM이 알고 있어 열이 없다.
fn find_source_columns(name: &str) -> Vec<&str> {
    match name {
        "stock" => vec!["stock.ticker"],
        "position.shares" | "position.avg_entry_price" => vec![],
        "position.return_pct" => vec!["close"],
        "change_from_prev_close_pct" => vec!["close", "prev_day_close"],
        "leader.change_from_prev_close_pct" => vec!["leader.close", "leader.prev_day_close"],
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
    // 오프라인 재생용으로 봉 시각에 조회한 응답을 그대로 넣을 수 있다.
    if is_stock_set_field(name) {
        return serde_json::from_str(input)
            .map(Value::stock_set)
            .map_err(|_| format!("{name}에는 종목코드 문자열 배열 또는 null이 필요합니다."));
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
    if matches!(name, "open" | "close" | "high" | "low" | "leader.close") && number == 0 {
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
