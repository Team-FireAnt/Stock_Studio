//! 전략 하나를 시세로 실행하고 결과를 탭 출력이나 JSON으로 낸다. 시세는 파일이나 표준 입력에서 읽는다.

use std::env;
use std::ffi::OsString;
use std::fmt::{self, Display, Formatter};
use std::fs::{self, File};
use std::io::{self, BufRead, BufReader, BufWriter, Write};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use alchemy_vm::bars::{find_required_fields, BarReader, TICKER};
use alchemy_vm::compiler::{self, Diagnostic};
use alchemy_vm::engine::Bar;
use alchemy_vm::graph::GraphServer;
use alchemy_vm::halts::Halts;
use alchemy_vm::module::{is_stock_set_field, Module, Result, Value};
use alchemy_vm::replay::{parse_cash, parse_cost, BarResult, Portfolio, Settings, TraceRequest};
use alchemy_vm::report::Report;

#[cfg(target_env = "musl")]
#[global_allocator]
static ALLOCATOR: dlmalloc::GlobalDlmalloc = dlmalloc::GlobalDlmalloc;

const USAGE: &str =
    "사용법: alchemy-vm <strategy.alc|module.albc> <bars.tsv> [--halts <halts.tsv>] [--graph <address>] [--json [--no-drawings]] [계좌] [기간]\n        alchemy-vm <strategy.alc|module.albc> --stream [--no-drawings] [--graph <address>] [계좌] [기간]\n        계좌: --cash <won> [--fee <percent>] [--tax <percent>]\n        기간: [--trade-from <unix seconds>] [--trace <code> <from> <to>]";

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
    settings: Settings,
    /// 결과에서 선, 표식, 기준선을 뺀다.
    skips_drawings: bool,
    format: Format,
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
            settings: Settings::default(),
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
                Some("--cash") => {
                    arguments.settings.cash = Some(parse_cash(&read_text(inputs.next())?)?)
                }
                Some("--fee") => {
                    arguments.settings.costs.fee_pct = parse_cost(&read_text(inputs.next())?)?;
                    has_costs = true;
                }
                Some("--tax") => {
                    arguments.settings.costs.tax_pct = parse_cost(&read_text(inputs.next())?)?;
                    has_costs = true;
                }
                Some("--no-drawings") => arguments.skips_drawings = true,
                Some("--trade-from") => {
                    arguments.settings.trade_from = Some(parse_time(&read_text(inputs.next())?)?);
                }
                Some("--trace") => arguments.settings.trace = Some(read_trace(&mut inputs)?),
                _ => return Err(USAGE.into()),
            }
        }
        if arguments.skips_drawings && matches!(arguments.format, Format::Text) {
            return Err("--no-drawings는 --json이나 --stream과 함께 써야 합니다.".into());
        }
        if has_costs && arguments.settings.cash.is_none() {
            return Err("--fee와 --tax는 --cash와 함께 써야 합니다.".into());
        }
        Ok(arguments)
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
    let mut bars = BarReader::new(
        input,
        module,
        relations.is_some(),
        arguments.settings.cash.is_some(),
    )?;
    let halts = load_halts(arguments.halts.as_deref(), &bars)?;
    writer.set_interval(module.minutes);
    writer.write_ready()?;
    let mut portfolio = Portfolio::new(module, halts, &arguments.settings);
    while let Some(mut input) = bars.read_next()? {
        if let Some(relations) = &mut relations {
            relations.fill(&mut input.bar, input.time)?;
        }
        writer.write_bar(portfolio.step(input)?)?;
    }
    for result in portfolio.finish() {
        writer.write_bar(result)?;
    }
    Ok(())
}

fn open_bars(path: Option<&Path>) -> Result<Box<dyn BufRead>> {
    let Some(path) = path else {
        return Ok(Box::new(BufReader::new(io::stdin())));
    };
    let file = File::open(path).map_err(|error| error.to_string())?;
    Ok(Box::new(BufReader::new(file)))
}

fn load_halts(path: Option<&Path>, bars: &BarReader) -> Result<Option<Halts>> {
    let Some(path) = path else {
        return Ok(None);
    };
    if !bars.has_column(TICKER) {
        return Err("거래정지를 확인하려면 시세 파일에 stock.ticker 열이 필요합니다.".into());
    }
    let text = fs::read_to_string(path).map_err(|error| error.to_string())?;
    Halts::parse(&text).map(Some)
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
