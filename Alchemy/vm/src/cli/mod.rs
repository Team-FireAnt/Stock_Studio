//! `alchemy-vm` 명령. 파일과 표준입력을 읽고 결과를 적는 일만 한다. 규칙은 `alchemy_vm::turn`에 있다.

mod arguments;
mod files;
mod graph;
mod lines;
mod stream;
mod table;

use std::ffi::OsString;
use std::fs;
use std::path::Path;
use std::process::ExitCode;

use alchemy_module::json::JsonWriter;
use alchemy_module::time::format_kst;
use alchemy_module::Module;
use alchemy_vm::bar::Bar;
use alchemy_vm::plan::Plan;
use alchemy_vm::report::{write_failure, Failure};
use alchemy_vm::runner::Runner;

use arguments::{Arguments, Mode, USAGE};
use graph::Graph;

/// 종료 코드는 0 성공, 1 실행 실패, 2 사용법 오류다.
pub fn main(inputs: impl IntoIterator<Item = OsString>) -> ExitCode {
    let inputs = inputs.into_iter().collect::<Vec<_>>();
    if let [option] = &inputs[..] {
        if option == "--help" || option == "-h" {
            println!("{USAGE}");
            return ExitCode::SUCCESS;
        }
    }
    let arguments = match Arguments::parse(inputs) {
        Ok(arguments) => arguments,
        Err(error) => {
            eprintln!("{error}");
            return ExitCode::from(2);
        }
    };
    let Err(failure) = run(&arguments) else {
        return ExitCode::SUCCESS;
    };
    // 읽는 쪽이 오류도 결과와 같은 자리에서 읽게 한다.
    if matches!(arguments.mode, Mode::File { json: None, .. }) {
        match failure {
            Failure::Source(error) => eprintln!("{error}"),
            Failure::Run(message) => eprintln!("{message}"),
        }
    } else {
        let mut writer = JsonWriter::new();
        write_failure(&mut writer, &failure);
        writer.end_line();
        if let Err(error) = stream::write_out(&writer.into_string()) {
            eprintln!("{error}");
        }
    }
    ExitCode::FAILURE
}

fn run(arguments: &Arguments) -> Result<(), Failure> {
    let plan = Plan::new(load_strategy(&arguments.strategy)?)?;
    match &arguments.mode {
        Mode::File { bars, halts, json } => files::run(
            arguments,
            plan,
            &files::Files {
                bars,
                halts: halts.as_deref(),
                json: *json,
            },
        ),
        Mode::Stream { .. } => stream::run(arguments, plan),
    }
}

/// `.alc`는 소스이고, 다른 이름은 저장한 모듈이다.
fn load_strategy(path: &Path) -> Result<Module, Failure> {
    let text = fs::read(path)
        .map_err(|error| format!("전략을 읽지 못했습니다: {error}"))
        .and_then(|bytes| {
            String::from_utf8(bytes)
                .map_err(|_| "전략이 UTF-8이 아닙니다. UTF-8로 저장하세요.".to_string())
        })?;
    let is_source = path
        .extension()
        .is_some_and(|extension| extension.eq_ignore_ascii_case("alc"));
    match is_source {
        true => Ok(alchemy_compiler::compile(&text)?.module),
        false => Ok(Module::load(&text)?),
    }
}

/// 줄 끝의 LF나 CRLF를 뺀다.
fn trim_line(line: &[u8]) -> &[u8] {
    let line = line.strip_suffix(b"\n").unwrap_or(line);
    line.strip_suffix(b"\r").unwrap_or(line)
}

/// 어느 종목의 어느 봉에서 멈췄는지 적는다. 이 문장은 전략을 쓴 사람에게 그대로 보인다.
fn at_bar(runner: &Runner, stock: usize, bar: &Bar, row: usize, error: &str) -> String {
    let time = format_kst(bar.close_time);
    let (date, clock) = (&time[..10], &time[11..16]);
    match runner.code(stock) {
        "" => format!("{date} {clock}에 끝난 봉(입력 {row}행)에서 멈췄습니다. {error}"),
        code => format!("{code}의 {date} {clock}에 끝난 봉(입력 {row}행)에서 멈췄습니다. {error}"),
    }
}

/// 관계를 서버에 물어야 하면 봉에 채운다.
struct Relations {
    leader: String,
    graph: Option<Graph>,
}

impl Relations {
    fn new(arguments: &Arguments, plan: &Plan) -> Self {
        let is_live = matches!(arguments.mode, Mode::Stream { .. });
        Self {
            leader: plan.module.leader.clone().unwrap_or_default(),
            graph: arguments
                .graph
                .as_deref()
                .map(|address| Graph::new(address, plan, is_live)),
        }
    }

    fn asks_graph(&self) -> bool {
        self.graph.is_some()
    }

    fn fill(&mut self, bar: &mut Bar, stock: &str) -> Result<(), String> {
        match &mut self.graph {
            Some(graph) => graph.fill(bar, &self.leader, stock),
            None => Ok(()),
        }
    }
}
