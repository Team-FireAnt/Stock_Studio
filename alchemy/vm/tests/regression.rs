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

/// 같은 8개 봉에서 각 전략의 소스와 저장본을 해당 전략의 기대 출력에 대조한다.
fn check_volume_replay(strategy: &str, expected: &str) -> serde_json::Value {
    let examples = Path::new(env!("CARGO_MANIFEST_DIR")).join("../examples");
    let source = examples.join(strategy);
    let bars = examples.join("expected/volume-bars.tsv");
    let directory = Scratch::new();
    let module = directory.0.join("strategy.albc");
    let check = Command::new(COMPILER)
        .arg("check")
        .arg(&source)
        .output()
        .unwrap();
    assert_eq!(stdout(check), "OK\n");
    stdout(compile(&source, &module));

    let expected = expected.replace("\r\n", "\n");
    assert_eq!(replay(&source, &bars), expected, "{strategy} source");
    assert_eq!(replay(&module, &bars), expected, "{strategy} saved");

    // TSV에 없는 주문 시각, 조건 설명과 단위도 저장 전후에 같아야 한다.
    let report = |path: &Path| -> serde_json::Value {
        let result = Command::new(VM)
            .arg(path)
            .arg(&bars)
            .arg("--json")
            .output()
            .unwrap();
        serde_json::from_str(&stdout(result)).unwrap()
    };
    let direct = report(&source);
    assert_eq!(direct["ok"], true);
    assert_eq!(report(&module), direct, "{strategy} JSON");
    direct
}

#[test]
fn volume_original_replays_fixed_orders() {
    check_volume_replay(
        "expected/volume.alc",
        include_str!("../../examples/expected/volume.expected.tsv"),
    );
}

#[test]
fn volume_trend_replays_signals_plots_and_partial_sales() {
    let report = check_volume_replay(
        "composition/volume_trend.alc",
        include_str!("../../examples/expected/volume_trend.expected.tsv"),
    );
    assert_eq!(report["plots"][0]["unit"], "원");
    assert_eq!(report["signals"][0]["name"], "entry");
    let first_sale = &report["fills"][1];
    assert_eq!(first_sale["ordered_at"], "1970-01-01T09:06:00+09:00");
    assert_eq!(first_sale["bar_close_time"], "1970-01-01T09:07:00+09:00");
    assert_eq!(first_sale["conditions"][1]["unit"], "주");
    assert_eq!(first_sale["conditions"][1]["left"], 5);
    assert_eq!(report["fills"][2]["conditions"][1]["left"], 3);
    assert_eq!(report["unfilled"][0]["reason"], "end_of_data");
}

#[test]
fn volume_strategy_compiles_after_fixing_the_reported_quantity_unit() {
    let source = include_str!("../../examples/composition/volume_trend.alc");
    let broken = source.replace("sell(position.shares / 2)", "sell(close / 2)");
    let error = alchemy_vm::compiler::compile(&broken)
        .err()
        .expect("selling a price must fail");
    assert_eq!(error.code, "E_UNIT");
    assert_eq!(error.message, "매도 수량식은 주 단위여야 합니다.");

    // 진단은 1부터 세는 줄·열로 주문 호출을 가리킨다. 그 위치의 식만 고친다.
    let mut lines: Vec<_> = broken.lines().map(str::to_owned).collect();
    let line = &mut lines[error.line - 1];
    let call = line.char_indices().nth(error.column - 1).unwrap().0;
    let wrong = "sell(close / 2)";
    assert!(line[call..].starts_with(wrong));
    line.replace_range(call..call + wrong.len(), "sell(position.shares / 2)");
    let fixed = lines.join("\n");
    assert_eq!(fixed, source.lines().collect::<Vec<_>>().join("\n"));
    alchemy_vm::compiler::compile(&fixed).unwrap();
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

/// 소스를 바로 실행한 결과와 저장한 모듈을 실행한 결과가 같은지도 함께 확인한다.
fn run_source(source: &str, bars: &str) -> String {
    let directory = Scratch::new();
    let source = directory.write("strategy.alc", source);
    let bars = directory.write("bars.tsv", bars);
    let module = directory.0.join("strategy.albc");
    stdout(compile(&source, &module));
    let output = replay(&source, &bars);
    assert_eq!(replay(&module, &bars), output);
    output
}

fn compile_error(source: &str) -> String {
    let directory = Scratch::new();
    let source = directory.write("strategy.alc", source);
    let result = compile(&source, &directory.0.join("strategy.albc"));
    assert_eq!(result.status.code(), Some(1), "expected a compile error");
    String::from_utf8(result.stderr).unwrap()
}

fn close_bars(closes: &[i64]) -> String {
    let mut bars = String::from("bar_close_time\tclose\n");
    for (index, close) in closes.iter().enumerate() {
        bars.push_str(&format!("{}\t{close}\n", (index + 1) * 60));
    }
    bars
}

fn last_values(output: &str) -> Vec<&str> {
    output
        .lines()
        .map(|line| line.rsplit('\t').next().unwrap())
        .collect()
}

#[test]
fn money_variable_compares_with_price_and_total() {
    let source = "on candle(1m) {
    limit = 3만원
    signal price_up = close > limit
    signal traded = traded_value > limit
}
";
    let bars = "bar_close_time\tclose\ttraded_value\n60\t29000\t40000\n120\t31000\t20000\n";
    assert_eq!(
        run_source(source, bars),
        "1\t60\tsignal\ttraded\n2\t120\tsignal\tprice_up\n"
    );
}

#[test]
fn ratio_compares_with_number() {
    let source = "on candle(1m) {
    signal busy = volume / sma(volume[1], 1) >= 2
}
";
    let bars = "bar_close_time\tvolume\n60\t10\n120\t19\n180\t38\n";
    assert_eq!(run_source(source, bars), "3\t180\tsignal\tbusy\n");
}

#[test]
fn ema_starts_from_the_simple_average() {
    let output = run_source(
        "on candle(1m) {\n    plot(ema(close, 3))\n}\n",
        &close_bars(&[100, 102, 104, 106]),
    );
    assert_eq!(last_values(&output), ["null", "null", "102", "104"]);
}

#[test]
fn ema_prepares_again_after_a_missing_price() {
    let output = run_source(
        "on candle(1m) {\n    plot(ema(close, 2))\n}\n",
        "bar_close_time\tclose\n60\t100\n120\t102\n180\t\n240\t200\n300\t202\n",
    );
    assert_eq!(last_values(&output), ["null", "101", "null", "null", "201"]);
}

#[test]
fn rsi_covers_flat_rising_and_mixed_prices() {
    let source = "on candle(1m) {\n    plot(rsi(close, 14))\n}\n";
    let flat = run_source(source, &close_bars(&[100; 15]));
    assert_eq!(last_values(&flat)[13..], ["null", "50"]);
    let rising = run_source(source, &close_bars(&(100..115).collect::<Vec<_>>()));
    assert_eq!(last_values(&rising)[14], "100");
    // 변화 +2, -1 → 평균 1, 0.5. 다음 변화 +1 → 평균 1, 0.25.
    let mixed = run_source(
        "on candle(1m) {\n    plot(rsi(close, 2))\n}\n",
        &close_bars(&[100, 102, 101, 102]),
    );
    assert_eq!(last_values(&mixed), ["null", "null", "66.666667", "80"]);
}

#[test]
fn chart_styles_reach_the_screen() {
    let source = "on candle(1m) {
    average = sma(close, 2)
    plot(average, \"파랑\")
    plot(close, \"#ff00aa\")
    marker(crosses_above(close, average), \"돌파\", \"노랑\", \"별\")
    marker(close > 100원, \"높음\")
    panel(\"RSI\") {
        plot(rsi(close, 2), \"보라\")
        plot(close)
    }
}
";
    let output = run_source(source, &close_bars(&[100, 99, 103]));
    assert_eq!(
        output.lines().skip(8).collect::<Vec<_>>(),
        [
            "3\t180\tplot\taverage\t101\t#1E88E5\t",
            "3\t180\tplot\tclose\t103\t#FF00AA\t",
            "3\t180\tmarker\t돌파\t#FDD835\tstar",
            "3\t180\tmarker\t높음\t\tcircle",
            "3\t180\tplot\tplot_8_9\t80\t#8E24AA\tRSI",
            "3\t180\tplot\tclose\t103\t\tRSI",
        ]
    );
}

#[test]
fn chart_mistakes_are_rejected() {
    let cases = [
        ("plot(close, \"연두\")", "E_COLOR"),
        ("plot(close, \"#12345\")", "E_COLOR"),
        ("plot(close, close)", "E_TYPE"),
        ("marker(close, \"표시\")", "E_TYPE"),
        ("marker(close > open)", "E_CALL"),
        (
            "marker(close > open, \"표시\", \"빨강\", \"세모\")",
            "E_SHAPE",
        ),
        ("marker(close > open, \"a\tb\")", "E_LITERAL"),
        ("panel(\"RSI\")", "E_CALL"),
        ("panel(\"RSI\") { }", "E_SYNTAX"),
        (
            "panel(\"RSI\") { marker(close > open, \"표시\") }",
            "E_SYNTAX",
        ),
    ];
    for (line, code) in cases {
        let error = compile_error(&format!("on candle(1m) {{\n    {line}\n}}\n"));
        assert!(error.contains(code), "{line}: {error}");
    }
}

#[test]
fn stop_loss_shares_and_indicator_limits() {
    let strategy = |stop: &str, shares: &str| {
        format!(
            "guard {{ stop_loss = {stop} }}\non candle(1m) {{\n    if close > open {{ buy({shares}) }}\n}}\n"
        )
    };
    let indicators = |count: usize| {
        let lines = (0..count)
            .map(|index| format!("    a{index} = sma(close, {})\n", index + 1))
            .collect::<String>();
        format!("on candle(1m) {{\n{lines}}}\n")
    };
    let bars = "bar_close_time\topen\tclose\n60\t100\t100\n";
    run_source(&strategy("30%", "1만주"), bars);
    run_source(&indicators(100), bars);
    assert!(compile_error(&strategy("30.1%", "1주")).contains("E_GUARD"));
    assert!(compile_error(&strategy("3%", "10001주")).contains("E_LIMIT"));
    assert!(compile_error(&indicators(101)).contains("E_RESOURCE"));
}

#[test]
fn saved_module_cannot_bypass_limits() {
    let directory = Scratch::new();
    let bars = directory.write("bars.tsv", "bar_close_time\topen\tclose\n60\t100\t100\n");
    let too_many = format!(
        "ALCHEMY 1 1 0\nFIELD close\n{}OUTPUTS\n",
        "SMA 0 5\n".repeat(101)
    );
    let modules = [
        "ALCHEMY 1 1 990000\nOUTPUTS\n",
        "ALCHEMY 1 1 30000\nFLAG true\nOUTPUTS\nBUY 0 10001\n",
        &too_many,
    ];
    for module in modules {
        let module = directory.write("strategy.albc", module);
        let result = Command::new(VM).arg(module).arg(&bars).output().unwrap();
        assert_eq!(result.status.code(), Some(1));
        assert!(result.stdout.is_empty());
    }
}

#[test]
fn vi_and_sidecar_conditions() {
    let source = "on candle(1m) {
    signal recent = within(stock.vi.ended, 2m)
    signal quiet = not within(stock.vi.ended, 2m)
    signal halted = stock.vi.active
    signal selling_limited = market.sidecar.direction == \"sell\"
}
";
    let bars = "bar_close_time\tstock.vi.ended\tstock.vi.active\tmarket.sidecar.direction
60\tfalse\ttrue\t
120\ttrue\tfalse\t
180\tfalse\tfalse\tsell
240\tfalse\tfalse\t
300\t\tfalse\t
360\tfalse\tfalse\t
420\tfalse\tfalse\t
";
    // 1번 봉은 그 앞을 모르고, 5·6번 봉은 빈칸이 있어 "없었다"고 하지 않는다.
    assert_eq!(
        run_source(source, bars),
        "1\t60\tsignal\thalted
2\t120\tsignal\trecent
3\t180\tsignal\trecent
3\t180\tsignal\tselling_limited
4\t240\tsignal\tquiet
7\t420\tsignal\tquiet
"
    );
}

#[test]
fn events_only_work_inside_within() {
    let cases = [
        ("signal a = stock.vi.started", "E_TYPE"),
        ("signal a = stock.vi.started == stock.vi.ended", "E_UNIT"),
        ("signal a = within(stock.vi.started[1], 1m)", "E_HISTORY"),
        ("signal a = within(stock.vi.active, 10m)", "E_TYPE"),
        ("signal a = within(stock.vi.started, 10)", "E_UNIT"),
    ];
    for (line, code) in cases {
        let error = compile_error(&format!("on candle(1m) {{\n    {line}\n}}\n"));
        assert!(error.contains(code), "{line}: {error}");
    }
}

#[test]
fn supplier_source_and_module_replay_the_same_known_relationships() {
    use std::collections::BTreeMap;
    use std::fmt::Write;

    // 테스트에서만 두 시세와 관계 응답을 합친다. 미래의 봉이나 공시는 사용하지 않는다.
    let mut prices = BTreeMap::new();
    for row in include_str!("../../examples/supplier/000660.tsv")
        .lines()
        .skip(1)
    {
        let cells: Vec<_> = row.split('\t').collect();
        prices.insert(cells[1].parse::<i64>().unwrap(), (cells[5], cells[7]));
    }
    let mut snapshots = BTreeMap::new();
    for row in include_str!("../../examples/supplier/relations.jsonl").lines() {
        let data: serde_json::Value = serde_json::from_str(row).unwrap();
        if data["leader"] == "000660" {
            snapshots.insert(
                data["known_at"].as_i64().unwrap(),
                data["suppliers"].to_string(),
            );
        }
    }
    let mut rows = include_str!("../../examples/supplier/042700.tsv").lines();
    let mut input = format!(
        "{}\tleader.ticker\tleader.close\tleader.prev_day_close\tleader.suppliers\n",
        rows.next().unwrap()
    );
    for row in rows {
        let time = row.split('\t').nth(1).unwrap().parse::<i64>().unwrap();
        let (close, prev) = prices
            .range(..=time)
            .next_back()
            .map_or(("", ""), |(_, pair)| *pair);
        let suppliers = snapshots
            .range(..=time)
            .next_back()
            .map_or("null", |(_, list)| list.as_str());
        writeln!(input, "{row}\t000660\t{close}\t{prev}\t{suppliers}").unwrap();
    }
    let dir = Scratch::new();
    let bars = dir.write("bars.tsv", &input);
    let source = dir.write(
        "supplier.alc",
        include_str!("../../examples/supplier/supplier.alc"),
    );
    let module = dir.0.join("supplier.albc");
    stdout(compile(&source, &module));
    let expected =
        include_str!("../../examples/supplier/042700.expected.tsv").replace("\r\n", "\n");
    assert_eq!(replay(&source, &bars), expected);
    assert_eq!(replay(&module, &bars), expected);
}
