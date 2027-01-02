//! 명세의 인수 사례 가운데 소스 검사만으로 판정할 수 있는 것(13.4의 L·V05, 13.10의 X01·X11·X20, 13.11의 S-01·S-05).

use alchemy_compiler::{compile, Compiled, Diagnostic};
use alchemy_module::{Module, StrategyKind};

fn compiled(source: &str) -> Compiled {
    compile(source).unwrap_or_else(|error| panic!("{error:?}\n{source}"))
}

fn module_text(source: &str) -> String {
    compiled(source).module.to_text()
}

fn error(source: &str) -> Diagnostic {
    match compile(source) {
        Ok(_) => panic!("통과하면 안 되는 소스다\n{source}"),
        Err(error) => error,
    }
}

fn error_code(source: &str) -> &'static str {
    error(source).code
}

/// `on candle(1m)` 안에 한 줄을 넣는다.
fn in_block(line: &str) -> String {
    format!("on candle(1m) {{\n    {line}\n}}\n")
}

/// 손절이 있는 전략 안에 한 줄을 넣는다.
fn in_trade(line: &str) -> String {
    format!("stop_loss = 3%\n{}", in_block(line))
}

#[test]
fn the_disassembly_of_the_first_signal_matches_the_spec() {
    // 명세 4.2의 기준 결과.
    let source = "on bar_close(1m) {
    prior_avg_close = sma(close[1], 3)
    signal above_avg_close = close > prior_avg_close
    draw(prior_avg_close)
}";
    let expected = "ALCHEMY 1 1 0
FIELD close
NUM 1000000
LAG 0 1
NUM 3000000
SMA 2 3
FIELD close
GT 5 4
OUTPUTS
EVAL 4
SIGNAL x61626f76655f6176675f636c6f7365 6
PLOT x7072696f725f6176675f636c6f7365 4
LABEL 4 WON x
LABEL 6 WON x636c6f7365203e207072696f725f6176675f636c6f7365
";
    assert_eq!(module_text(source), expected);
}

#[test]
fn both_spellings_of_a_bar_and_of_shares_mean_the_same() {
    // L01
    let korean = in_trade("if close > open { buy(10주) }");
    let english = korean
        .replace("candle", "bar_close")
        .replace("10주", "10shares");
    assert_eq!(module_text(&korean), module_text(&english));
}

#[test]
fn korean_multipliers_require_an_explicit_unit() {
    for literal in ["5천", "1만", "2만", "3만", "100만", "5천만", "1.5억"] {
        let issue = error(&in_block(&format!("x = {literal}")));
        assert_eq!(issue.code, "E_LITERAL", "{literal}");
        assert_eq!((issue.span.start.line, issue.span.start.column), (2, 9));
        assert_eq!(issue.span.end.column, 9 + literal.chars().count());
        for unit in ["원", "주"] {
            let corrected = format!("{literal}{unit}");
            assert!(issue.message.contains(&corrected), "{}", issue.message);
            compiled(&in_block(&format!("x = {corrected}")));
        }
    }
    for line in [
        "signal a = close > 3만",
        "signal a = volume > 3만",
        "if close > open { buy(1만) }",
        "x = 3만 원",
        "x = 3만KRW",
        "x = 3만shares",
    ] {
        assert_eq!(error_code(&in_trade(line)), "E_LITERAL", "{line}");
    }
    compiled(&in_block(
        "signal a = close > 3만원 and volume > 3만주 // 3만",
    ));
    compiled(&in_trade("if close > open { buy(1만주) }"));
}

#[test]
fn units_that_do_not_fit_are_refused() {
    // L02
    assert_eq!(error_code(&in_block("x = close + 1주")), "E_UNIT");
    compiled(&in_block("x = close + 1원"));
    // L03
    assert_eq!(error_code(&in_block("x = sma(close, 5m)")), "E_UNIT");
    assert_eq!(error_code(&in_block("x = sma(close, 0)")), "E_WINDOW");
    for (line, code) in [
        ("x = close / open > 1.02", "E_UNIT"),
        ("x = close > volume", "E_UNIT"),
        ("x = close * close", "E_UNIT"),
        ("x = close > 100", "E_UNIT"),
        ("x = close + open > value", "E_UNIT"),
        ("x = close and open", "E_UNIT"),
        ("x = true + 1", "E_UNIT"),
        ("x = stock.code > \"990010\"", "E_UNIT"),
        ("x = not close", "E_TYPE"),
        ("x = -true", "E_TYPE"),
        ("signal x = stock.vi.started", "E_TYPE"),
        ("x = has(leader.suppliers, stock)", "E_LEADER"),
    ] {
        let source = in_block(line);
        assert_eq!(error_code(&source), code, "{line}");
    }
    for line in [
        "x = close * 1.01",
        "x = close - open > 100원",
        "x = close / open > 102%",
        "x = (close - open) / open > 3%",
        "x = value / volume > close",
        "x = close > 1억원 / 10000",
        "x = volume > sma(volume, 20) * 1.5",
        "x = close vs last.close >= 3%",
        "x = bar.start < bar.end",
        "x = stock.code == \"990010\"",
    ] {
        compiled(&in_block(line));
    }
}

#[test]
fn every_window_checks_its_own_bar_limit() {
    // X10. 한도는 각 창에 적용한다. 중첩된 식의 준비 봉 수는 따로 계산한다.
    for name in ["sma", "ema", "rsi", "highest", "lowest", "stdev"] {
        let source = |n: &str| in_block(&format!("x = {name}(close, {n})"));
        compiled(&source("10000"));
        compiled(&source("9999 + 1"));
        for n in ["10001", "65535", "10000 + 1"] {
            let issue = error(&source(n));
            assert_eq!(issue.code, "E_WINDOW", "{name} {n}");
            assert!(issue.message.contains(name) && issue.message.contains("10000"));
        }
        assert_eq!(error_code(&source("10001m")), "E_UNIT");
    }
    compiled(&in_block("x = sma(ema(close, 10000), 10000)"));
    compiled(&in_block("x = stdev(close, 2)"));
    assert_eq!(error_code(&in_block("x = stdev(close, 1)")), "E_WINDOW");
    assert_eq!(
        error_code(&in_block("n = 10001\nx = sma(close, n)")),
        "E_WINDOW"
    );
}

#[test]
fn history_reaches_back_but_never_forward() {
    // L04
    for index in [
        "-1", "10001", "65535", "65536", "9999 + 2", "volume", "1.5", "1m",
    ] {
        let source = in_block(&format!("x = close[{index}]"));
        assert_eq!(error_code(&source), "E_HISTORY", "{index}");
    }
    compiled(&in_block("x = close[0]"));
    compiled(&in_block("x = close[10000]"));
    compiled(&in_block("n = 10000\nx = close[n]"));
    compiled(&in_block("x = sma(close, 10000)[10000]"));
    let issue = error(&in_block("n = 10001\nx = close[n]"));
    assert_eq!(issue.code, "E_HISTORY");
    assert_eq!(issue.span.start.line, 3);
    assert!(issue.message.contains("10000"));
}

#[test]
fn minute_arguments_are_independent_of_the_bar_limit() {
    for duration in ["10001m", "65535m"] {
        compiled(&format!("on candle({duration}) {{ draw(close) }}"));
        compiled(&in_block(&format!(
            "signal vi = within(stock.vi.started, {duration})"
        )));
        compiled(&in_trade(&format!(
            "if close > open {{ buy(1주, close, {duration}) }}"
        )));
    }
}

#[test]
fn buying_needs_a_stop_loss_within_the_limit() {
    // L05, S-01
    let with_stop_loss = |stop_loss: &str| {
        let guard = format!("stop_loss = {stop_loss}\n");
        format!("{guard}{}", in_block("if close > open { buy(1주) }"))
    };
    let without = in_block("if close > open { buy(1주) }");
    assert_eq!(error_code(&without), "E_GUARD");
    for stop_loss in ["0%", "-3%", "31%", "30.0001%", "3", "3원", "close / open"] {
        let source = with_stop_loss(stop_loss);
        assert_eq!(error_code(&source), "E_GUARD", "{stop_loss}");
    }
    for stop_loss in ["0.0001%", "3%", "30%"] {
        compiled(&with_stop_loss(stop_loss));
    }
    // 팔기만 하는 전략에는 없어도 된다.
    compiled(&in_block("if close < open { sell(my.shares) }"));
}

#[test]
fn names_must_start_with_an_ascii_letter() {
    // LEX-27. 밑줄로 시작하면 이름 전체가 아니라 첫 글자만 가리킨다.
    for line in [
        "_price = close",
        "_ = true",
        "signal _ready = true",
        "draw(_ma20)",
        "x = my._shares",
        "x = _sma(close, 20)",
    ] {
        let issue = error(&in_block(line));
        let column = 5 + line.find('_').unwrap();
        assert_eq!(issue.code, "E_LEX", "{line}");
        assert_eq!(
            (issue.span.start.line, issue.span.start.column),
            (2, column)
        );
        assert_eq!(
            (issue.span.end.line, issue.span.end.column),
            (2, column + 1)
        );
        assert!(issue.message.contains("영문자"), "{line}");
    }
    compiled(&in_block(
        "Avg_20 = sma(close, 20)\nsignal ready_ = close > Avg_20",
    ));
    compiled(&in_block(r#"mark(close > open, "_price") // _note"#));
}

#[test]
fn non_ascii_names_fail_at_the_source_character() {
    let decomposed = "\u{1111}\u{1167}\u{11bc}\u{1100}\u{1172}\u{11ab}";
    for name in [decomposed, "평균", "avg가격"] {
        let plain = in_block(&format!("{name} = sma(close, 3)"));
        let windows = format!("\u{feff}{}", plain.replace('\n', "\r\n"));
        assert_eq!(error(&plain), error(&windows));
        let at = error(&plain);
        assert_eq!(at.code, "E_LEX");
        assert_eq!(
            at.span.start.column,
            if name.starts_with("avg") { 8 } else { 5 }
        );
    }
    let plain = in_block("ma = sma(close, 3)\n    x = ma + 1주");
    let windows = format!("\u{feff}{}", plain.replace('\n', "\r\n"));
    assert_eq!(error(&plain), error(&windows));
    let start = error(&windows).span.start;
    assert_eq!((start.line, start.column), (3, 12));
}

#[test]
fn a_hundred_indicators_fit_and_one_more_does_not() {
    // V05
    let source = |count: usize| {
        let lines = (1..=count)
            .map(|size| format!("    v{size} = sma(close, {size})\n"))
            .collect::<String>();
        format!("on candle(1m) {{\n{lines}}}\n")
    };
    compiled(&source(100));
    assert_eq!(error_code(&source(101)), "E_RESOURCE");
}

#[test]
fn limits_hold_in_the_source_and_in_a_saved_module() {
    // S-05. 저장한 모듈을 손으로 고쳐도 소스에서 막은 것을 지나갈 수 없다.
    let source = in_trade("if close > sma(close[7], 9) { buy(10000주) }");
    let text = module_text(&source);
    Module::load(&text).unwrap();
    for (line, code, from, to) in [
        (
            "if close > open { buy(10001주) }",
            "E_LIMIT",
            " 10000\n",
            " 10001\n",
        ),
        (
            "x = sma(close, 65536)",
            "E_WINDOW",
            "SMA 4 9",
            "SMA 4 65536",
        ),
        ("x = sma(close, 0)", "E_WINDOW", "SMA 4 9", "SMA 4 0"),
        ("x = close[65536]", "E_HISTORY", "LAG 2 7", "LAG 2 65536"),
    ] {
        assert_eq!(error_code(&in_trade(line)), code, "{line}");
        assert!(text.contains(from), "{from}\n{text}");
        assert!(Module::load(&text.replace(from, to)).is_err(), "{to}");
    }
    // 손절이 없는 매수와 상한을 넘는 손절.
    let (header, _) = text.split_once('\n').unwrap();
    let (rest, stop_loss) = header.rsplit_once(' ').unwrap();
    assert_eq!(stop_loss, "30000");
    for broken in ["0", "300001"] {
        let changed = text.replacen(header, &format!("{rest} {broken}"), 1);
        assert!(Module::load(&changed).is_err(), "{broken}");
    }
}

#[test]
fn a_standard_deviation_needs_two_bars() {
    // X01의 첫 판정.
    assert_eq!(error_code(&in_block("x = stdev(close, 1)")), "E_WINDOW");
    assert_eq!(error_code(&in_block("x = stdev(close, 3m)")), "E_UNIT");
    assert_eq!(error_code(&in_block("x = stdev(close)")), "E_ARITY");
    compiled(&in_block("x = sma(close, 20) + 2 * stdev(close, 20)"));
    compiled(&in_block("x = stdev(volume, 2) > 10주"));
}

#[test]
fn line_comment_contents_do_not_change_the_module() {
    // LEX-16, X11. 줄 전체, 식 중간, 코드 뒤, 파일 끝의 주석을 모두 건너뛴다.
    // draw의 자동 이름에는 줄과 칸이 들어가므로 주석만 지우고 줄바꿈은 유지한다.
    let plain = "\non candle(1m) {\n    draw(close vs\n        last.close)\n}";
    let annotated = r#"// 전일 종가 대비 등락률
on candle(1m) {
    draw(close vs // previous close와 비교 → 등락률 📈
        last.close) // 한글 + English, buy(10주) "매수"
} // 끝"#;
    let expected = module_text(plain);
    assert_eq!(module_text(annotated), expected);
    assert_eq!(module_text(&annotated.replace('\n', "\r\n")), expected);
    assert_eq!(
        module_text(&format!(
            "{plain}// café\t株価 ≥ 0% 🧪\u{200b} ㄱ ㅎ \u{1112}\u{1161}\u{11ab}"
        )),
        expected
    );
}

#[test]
fn comment_markers_in_strings_and_errors_on_the_next_line_are_checked() {
    let quoted = error(&in_block(r#"mark(true, "// 한글")"#));
    assert_eq!(quoted.code, "E_LEX");
    assert!(quoted.message.contains("따옴표"));

    let next_line = error(&in_block("// 종가 ≥ 평균 🚀\n    _price = close"));
    assert_eq!(next_line.code, "E_LEX");
    assert_eq!(
        (next_line.span.start.line, next_line.span.start.column),
        (3, 5)
    );
}

#[test]
fn the_kind_follows_the_code_and_not_the_comments() {
    // X11, R08
    let kind = |source: &str| compiled(source).module.kind;
    let comment = in_block("draw(close) // buy(10shares), sell, guard, my");
    assert_eq!(kind(&comment), StrategyKind::Chart);
    let text = in_block("mark(close > open, \"buy(1shares)\")");
    assert_eq!(kind(&text), StrategyKind::Chart);
    let mixed = in_block("draw(close)\n    if close < open { sell(1주) }");
    assert_eq!(kind(&mixed), StrategyKind::Trade);
    assert_eq!(
        kind("stop_loss = 3%\non candle(1m) {\n    draw(close)\n}\n"),
        StrategyKind::Trade
    );
    assert_eq!(kind(&in_block("draw(my.shares)")), StrategyKind::Trade);
    // 첫 줄에 적으면 그대로 따른다.
    let named = |name: &str, source: &str| format!("{name}\n{source}");
    assert_eq!(kind(&named("chart", &comment)), StrategyKind::Chart);
    assert_eq!(kind(&named("trade", &comment)), StrategyKind::Trade);
    assert_eq!(
        kind(&named("\n// description\ntrade", &mixed)),
        StrategyKind::Trade
    );

    for source in [
        named("chart", &mixed),
        named("chart", &in_block("if false { sell(1주) }")),
        named("chart", &in_block("draw(my.shares)")),
        named(
            "chart",
            "stop_loss = 3%\non candle(1m) {\n    draw(close)\n}\n",
        ),
    ] {
        assert_eq!(error_code(&source), "E_KIND", "{source}");
    }
}

#[test]
fn a_leader_is_declared_once_with_a_stock_code() {
    // X20, R20
    let body = in_block("signal x = leader.close > leader.close[1]");
    let declared = compiled(&format!("leader = \"990010\"\n{body}"));
    let leader = declared.leader.unwrap();
    assert_eq!(leader.code, "990010");
    let (start, end) = (leader.span.start, leader.span.end);
    assert_eq!(
        (start.line, start.column, end.line, end.column),
        (1, 10, 1, 18)
    );
    assert_eq!(declared.module.leader.as_deref(), Some("990010"));

    assert_eq!(error_code(&body), "E_LEADER");
    let twice = format!("leader = \"990010\"\nleader = \"990020\"\n{body}");
    assert_eq!(error_code(&twice), "E_LEADER");
    let named = error(&format!("leader = \"FAKE\"\n{body}"));
    assert_eq!(named.code, "E_LEADER");
    assert_eq!((named.span.start.column, named.span.end.column), (10, 16));

    // 순서는 종류, 기준 종목, 손절이다.
    compiled(&format!(
        "trade\nleader = \"990010\"\nstop_loss = 3%\n{body}"
    ));
    let late = format!("stop_loss = 3%\nleader = \"990010\"\n{body}");
    assert_eq!(error_code(&late), "E_LEADER");
    assert_eq!(error_code(&in_block("leader = \"990010\"")), "E_NAME");
}

#[test]
fn only_the_quoted_leader_value_accepts_a_korean_name() {
    let unquoted = error("leader = 삼성전자\non candle(1m) { draw(close) }");
    assert_eq!(unquoted.code, "E_LEX");
    assert_eq!(unquoted.span.start.column, 10);

    for line in [
        r#"mark(true, "삼성전자")"#,
        r#"label = "삼성전자""#,
        "draw(leader.공급사)",
    ] {
        let source = format!("leader = \"990010\"\n{}", in_block(line));
        let issue = error(&source);
        let column = 5 + line.chars().position(|c| !c.is_ascii()).unwrap();
        assert_eq!(issue.code, "E_LEX", "{line}");
        assert_eq!(
            (issue.span.start.line, issue.span.start.column),
            (3, column)
        );
        assert_eq!(issue.span.end.column, column + 1);
    }
}

#[test]
fn fills_are_read_only_by_a_chart() {
    // R21
    let body = in_block("mark(fill.buy_qty > 0주, \"Buy\", \"red\", \"up\", fill.buy_price)");
    let chart = compiled(&body);
    assert_eq!(chart.module.kind, StrategyKind::Chart);
    assert_eq!(chart.module.version, 2);
    assert_eq!(error_code(&format!("trade\n{body}")), "E_KIND");
    let mixed = in_trade("if fill.sell_qty > 0주 { buy(1주) }");
    assert_eq!(error_code(&mixed), "E_KIND");
}

#[test]
fn a_limit_order_takes_a_price_and_minutes() {
    // R19
    for line in [
        "if close > open { buy(10주, close) }",
        "if close > open { buy(10주, close - 100원, 5m) }",
        "if close > open { buy(10주, 70000원, 5m) }",
        "if close < open { sell(my.shares / 2, high, 30m) }",
    ] {
        assert_eq!(compiled(&in_trade(line)).module.version, 2, "{line}");
    }
    for (line, code) in [
        ("if close > open { buy(10주, volume) }", "E_UNIT"),
        ("if close > open { buy(10주, 100) }", "E_UNIT"),
        ("if close > open { buy(10주, close, 5) }", "E_UNIT"),
        ("if close > open { buy(10주, close, 0m) }", "E_UNIT"),
        ("if close > open { buy(10주, close, 5m, 1) }", "E_CALL"),
        ("if close > open { buy() }", "E_CALL"),
    ] {
        assert_eq!(error_code(&in_trade(line)), code, "{line}");
    }
}

#[test]
fn settings_are_top_level_and_guard_is_a_regular_name() {
    let body = in_block("if close > open { buy(1주) }");
    let source =
        format!("trade\nleader = \"990010\"\nstop_loss = 3% // 손절\n\nmax_buys = 2\n{body}");
    let module = compiled(&source).module;
    assert_eq!(module.max_buys, 2);
    assert_eq!(module.stop_loss, Some(30_000));
    let old = error(&format!("guard {{ stop_loss = 3% }}\n{body}"));
    assert_eq!(old.code, "E_SYNTAX");
    assert!(old.message.contains("stop_loss"));
    let missing = error(&body);
    assert_eq!(missing.code, "E_GUARD");
    assert!(missing.message.contains("stop_loss = 3%"));
    assert!(!missing.message.contains("guard"));
    compiled(&in_block("guard = close > open\n    signal rising = guard"));
    compiled(&in_block("if close < open { sell(1주) }"));
}

#[test]
fn max_buys_does_not_replace_stop_loss() {
    for settings in [" max_buys = 3 ", "\n    max_buys = 3\n"] {
        let source = format!("{settings}\n{}", in_block("draw(close)"));
        let problem = error(&source);
        assert_eq!(problem.code, "E_SYNTAX");
        assert!(problem.message.contains("stop_loss"));
    }
    for name in [
        "max_buys",
        "signal max_buys",
        "stop_loss",
        "signal stop_loss",
    ] {
        assert_eq!(error_code(&in_block(&format!("{name} = true"))), "E_NAME");
    }
    for limit in [1, 10] {
        let source = format!(
            "trade\nmax_buys = {limit}\nstop_loss = 3%\non candle(1m) {{\n    if close > open {{ buy(1주) }}\n    if my.ratio >= 3% {{ sell(half) }}\n}}"
        );
        let module = compiled(&source).module;
        assert_eq!(module.max_buys, limit);
        assert_eq!(Module::load(&module.to_text()).unwrap(), module);
    }
}

#[test]
fn max_buys_sets_how_many_times_a_stock_is_bought() {
    let with_settings =
        |guard: &str| format!("{guard}\n{}", in_block("if close > open { buy(1주) }"));
    for guard in [
        "\n    stop_loss = 3%\n    max_buys = 3\n",
        "\n    max_buys = 1 + 2\n    stop_loss = 3%\n",
    ] {
        let module = compile(&with_settings(guard)).unwrap().module;
        assert_eq!(module.max_buys, 3, "{guard}");
        // 버전 1에는 횟수를 적을 자리가 없다.
        assert!(module.to_text().starts_with("ALCHEMY 2 trade 1 30000 3\n"));
        assert_eq!(Module::load(&module.to_text()).unwrap(), module);
    }
    // 적지 않으면 예전 코드와 모듈까지 같다.
    let module = compile(&with_settings(" stop_loss = 3% ")).unwrap().module;
    assert_eq!((module.version, module.max_buys), (1, 1));

    for (guard, code) in [
        ("\n    stop_loss = 3%\n    max_buys = 0\n", "E_GUARD"),
        ("\n    stop_loss = 3%\n    max_buys = 11\n", "E_GUARD"),
        ("\n    stop_loss = 3%\n    max_buys = 1.5\n", "E_GUARD"),
        ("\n    stop_loss = 3%\n    max_buys = 3주\n", "E_GUARD"),
        (
            "\n    stop_loss = 3%\n    max_buys = 2\n    max_buys = 3\n",
            "E_GUARD",
        ),
        ("\n    max_buys = 2\n", "E_SYNTAX"),
        (" stop_loss = 3% max_buys = 2 ", "E_SYNTAX"),
        ("stop_loss = 3%\nstop_loss = 2%", "E_GUARD"),
    ] {
        assert_eq!(error_code(&with_settings(guard)), code, "{guard}");
    }
}

#[test]
fn features_that_are_only_proposed_say_so() {
    // 제안이나 미정인 문법은 만들지 않았다. 조용히 다르게 동작하지 않고 까닭을 말해야 한다.
    for (source, code, reason) in [
        (
            in_trade("if close > open { buy(100만원) }"),
            "E_UNIT",
            "금액으로 사는 주문은 아직 지원하지 않습니다",
        ),
        (
            in_trade("if close > open { buy_max() }"),
            "E_NAME",
            "아직 지원하지 않습니다",
        ),
        (
            "on tick {\n    draw(close)\n}\n".into(),
            "E_SYNTAX",
            "체결마다",
        ),
        (
            format!(
                "leader = \"990010\"\n{}",
                in_block("signal x = within(leader.contract.signed, 10m)")
            ),
            "E_NAME",
            "공급계약 사건은 아직 지원하지 않습니다",
        ),
    ] {
        let error = error(&source);
        assert_eq!(error.code, code, "{source}");
        assert!(error.message.contains(reason), "{}", error.message);
    }
}
