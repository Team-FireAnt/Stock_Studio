//! `alchemy-compiler` 명령(명세 10.2, 접점 5장). 종료 코드는 0 성공, 1 읽기나 검사 실패, 2 사용법 오류다.

use std::fs;
use std::io::{self, Read, Write};
use std::process::ExitCode;

use alchemy_compiler::{compile, validate, write_source_check, Compiled};
use alchemy_module::json::JsonWriter;

const USAGE: &str = "사용법:
  alchemy-compiler check SOURCE            검사한다. 맞으면 OK를 적는다
  alchemy-compiler check --json SOURCE     검사 결과를 JSON 한 줄로 적는다
  alchemy-compiler disasm SOURCE           실행 계획을 글자로 적는다
  alchemy-compiler compile SOURCE -o OUT   실행 계획을 파일로 저장한다
SOURCE가 -이면 표준입력을 읽는다.";

fn main() -> ExitCode {
    let arguments = std::env::args().skip(1).collect::<Vec<_>>();
    let arguments = arguments.iter().map(String::as_str).collect::<Vec<_>>();
    let answer = match arguments[..] {
        ["check", "--json", source] | ["check", source, "--json"] => check_json(source),
        ["check", source] if source != "--json" => read_source(source).and_then(|text| {
            validate(&text)
                .map(|_| "OK\n".into())
                .map_err(|error| format!("{source}:{error}"))
        }),
        ["disasm", source] => compile_file(source).map(|compiled| compiled.module.to_text().into()),
        ["compile", source, "-o" | "--output", output]
        | ["compile", "-o" | "--output", output, source] => save(source, output),
        ["-h" | "--help" | "help"] => Ok(format!("{USAGE}\n").into()),
        _ => {
            eprintln!("{USAGE}");
            return ExitCode::from(2);
        }
    };
    let written = answer.and_then(|answer| {
        let mut output = io::stdout().lock();
        output
            .write_all(answer.text.as_bytes())
            .and_then(|()| output.flush())
            .map(|()| answer.code)
            .map_err(|error| format!("결과를 적지 못했습니다: {error}"))
    });
    written.unwrap_or_else(|message| {
        eprintln!("{message}");
        ExitCode::FAILURE
    })
}

/// 표준 출력에 적을 글자와 종료 코드.
struct Answer {
    text: String,
    code: ExitCode,
}

impl<T: Into<String>> From<T> for Answer {
    fn from(text: T) -> Self {
        Self {
            text: text.into(),
            code: ExitCode::SUCCESS,
        }
    }
}

fn read_source(path: &str) -> Result<String, String> {
    let bytes = if path == "-" {
        let mut bytes = Vec::new();
        io::stdin().lock().read_to_end(&mut bytes).map(|_| bytes)
    } else {
        fs::read(path)
    };
    let bytes = bytes.map_err(|error| format!("소스를 읽지 못했습니다: {path}: {error}"))?;
    String::from_utf8(bytes)
        .map_err(|_| format!("소스가 UTF-8이 아닙니다. UTF-8로 저장하세요: {path}"))
}

fn compile_file(path: &str) -> Result<Compiled, String> {
    compile(&read_source(path)?).map_err(|error| format!("{path}:{error}"))
}

fn save(source: &str, output: &str) -> Result<Answer, String> {
    let module = compile_file(source)?.module;
    fs::write(output, module.to_text())
        .map_err(|error| format!("모듈을 저장하지 못했습니다: {output}: {error}"))?;
    Ok("".into())
}

/// 검사에 걸린 소스도 결과는 표준 출력에 JSON으로 나간다. 종료 코드만 1이다.
fn check_json(path: &str) -> Result<Answer, String> {
    let source = read_source(path)?;
    let mut writer = JsonWriter::new();
    let valid = write_source_check(&mut writer, &source);
    writer.end_line();
    Ok(Answer {
        text: writer.into_string(),
        code: if valid {
            ExitCode::SUCCESS
        } else {
            ExitCode::FAILURE
        },
    })
}
