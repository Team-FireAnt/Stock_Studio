use std::env;
use std::ffi::OsString;
use std::fs;
use std::io::{self, Write};
use std::process::ExitCode;

use alchemy_vm::compiler;

enum Command {
    Check,
    Disasm,
    Compile(OsString),
}

const USAGE: &str = "사용법: alchemy-compiler <check|disasm|compile> SOURCE [-o OUTPUT]";

fn arguments() -> Option<(Command, OsString)> {
    let args = env::args_os().skip(1).collect::<Vec<_>>();
    match args.as_slice() {
        [command, source] if command == "check" => Some((Command::Check, source.clone())),
        [command, source] if command == "disasm" => Some((Command::Disasm, source.clone())),
        [command, source, flag, output]
            if command == "compile" && (flag == "-o" || flag == "--output") =>
        {
            Some((Command::Compile(output.clone()), source.clone()))
        }
        _ => None,
    }
}

fn run(command: Command, source: OsString) -> Result<(), String> {
    let source = fs::read_to_string(&source).map_err(|error| error.to_string())?;
    let module = compiler::compile(&source).map_err(|error| error.to_string())?;
    match command {
        Command::Check => io::stdout().lock().write_all(b"OK\n"),
        Command::Disasm => io::stdout().lock().write_all(module.to_text()?.as_bytes()),
        Command::Compile(path) => fs::write(path, module.to_text()?),
    }
    .map_err(|error| error.to_string())
}

fn main() -> ExitCode {
    let Some((command, source)) = arguments() else {
        eprintln!("{USAGE}");
        return ExitCode::from(2);
    };
    match run(command, source) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{error}");
            ExitCode::FAILURE
        }
    }
}
