use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

const COMPILER: &str = env!("CARGO_BIN_EXE_alchemy-compiler");
const VM: &str = env!("CARGO_BIN_EXE_alchemy-vm");

struct Scratch(PathBuf);

impl Scratch {
    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let serial = NEXT.fetch_add(1, Ordering::Relaxed);
        let path = std::env::temp_dir().join(format!(
            "alchemy-regression-{}-{stamp}-{serial}",
            std::process::id()
        ));
        fs::create_dir(&path).expect("create test directory");
        Self(path)
    }

    fn write(&self, name: &str, content: &str) -> PathBuf {
        let path = self.0.join(name);
        fs::write(&path, content).expect("write test fixture");
        path
    }
}

impl Drop for Scratch {
    fn drop(&mut self) {
        if let Ok(entries) = fs::read_dir(&self.0) {
            for entry in entries.flatten() {
                let _ = fs::remove_file(entry.path());
            }
        }
        let _ = fs::remove_dir(&self.0);
    }
}

fn stdout(output: Output) -> String {
    assert!(
        output.status.success(),
        "unexpected error: {}",
        String::from_utf8_lossy(&output.stderr)
    );
    String::from_utf8(output.stdout)
        .expect("UTF-8 stdout")
        .replace("\r\n", "\n")
}

fn compile(source: &Path, module: &Path) -> Output {
    Command::new(COMPILER)
        .arg("compile")
        .arg(source)
        .arg("-o")
        .arg(module)
        .output()
        .expect("run the Rust compiler")
}

fn replay(strategy: &Path, bars: &Path) -> String {
    stdout(
        Command::new(VM)
            .args([strategy, bars])
            .output()
            .expect("run the Rust VM"),
    )
}

fn assert_strategy(source: &str, bars: &str, expected_module: &str, expected_output: &str) {
    let directory = Scratch::new();
    let source = directory.write("strategy.alc", source);
    let bars = directory.write("bars.tsv", bars);
    let module = directory.0.join("strategy.albc");
    let result = stdout(
        Command::new(COMPILER)
            .arg("check")
            .arg(&source)
            .output()
            .unwrap(),
    );
    assert_eq!(result, "OK\n");
    let disassembly = stdout(
        Command::new(COMPILER)
            .arg("disasm")
            .arg(&source)
            .output()
            .unwrap(),
    );
    let expected_module = expected_module.replace("\r\n", "\n");
    assert_eq!(disassembly, expected_module);
    let expected_output = expected_output.replace("\r\n", "\n");
    assert_eq!(replay(&source, &bars), expected_output);
    assert!(!module.exists(), "direct replay should not write a module");
    assert!(stdout(compile(&source, &module)).is_empty());
    assert_eq!(fs::read(&module).unwrap(), expected_module.as_bytes());
    assert_eq!(replay(&module, &bars), expected_output);
}

#[test]
fn confirmed_bars_emit_only_the_fourth_bar_signal() {
    assert_strategy(
        include_str!("../../examples/first_signal.alc"),
        include_str!("../../examples/five-bars.tsv"),
        include_str!("fixtures/first_signal.expected.albc.txt"),
        include_str!("fixtures/first_signal.expected.tsv"),
    );
}

#[test]
fn stop_loss_fills_at_the_next_open() {
    assert_strategy(
        include_str!("../../examples/stop_loss.alc"),
        include_str!("../../examples/seven-bars.tsv"),
        include_str!("fixtures/stop_loss.expected.albc.txt"),
        include_str!("fixtures/stop_loss.expected.tsv"),
    );
}

#[test]
fn partial_sale_then_stop_loss_takes_priority() {
    assert_strategy(
        include_str!("fixtures/position_priority.alc"),
        include_str!("fixtures/position_priority.tsv"),
        include_str!("fixtures/position_priority.expected.albc.txt"),
        include_str!("fixtures/position_priority.expected.tsv"),
    );
}

#[test]
fn utf8_bom_crlf_normalization_and_indicators_keep_their_module() {
    let source = include_str!("fixtures/unicode.alc")
        .replace("\r\n", "\n")
        .replace('\n', "\r\n");
    let directory = Scratch::new();
    let source = directory.write("strategy.alc", &format!("\u{feff}{source}"));
    let module = directory.0.join("strategy.albc");
    stdout(compile(&source, &module));
    assert_eq!(
        fs::read_to_string(module).unwrap(),
        include_str!("fixtures/unicode.expected.albc.txt").replace("\r\n", "\n")
    );
}

#[test]
fn error_location_code_and_message_match_all_42_cases() {
    let cases = include_str!("fixtures/diagnostics.txt").replace("\r\n", "\n");
    let cases = cases
        .trim_start_matches("=== ")
        .split("\n\n=== ")
        .collect::<Vec<_>>();
    assert_eq!(cases.len(), 42);
    let directory = Scratch::new();
    for fixture in cases {
        let (name, rest) = fixture.split_once('\n').unwrap();
        let (expected, source) = rest.split_once('\n').unwrap();
        let source = directory.write(
            "invalid.alc",
            &format!("{}\n", source.trim_end_matches('\n')),
        );
        let result = Command::new(COMPILER)
            .arg("check")
            .arg(source)
            .output()
            .unwrap();
        assert_eq!(result.status.code(), Some(1), "fixture {name}");
        assert!(result.stdout.is_empty(), "fixture {name}");
        assert_eq!(
            String::from_utf8(result.stderr)
                .unwrap()
                .replace("\r\n", "\n"),
            format!("{expected}\n"),
            "fixture {name}"
        );
    }
}

#[test]
fn failed_compile_keeps_existing_output() {
    let directory = Scratch::new();
    let source = directory.write(
        "strategy.alc",
        "on candle(1m) {\nif close > open { buy(1주) }\n}\n",
    );
    let output = directory.write("strategy.albc", "previous module");
    let result = compile(&source, &output);
    assert_eq!(result.status.code(), Some(1));
    assert!(String::from_utf8_lossy(&result.stderr).contains("E_GUARD"));
    let direct = Command::new(VM)
        .arg(&source)
        .arg(directory.0.join("missing.tsv"))
        .output()
        .unwrap();
    assert_eq!(direct.status.code(), Some(1));
    assert_eq!(direct.stderr, result.stderr);
    assert!(direct.stdout.is_empty());
    assert_eq!(fs::read(&output).unwrap(), b"previous module");
}

#[test]
fn short_circuit_and_operator_precedence() {
    let directory = Scratch::new();
    let source = directory.write(
        "strategy.alc",
        concat!(
            "on bar_close(1m) {\n",
            "    signal guarded = volume > 0shares and traded_value / volume > close\n",
            "    signal precedence = 2 + 3 * 4 == 14 and not ((2 + 3) * 4 == 14)\n",
            "}\n",
        ),
    );
    let bars = directory.write(
        "bars.tsv",
        "bar_close_time\tvolume\ttraded_value\tclose\n60\t0\t0\t100\n120\t1\t110\t100\n",
    );
    let module = directory.0.join("strategy.albc");
    stdout(compile(&source, &module));
    assert_eq!(
        replay(&module, &bars),
        "1\t60\tsignal\tprecedence\n2\t120\tsignal\tguarded\n2\t120\tsignal\tprecedence\n"
    );
}

#[test]
fn fixed_point_half_ties_round_to_even() {
    let directory = Scratch::new();
    let source = directory.write(
        "strategy.alc",
        "on bar_close(1m) {\nsignal even = 1 / 128 == 0.007812 and 3 / 128 == 0.023438\n}\n",
    );
    let bars = directory.write("bars.tsv", "bar_close_time\n60\n");
    let module = directory.0.join("strategy.albc");
    stdout(compile(&source, &module));
    assert_eq!(replay(&module, &bars), "1\t60\tsignal\teven\n");
}
