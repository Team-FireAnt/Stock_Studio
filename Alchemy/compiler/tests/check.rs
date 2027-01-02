//! 검사 결과의 모양과, 화면이 그대로 믿고 쓰는 자리와 봉 수(명세 4.10, 결정 R22·R23, 화면 명세 8.2).

use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

use alchemy_compiler::{check, compile, Card, CardValue};
use alchemy_module::json::Json;

fn cards(source: &str) -> Vec<Card> {
    compile(source)
        .unwrap_or_else(|error| panic!("{error:?}\n{source}"))
        .cards
}

/// 소스에서 카드의 값이 가리키는 글자.
fn slice<'s>(source: &'s str, value: &CardValue) -> &'s str {
    let (start, end) = (value.span.start, value.span.end);
    assert_eq!(start.line, end.line);
    let line = source.lines().nth(start.line - 1).unwrap();
    let find = |column: usize| {
        let mut places = line.char_indices().map(|(place, _)| place);
        places.nth(column - 1).unwrap_or(line.len())
    };
    &line[find(start.column)..find(end.column)]
}

#[test]
fn the_result_has_the_shape_of_the_spec() {
    // 명세 4.10의 예.
    assert_eq!(
        check("chart\non candle(5m) { draw(close) }"),
        concat!(
            r#"{"ok":true,"interval":"5m","errors":[],"kind":"chart","#,
            r#""required_fields":["bar_close_time","close"],"#,
            r#""requirements":{"leader":false,"relations":false,"ticks":false,"fills":false},"#,
            r#""leader":null,"warmup_bars":0,"warmup_capped":false,"warmup_from_day_start":false,"#,
            r#""cards":[],"unsupported_modes":[{"mode":"live","reason":"interval_unavailable"}]}"#
        )
    );
    let broken = check("on candle(1m) {\n    x = px\n}\n");
    assert_eq!(
        broken,
        concat!(
            r#"{"ok":false,"interval":null,"errors":[{"line":2,"column":9,"end_line":2,"end_column":11,"#,
            r#""type":"E_NAME","message":"정의되지 않은 이름입니다: px. 쓰기 전에 px = … 줄로 먼저 정의하세요."}],"#,
            r#""kind":null,"required_fields":[],"#,
            r#""requirements":{"leader":false,"relations":false,"ticks":false,"fills":false},"#,
            r#""leader":null,"warmup_bars":0,"warmup_capped":false,"warmup_from_day_start":false,"#,
            r#""cards":[],"unsupported_modes":[]}"#
        )
    );
}

#[test]
fn what_the_code_reads_is_listed() {
    let source = "leader = \"990010\"
guard { stop_loss = 3% }
on candle(1m) {
    if has(leader.suppliers, stock) and leader.close > leader.close[1] { buy(1주) }
    if close < last.close { sell(my.shares) }
}
";
    let text = check(source);
    let result = Json::parse(&text).unwrap();
    let requirements = result.get("requirements").unwrap();
    for (name, expected) in [
        ("leader", true),
        ("relations", true),
        ("ticks", false),
        ("fills", false),
    ] {
        let found = requirements.get(name).and_then(Json::as_bool);
        assert_eq!(found, Some(expected), "{name}");
    }
    let fields = result
        .get("required_fields")
        .and_then(Json::as_array)
        .unwrap();
    let fields = fields.iter().filter_map(Json::as_str).collect::<Vec<_>>();
    for name in [
        "bar_close_time",
        "open",
        "close",
        "prev_day_close",
        "stock.ticker",
        "leader.close",
        "leader.suppliers",
    ] {
        assert!(fields.contains(&name), "{name}: {fields:?}");
    }
    assert_eq!(
        result.get("warmup_from_day_start").and_then(Json::as_bool),
        Some(true)
    );
    let fills = check("on candle(1m) { draw(fill.buy_price) }");
    assert!(fills.contains(r#""fills":true"#), "{fills}");
}

#[test]
fn warm_up_bars_follow_the_table() {
    // X22와 명세 5.4의 표.
    for (expression, bars, is_capped) in [
        ("ema(close, 60)", 240, false),
        ("rsi(close, 14)", 112, false),
        ("sma(close[1], 3)", 3, false),
        ("ema(ema(close, 12) - ema(close, 26), 9)", 140, false),
        ("ema(close, 2000)", 8_000, false),
        ("ema(close, 2500)", 10_000, false),
        ("ema(close, 2501)", 10_000, true),
        ("rsi(close, 1250)", 10_000, false),
        ("rsi(close, 1251)", 10_000, true),
        ("close[10000]", 10_000, false),
        ("sma(close, 10000)", 9_999, false),
        ("sma(close[1], 10000)", 10_000, false),
        ("sma(close[2], 10000)", 10_000, true),
        ("close", 0, false),
        ("close[7]", 7, false),
        ("highest(high[1], 20)", 20, false),
        ("lowest(low, 20)", 19, false),
        ("stdev(close, 20)", 19, false),
        ("sma(close, 5001)", 5_000, false),
        ("sma(close, 5002)", 5_001, false),
    ] {
        let source = format!("on candle(1m) {{\n    draw({expression})\n}}\n");
        let warmup = compile(&source).unwrap().warmup;
        assert_eq!(
            (warmup.bars, warmup.is_capped),
            (bars, is_capped),
            "{expression}"
        );
        assert!(!warmup.from_day_start);
        let text = check(&source);
        let result = Json::parse(&text).unwrap();
        assert_eq!(
            result.get("warmup_bars").and_then(Json::as_integer),
            Some(i64::from(bars)),
            "{expression}"
        );
        assert_eq!(
            result.get("warmup_capped").and_then(Json::as_bool),
            Some(is_capped),
            "{expression}"
        );
    }
    // 교차는 앞 봉이 하나 더 필요하고, 사건은 분을 봉으로 바꿔 센다.
    for (minutes, test, bars) in [
        (1, "cross_up(sma(close, 5), sma(close, 20))", 20),
        (1, "within(stock.vi.started, 10m)", 10),
        (3, "within(stock.vi.started, 10m)", 4),
    ] {
        let source = format!("on candle({minutes}m) {{\n    signal x = {test}\n}}\n");
        assert_eq!(compile(&source).unwrap().warmup.bars, bars, "{test}");
    }
    for expression in ["last.close", "day.value / day.volume"] {
        let source = format!("on candle(1m) {{\n    draw({expression})\n}}\n");
        assert!(
            compile(&source).unwrap().warmup.from_day_start,
            "{expression}"
        );
    }
}

#[test]
fn cards_unfold_variables_and_point_at_their_numbers() {
    let source = "guard { stop_loss = 3% }
on candle(1m) {
    ma = sma(close[1], 20)
    busy = volume > sma(volume, 5) * 1.5
    if close > ma and busy { buy(10주) }
    if rsi(close, 14) > 70 or close < 80000KRW { sell(my.shares) }
    if within(stock.vi.started, 5m) and volume > 100shares { sell(1주) }
}
";
    let cards = cards(source);
    let shown = cards
        .iter()
        .map(|card| {
            let values = card.values.iter();
            let values = values
                .map(|value| format!("{}|{}", value.text, value.unit))
                .collect::<Vec<_>>();
            format!("{} {} [{}]", card.kind.name(), card.text, values.join(" "))
        })
        .collect::<Vec<_>>();
    assert_eq!(
        shown,
        [
            "buy close > sma(close[1], 20) [1| 20|]",
            "buy volume > sma(volume, 5) * 1.5 [5| 1.5|]",
            "sell rsi(close, 14) > 70 [14| 70|]",
            "sell close < 80000KRW [80000|KRW]",
            "sell within(stock.vi.started, 5m) [5|m]",
            "sell volume > 100shares [100|shares]",
            "stop_loss stop_loss = 3% [3|%]",
        ]
    );
    for card in &cards {
        // 화면은 카드의 글자에서 숫자와 단위를 순서대로 찾아 입력 칸으로 바꾼다.
        let mut rest = card.text.as_str();
        for value in &card.values {
            assert_eq!(slice(source, value), value.text, "{}", card.text);
            let shown = format!("{}{}", value.text, value.unit);
            let place = rest
                .find(&shown)
                .unwrap_or_else(|| panic!("{}: {shown}", card.text));
            rest = &rest[place + shown.len()..];
        }
    }
}

#[test]
fn replacing_a_number_in_place_changes_only_that_number() {
    let source = "guard { stop_loss = 3% }\non candle(1m) {\n    threshold = 1.5만원\n    if close > threshold { buy(10주) }\n}\n";
    let card = cards(source).remove(0);
    let value = &card.values[0];
    assert_eq!((slice(source, value), value.unit.as_str()), ("1.5", "만원"));
    let changed = source.replacen(slice(source, value), "2.5", 1);
    let card = cards(&changed).remove(0);
    assert_eq!(card.text, "close > 2.5만원");
}

#[test]
fn the_ways_to_run_depend_on_the_bars_and_the_data() {
    let modes = |minutes: u16, body: &str| {
        let text = check(&format!("on candle({minutes}m) {{\n    {body}\n}}\n"));
        let result = Json::parse(&text).unwrap();
        let modes = result.get("unsupported_modes").and_then(Json::as_array);
        let modes = modes.unwrap().iter().map(|mode| {
            let read = |name: &str| mode.get(name).and_then(Json::as_str).unwrap().to_owned();
            format!("{} {}", read("mode"), read("reason"))
        });
        modes.collect::<Vec<_>>()
    };
    assert!(modes(1, "draw(close)").is_empty());
    for minutes in [5, 15, 30, 60] {
        assert_eq!(modes(minutes, "draw(close)"), ["live interval_unavailable"]);
    }
    assert_eq!(
        modes(7, "draw(close)"),
        ["backtest interval_unavailable", "live interval_unavailable"]
    );
    assert_eq!(
        modes(1, "signal x = stock.vi.active"),
        [
            "browser field_unavailable",
            "backtest field_unavailable",
            "live field_unavailable"
        ]
    );
}

fn examples() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../examples")
}

#[test]
fn every_example_passes_and_matches_the_list() {
    let text = fs::read_to_string(examples().join("index.json")).unwrap();
    let list = Json::parse(&text).unwrap();
    let list = list.as_array().unwrap();
    assert_eq!(list.len(), 11);
    let mut listed = Vec::new();
    for entry in list {
        let read = |name: &str| entry.get(name).and_then(Json::as_str).unwrap();
        let file = read("file");
        assert_eq!(file, format!("{}.alc", read("id")));
        let source = fs::read_to_string(examples().join(file)).unwrap();
        let compiled = compile(&source).unwrap_or_else(|error| panic!("{file}: {error:?}"));
        assert_eq!(compiled.module.kind.name(), read("kind"), "{file}");
        // 이름과 설명은 소스 바깥의 목록에 둔다. 소스의 첫 줄은 실행 종류다.
        assert_eq!(source.lines().next(), Some(read("kind")), "{file}");
        assert!(!read("name").is_empty());
        assert!(!read("description").is_empty());
        listed.push(file.to_owned());
    }
    let mut files = fs::read_dir(examples())
        .unwrap()
        .map(|entry| entry.unwrap().file_name().into_string().unwrap())
        .filter(|name| name.ends_with(".alc"))
        .collect::<Vec<_>>();
    files.sort();
    // 파일 이름 순서가 곧 보여 주는 순서다.
    assert_eq!(files, listed);
}

fn run(arguments: &[&str], input: Option<&str>) -> (Option<i32>, String, String) {
    let mut command = Command::new(env!("CARGO_BIN_EXE_alchemy-compiler"));
    command
        .args(arguments)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    let mut child = command.spawn().unwrap();
    if let Some(input) = input {
        use std::io::Write;
        child
            .stdin
            .take()
            .unwrap()
            .write_all(input.as_bytes())
            .unwrap();
    }
    let output = child.wait_with_output().unwrap();
    let text = |bytes: Vec<u8>| String::from_utf8(bytes).unwrap();
    (
        output.status.code(),
        text(output.stdout),
        text(output.stderr),
    )
}

#[test]
fn the_command_answers_with_its_exit_code() {
    let folder = std::env::temp_dir().join(format!("alchemy-check-{}", std::process::id()));
    fs::create_dir_all(&folder).unwrap();
    let write = |name: &str, content: &str| {
        let path = folder.join(name);
        fs::write(&path, content).unwrap();
        path.into_os_string().into_string().unwrap()
    };
    let (source, broken) = (
        "on candle(1m) {\n    draw(close)\n}\n",
        "on candle(1m) {\n    draw(x)\n}\n",
    );
    let (good, bad) = (write("good.alc", source), write("bad.alc", broken));
    let output = write("out.albc", "앞에 있던 것");

    assert_eq!(
        run(&["check", &good], None),
        (Some(0), "OK\n".into(), String::new())
    );
    let (code, stdout, stderr) = run(&["check", &bad], None);
    assert_eq!((code, stdout.as_str()), (Some(1), ""));
    assert!(stderr.contains("bad.alc:2:10 E_NAME"), "{stderr}");

    // JSON은 검사에 걸려도 표준 출력에 한 줄로 나온다. 파일로 주나 표준 입력으로 주나 같다.
    for (path, content, code) in [(&good, source, 0), (&bad, broken, 1)] {
        let expected = (Some(code), check(content) + "\n", String::new());
        assert_eq!(run(&["check", "--json", path], None), expected);
        assert_eq!(run(&["check", "--json", "-"], Some(content)), expected);
    }

    // 검사 가능한 소스라도 모듈에 없는 동작을 내보내거나 기존 출력 파일을 덮어쓰면 안 된다.
    for text in [
        "on candle(1m) { draw(volume vs volume[1]) }",
        "leader = \"990010\"\non candle(1m) { draw(leader.last.close) }",
    ] {
        let json = check(text);
        assert!(json.contains(r#""ok":true"#), "{json}");
        assert!(json.contains("field_unavailable"), "{json}");
        assert_eq!(
            run(&["check", "--json", "-"], Some(text)),
            (Some(0), json + "\n", String::new())
        );
        assert_eq!(run(&["check", "-"], Some(text)).0, Some(0));
        for args in [&["disasm", "-"][..], &["compile", "-", "-o", &output]] {
            let (code, stdout, stderr) = run(args, Some(text));
            assert_eq!((code, stdout.as_str()), (Some(1), ""));
            assert!(stderr.contains("E_UNSUPPORTED"), "{stderr}");
            assert_eq!(fs::read_to_string(&output).unwrap(), "앞에 있던 것");
        }
    }

    // 컴파일에 실패하면 앞에 저장한 모듈을 지우지 않는다.
    assert_eq!(run(&["compile", &bad, "-o", &output], None).0, Some(1));
    assert_eq!(fs::read_to_string(&output).unwrap(), "앞에 있던 것");
    assert_eq!(run(&["compile", &good, "-o", &output], None).0, Some(0));
    let (_, disassembly, _) = run(&["disasm", &good], None);
    assert_eq!(fs::read_to_string(&output).unwrap(), disassembly);

    for arguments in [&["check"][..], &["run", &good], &[], &["check", "--json"]] {
        let (code, stdout, stderr) = run(arguments, None);
        assert_eq!((code, stdout.as_str()), (Some(2), ""), "{arguments:?}");
        assert!(stderr.starts_with("사용법"), "{stderr}");
    }
    let (code, _, stderr) = run(&["check", "없는-파일.alc"], None);
    assert_eq!(code, Some(1));
    assert!(stderr.contains("소스를 읽지 못했습니다"), "{stderr}");
    fs::remove_dir_all(&folder).unwrap();
}

#[test]
fn stock_list_works_for_every_command_without_guessing() {
    let folder = std::env::temp_dir().join(format!("alchemy-leader-{}", std::process::id()));
    fs::create_dir_all(&folder).unwrap();
    let file = folder.join("stocks.json");
    let output = folder.join("leader.albc");
    let path = file.to_str().unwrap();
    let target = output.to_str().unwrap();
    fs::write(&file, r#"{"stocks":[{"code":"005930","name":"삼성전자"}]}"#).unwrap();
    let input = "leader = \"삼성전자\" // 주석을 유지한다\non candle(1m) { draw(leader.close) }\n";
    let saved = input.replace("삼성전자", "005930");
    let expected = compile(&saved).unwrap().module.to_text();
    assert_eq!(
        run(&["--stocks", path, "resolve", "-"], Some(input)),
        (Some(0), saved, String::new())
    );
    assert_eq!(
        run(&["check", "--stocks", path, "-"], Some(input)),
        (Some(0), "OK\n".into(), String::new())
    );
    let (code, json, err) = run(&["check", "--json", "-", "--stocks", path], Some(input));
    assert_eq!(code, Some(0), "{err}");
    assert!(json.contains(r#""leader":{"code":"005930""#), "{json}");
    assert_eq!(
        run(&["disasm", "--stocks", path, "-"], Some(input)),
        (Some(0), expected.clone(), String::new())
    );
    let args = ["compile", "--stocks", path, "-", "-o", target];
    assert_eq!(run(&args, Some(input)).0, Some(0));
    assert_eq!(fs::read_to_string(&output).unwrap(), expected);
    let partial = input.replace("삼성전자", "삼성");
    let (exit, _, err) = run(&args, Some(&partial));
    assert_eq!(exit, Some(1));
    assert!(err.contains("E_LEADER"), "{err}");
    assert_eq!(fs::read_to_string(&output).unwrap(), expected);
    fs::write(&file, "{}").unwrap();
    assert_eq!(run(&args, Some(input)).0, Some(1));
    assert_eq!(fs::read_to_string(&output).unwrap(), expected);
    fs::remove_file(file).unwrap();
    fs::remove_file(output).unwrap();
    fs::remove_dir(folder).unwrap();
}
