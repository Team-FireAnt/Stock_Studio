//! `alchemy-vm`를 실제로 돌려 보는 시험이 함께 쓰는 것. 값은 모두 지어낸 것이고 9900으로 시작하는 종목은 없는 종목이다.
#![allow(dead_code)] // 시험 파일마다 쓰는 것이 다르다.

use std::fs;
use std::io::Write;
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};

use alchemy_module::json::Json;

pub const VM: &str = env!("CARGO_BIN_EXE_alchemy-vm");

/// 종목을 따로 정하지 않은 봉의 종목.
pub const STOCK: &str = "990010";

/// 2026-12-28 월요일 09:00(한국). 이때 정규장이 시작한다.
pub const OPEN: i64 = 1_798_416_000;

/// 시험이 끝나면 지우는 폴더.
pub struct Scratch(PathBuf);

impl Scratch {
    pub fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        let serial = NEXT.fetch_add(1, Ordering::Relaxed);
        let name = format!("alchemy-vm-test-{}-{serial}", std::process::id());
        let path = std::env::temp_dir().join(name);
        fs::create_dir_all(&path).unwrap();
        Self(path)
    }

    pub fn write(&self, name: &str, content: &str) -> String {
        let path = self.0.join(name);
        fs::write(&path, content).unwrap();
        path.into_os_string().into_string().unwrap()
    }
}

impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

/// 봉의 표를 TSV로 만든다. 칸은 공백으로 나누고 빈 칸은 `-`로 적는다.
/// 첫 칸은 09:00에서 몇 분 뒤에 끝난 봉인지다.
pub fn table<R: AsRef<str>>(header: &str, rows: &[R]) -> String {
    let mut text = header.split_whitespace().collect::<Vec<_>>().join("\t") + "\n";
    for row in rows {
        text.push_str(&table_row(row.as_ref()));
    }
    text
}

fn table_row(row: &str) -> String {
    let cells = row
        .split_whitespace()
        .enumerate()
        .map(|(place, cell)| match (place, cell) {
            (0, minutes) => (OPEN + 60 * minutes.parse::<i64>().unwrap()).to_string(),
            (_, "-") => String::new(),
            (_, cell) => cell.into(),
        });
    cells.collect::<Vec<_>>().join("\t") + "\n"
}

/// 시가와 종가만 정한 1분봉. 첫 봉은 09:01에 끝난다.
pub fn open_close(prices: &[(i64, i64)]) -> String {
    let rows = prices
        .iter()
        .enumerate()
        .map(|(index, (open, close))| {
            let (high, low) = (open.max(close), open.min(close));
            format!("{} {STOCK} {open} {high} {low} {close}", index + 1)
        })
        .collect::<Vec<_>>();
    table("bar_close_time stock.ticker open high low close", &rows)
}

/// 종가만 정한 1분봉. 시가도 종가와 같다.
pub fn closes(prices: &[i64]) -> String {
    let prices = prices.iter().map(|price| (*price, *price));
    open_close(&prices.collect::<Vec<_>>())
}

pub struct Output {
    pub code: Option<i32>,
    pub stdout: String,
    pub stderr: String,
}

pub fn run_vm(arguments: &[&str], input: &str) -> Output {
    let mut child = Command::new(VM)
        .args(arguments)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    let mut stdin = child.stdin.take().unwrap();
    // 입력이 많으면 답을 읽는 동안에 넣어야 서로 기다리지 않는다.
    let input = input.to_owned();
    let writer = std::thread::spawn(move || {
        // VM이 먼저 끝났으면 다 넣지 못한다.
        let _ = stdin.write_all(input.as_bytes());
    });
    let output = child.wait_with_output().unwrap();
    writer.join().unwrap();
    let text = |bytes: Vec<u8>| String::from_utf8(bytes).unwrap();
    Output {
        code: output.status.code(),
        stdout: text(output.stdout),
        stderr: text(output.stderr),
    }
}

/// 파일 재생의 결과를 그대로 준다.
pub fn try_replay(source: &str, bars: &str, options: &[&str]) -> Output {
    let scratch = Scratch::new();
    let strategy = scratch.write("strategy.alc", source);
    let bars = scratch.write("bars.tsv", bars);
    let mut arguments = vec![strategy.as_str(), bars.as_str()];
    arguments.extend(options);
    run_vm(&arguments, "")
}

/// 파일을 재생한 글자 출력. 줄마다 시각을 빼고 탭을 공백으로 바꾼다.
pub fn replay_with(source: &str, bars: &str, options: &[&str]) -> Vec<String> {
    let output = try_replay(source, bars, options);
    assert_eq!(output.code, Some(0), "{}\n{source}", output.stderr);
    let lines = output.stdout.lines().map(|line| {
        let mut parts = line.split('\t').collect::<Vec<_>>();
        parts.remove(1);
        parts.join(" ")
    });
    lines.collect()
}

pub fn replay(source: &str, bars: &str) -> Vec<String> {
    replay_with(source, bars, &[])
}

/// 파일을 재생한 JSON.
pub fn replay_json(source: &str, bars: &str, options: &[&str]) -> String {
    let output = try_replay(source, bars, &[&["--json"], options].concat());
    assert_eq!(output.code, Some(0), "{}\n{source}", output.stdout);
    output.stdout
}

/// 파일 재생이 멈춘 까닭. 글자 출력은 멈추기 전까지의 줄을 이미 적었을 수 있다.
pub fn replay_error(source: &str, bars: &str, options: &[&str]) -> String {
    let output = try_replay(source, bars, options);
    assert_eq!(output.code, Some(1), "{}\n{source}", output.stdout);
    output.stderr.trim_end().to_owned()
}

/// `names`로 시작하는 줄만 고른다. 봉 번호는 남긴다.
pub fn only(lines: &[String], names: &[&str]) -> Vec<String> {
    let is_wanted = |line: &&String| {
        let name = line.split(' ').nth(1).unwrap_or_default();
        names.contains(&name)
    };
    lines.iter().filter(is_wanted).cloned().collect()
}

/// 선 하나의 값. 봉마다 하나씩이고 모르는 값은 `null`이다.
pub fn plot(lines: &[String], name: &str) -> Vec<String> {
    let values = lines.iter().filter_map(|line| {
        let parts = line.split(' ').collect::<Vec<_>>();
        (parts[1] == "plot" && parts[2] == name).then(|| parts[3].to_owned())
    });
    values.collect()
}

/// 식 하나를 봉마다 계산한다.
pub fn values(expression: &str, bars: &str) -> Vec<String> {
    let source = format!("on candle(1m) {{\n    sample = {expression}\n    draw(sample)\n}}\n");
    plot(&replay(&source, bars), "sample")
}

/// 조건이 맞은 봉의 번호.
pub fn hits(test: &str, bars: &str) -> Vec<String> {
    let source = format!("on candle(1m) {{\n    signal matches = {test}\n}}\n");
    let lines = only(&replay(&source, bars), &["signal"]);
    let numbers = lines.iter().filter_map(|line| line.split(' ').next());
    numbers.map(str::to_owned).collect()
}

/// JSON에서 `names`를 차례로 따라간 값을 다시 JSON 글자로 준다. 숫자는 배열의 순서다.
pub fn at(text: &str, path: &str) -> String {
    let json = Json::parse(text).unwrap_or_else(|error| panic!("{error}\n{text}"));
    let mut value = &json;
    for name in path.split('.') {
        let found = match name.parse::<usize>() {
            Ok(index) => value.as_array().and_then(|items| items.get(index)),
            Err(_) => value.get(name),
        };
        value = found.unwrap_or_else(|| panic!("{path}가 없습니다\n{text}"));
    }
    describe(value)
}

/// 배열 안의 물건마다 `names`의 값을 공백으로 이어 준다. 없는 칸은 `-`다.
pub fn list(text: &str, path: &str, names: &str) -> Vec<String> {
    let json = Json::parse(text).unwrap_or_else(|error| panic!("{error}\n{text}"));
    let mut value = &json;
    for name in path.split('.') {
        value = value
            .get(name)
            .unwrap_or_else(|| panic!("{path}가 없습니다\n{text}"));
    }
    let items = value.as_array().unwrap().iter().map(|item| {
        let cells = names
            .split_whitespace()
            .map(|name| item.get(name).map_or("-".into(), describe));
        cells.collect::<Vec<_>>().join(" ")
    });
    items.collect()
}

/// 배열 안의 물건을 하나씩 그대로 준다. 두 결과가 같은지 볼 때 쓴다.
pub fn items(text: &str, name: &str) -> Vec<String> {
    let json = Json::parse(text).unwrap_or_else(|error| panic!("{error}\n{text}"));
    let items = json.get(name).and_then(Json::as_array);
    let items = items.unwrap_or_else(|| panic!("{name}이 없습니다\n{text}"));
    items.iter().map(|item| format!("{item:?}")).collect()
}

/// 글자는 따옴표 없이, 시각은 시와 분만 남긴다.
fn describe(value: &Json<'_>) -> String {
    match value {
        Json::Null => "null".into(),
        Json::Bool(value) => value.to_string(),
        Json::Number(text) => text.to_string(),
        Json::String(text) if text.ends_with("+09:00") => text[11..16].into(),
        Json::String(text) => text.to_string(),
        Json::Array(items) => {
            let items = items.iter().map(describe).collect::<Vec<_>>();
            format!("[{}]", items.join(" "))
        }
        Json::Object(entries) => {
            let entries = entries
                .iter()
                .map(|(name, value)| format!("{name}:{}", describe(value)));
            format!("{{{}}}", entries.collect::<Vec<_>>().join(" "))
        }
    }
}

/// 켜 둔 VM에 줄을 차례로 넣고 줄마다 받은 답을 준다. 첫 답은 열 이름을 받은 답이다.
/// `{`로 시작하는 줄은 그대로 넣고 나머지는 `table`의 줄로 읽는다.
pub fn try_stream(source: &str, options: &[&str], header: &str, lines: &[String]) -> Output {
    let scratch = Scratch::new();
    let strategy = scratch.write("strategy.alc", source);
    let mut input = table::<&str>(header, &[]);
    for line in lines {
        match line.starts_with('{') {
            true => input.push_str(&format!("{line}\n")),
            false => input.push_str(&table_row(line)),
        }
    }
    run_vm(&[&[&strategy, "--stream"], options].concat(), &input)
}

pub fn stream(source: &str, options: &[&str], header: &str, lines: &[String]) -> Vec<String> {
    let output = try_stream(source, options, header, lines);
    assert_eq!(output.code, Some(0), "{}\n{source}", output.stdout);
    output.stdout.lines().map(str::to_owned).collect()
}

/// 같은 씨앗이면 늘 같은 수를 낸다.
pub struct Random(pub u64);

impl Random {
    /// 0부터 `end` 앞까지의 수.
    pub fn below(&mut self, end: u64) -> u64 {
        self.0 = self
            .0
            .wrapping_mul(6_364_136_223_846_793_005)
            .wrapping_add(1_442_695_040_888_963_407);
        (self.0 >> 33) % end
    }
}

/// 09:00에서 몇 초 뒤에 난 체결.
/// 만들어지는 봉. `row`는 `table`의 줄과 같은 모양이고 첫 칸은 그 봉이 끝날 분이다.
pub fn forming(second: i64, row: &str) -> String {
    let time = OPEN + second;
    let row = table_row(row)
        .trim_end()
        .replace('"', "\\\"")
        .replace('\t', "\\t");
    format!(r#"{{"type":"forming","row":"{row}","t":{time}}}"#)
}

pub fn tick(second: i64, price: i64, cum_volume: i64) -> String {
    let time = OPEN + second;
    format!(
        r#"{{"type":"tick","code":"{STOCK}","price":{price},"cum_volume":{cum_volume},"t":{time}}}"#
    )
}
