//! 봉 파일 하나를 처음부터 끝까지 돌린다(명세 10.2).

use std::fs::{self, File};
use std::io::{self, BufRead, BufReader, BufWriter, Write};
use std::path::Path;
use std::sync::Arc;

use alchemy_module::json::JsonWriter;
use alchemy_vm::events::Event;
use alchemy_vm::halts::Halts;
use alchemy_vm::outcomes::Outcomes;
use alchemy_vm::plan::Plan;
use alchemy_vm::report::{Extras, Failure, Report};
use alchemy_vm::runner::{Runner, View};

use super::arguments::{Arguments, JsonOptions};
use super::lines::write_event;
use super::table::{Table, TableOptions};
use super::{at_bar, trim_line, Relations};

const READ_BYTES: usize = 1 << 18;

pub struct Files<'a> {
    pub bars: &'a Path,
    pub halts: Option<&'a Path>,
    pub json: Option<JsonOptions>,
}

pub fn run(arguments: &Arguments, plan: Plan, files: &Files<'_>) -> Result<(), Failure> {
    let plan = Arc::new(plan);
    let halts = files.halts.map(read_halts).transpose()?;
    let needs_code = arguments.allows_many_stocks() || halts.is_some();
    let mut runner = Runner::new(Arc::clone(&plan), arguments.settings(&plan), halts);
    let mut outcomes = arguments
        .after_minutes()
        .map(|minutes| Outcomes::new(&plan, minutes))
        .transpose()?;
    let mut relations = Relations::new(arguments, &plan);
    let mut input = Input::open(files.bars)?;
    let options = TableOptions {
        allows_many_stocks: arguments.allows_many_stocks(),
        needs_code,
        needs_prices: outcomes.is_some(),
        asks_graph: relations.asks_graph(),
    };
    if !input.next()? {
        return Err(Failure::Run("입력의 첫 줄에 열 이름이 필요합니다.".into()));
    }
    let mut table = Table::new(trim_line(&input.line), &plan, &mut runner, options)?;
    let mut sink = Sink::new(files.json, &plan);
    let mut progress = files.json.filter(|json| json.progress).map(|_| 0_u64);
    let mut view = View::default();
    let mut numbers: Vec<usize> = Vec::new();
    while input.next()? {
        let line = trim_line(&input.line);
        let (stock, mut bar) = table
            .read(line, &mut runner)
            .map_err(|error| format!("입력 {}행: {}", input.row, error.into_message()))?;
        relations.fill(&mut bar, runner.code(stock))?;
        runner
            .push(stock, &bar, &mut view)
            .map_err(|error| at_bar(&runner, stock, &bar, input.row, &error))?;
        if let Some(outcomes) = &mut outcomes {
            let counts = runner.settings().allows_orders(&bar);
            outcomes
                .add_bar(stock, &bar, &view.cells, counts)
                .map_err(|error| at_bar(&runner, stock, &bar, input.row, &error))?;
        }
        let number = input.row - 1;
        if numbers.len() <= stock {
            numbers.resize(stock + 1, 0);
        }
        numbers[stock] = number;
        sink.add_bar(stock, number, bar.close_time, &mut view.events)?;
        if let Sink::Json(report) = &mut sink {
            if let Some(equity) = runner.equity() {
                report.set_equity(bar.close_time, equity);
            }
            let kept = outcomes.as_ref().map_or(0, Outcomes::bytes);
            arguments
                .check_memory(runner.bytes() + report.bytes() + kept)
                .map_err(|error| at_bar(&runner, stock, &bar, input.row, &error))?;
        }
        if let Some(told) = &mut progress {
            tell_progress(&input, told);
        }
    }
    for (stock, event) in runner.finish() {
        let time = runner.last_close_time(stock).unwrap_or_default();
        sink.add_bar(stock, numbers[stock], time, &mut vec![event])?;
    }
    if let Some(outcomes) = &mut outcomes {
        outcomes.finish();
    }
    let extras = Extras {
        hits: files.json.is_some_and(|json| json.hits),
        outcomes: outcomes.as_ref(),
        ..Extras::default()
    };
    sink.finish(&runner, extras)?;
    Ok(())
}

fn read_halts(path: &Path) -> Result<Halts, String> {
    let text = fs::read_to_string(path)
        .map_err(|error| format!("거래정지 파일을 읽지 못했습니다: {error}"))?;
    Halts::parse(&text)
}

/// 봉 파일을 한 줄씩 읽는다.
struct Input {
    file: BufReader<File>,
    line: Vec<u8>,
    /// 지금 줄의 번호. 열 이름이 1행이다.
    row: usize,
    read: u64,
    size: u64,
}

impl Input {
    fn open(path: &Path) -> Result<Self, String> {
        let open = || -> io::Result<(File, u64)> {
            let file = File::open(path)?;
            let size = file.metadata()?.len();
            Ok((file, size))
        };
        let (file, size) = open().map_err(|error| format!("봉 파일을 읽지 못했습니다: {error}"))?;
        Ok(Self {
            file: BufReader::with_capacity(READ_BYTES, file),
            line: Vec::new(),
            row: 0,
            read: 0,
            size,
        })
    }

    fn next(&mut self) -> Result<bool, String> {
        self.line.clear();
        let count = self
            .file
            .read_until(b'\n', &mut self.line)
            .map_err(|error| format!("봉 파일을 읽지 못했습니다: {error}"))?;
        self.row += 1;
        self.read += count as u64;
        Ok(count > 0)
    }
}

/// 1% 나아갈 때마다 적는다. 표준 출력에는 결과만 나간다.
fn tell_progress(input: &Input, told: &mut u64) {
    let percent = (input.read * 100).checked_div(input.size).unwrap_or(100);
    if percent > *told {
        *told = percent;
        eprintln!("progress {}.{:02}", percent / 100, percent % 100);
    }
}

/// 결과를 내보내는 방법.
enum Sink {
    Text {
        plan: Arc<Plan>,
        text: String,
        output: BufWriter<io::Stdout>,
    },
    Json(Report),
}

impl Sink {
    fn new(json: Option<JsonOptions>, plan: &Arc<Plan>) -> Self {
        match json {
            Some(_) => Self::Json(Report::new(Arc::clone(plan))),
            None => Self::Text {
                plan: Arc::clone(plan),
                text: String::new(),
                output: BufWriter::new(io::stdout()),
            },
        }
    }

    fn add_bar(
        &mut self,
        stock: usize,
        number: usize,
        time: i64,
        events: &mut Vec<Event>,
    ) -> Result<(), String> {
        match self {
            Self::Json(report) => {
                report.add_bar(stock, time, events);
                Ok(())
            }
            Self::Text { plan, text, output } => {
                text.clear();
                for event in events.drain(..) {
                    let _ = write_event(text, plan, number, time, &event);
                }
                output.write_all(text.as_bytes()).map_err(cannot_write)
            }
        }
    }

    fn finish(self, runner: &Runner, extras: Extras<'_>) -> Result<(), String> {
        match self {
            Self::Text { mut output, .. } => output.flush().map_err(cannot_write),
            Self::Json(report) => {
                let mut output = BufWriter::new(io::stdout().lock());
                let mut writer = JsonWriter::with_sink(&mut output);
                report.write(&mut writer, runner, extras);
                writer.end_line();
                writer.finish().map_err(cannot_write)
            }
        }
    }
}

fn cannot_write(error: io::Error) -> String {
    format!("결과를 적지 못했습니다: {error}")
}
