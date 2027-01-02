//! Alchemy v0.5 소스 규칙(명세 13.12).
use alchemy_compiler::compile;

#[test]
fn reserved_names_point_to_the_declaration() {
    for name in ["half", "all", "vs", "my", "last", "day", "bar"] {
        for prefix in ["", "signal "] {
            let source = format!("on candle(1m) {{\n    {prefix}{name} = true\n}}");
            let err = compile(&source).err().unwrap();
            assert_eq!(err.code, "E_NAME");
            assert_eq!(
                (err.span.start.line, err.span.start.column),
                (2, 5 + prefix.len())
            );
            assert!(err.message.contains(name));
        }
    }
    assert!(compile("on candle(1m) { half_size = 1주 }").is_ok());
    let source = "on candle(1m) { half = 1주\nif true { sell(half) } }";
    assert_eq!(compile(source).err().unwrap().code, "E_NAME");
}

#[test]
fn ratio_compares_only_with_a_ratio_or_proven_zero() {
    for op in ["==", "!=", "<", "<=", ">", ">="] {
        for input in ["3%", "0", "1 - 1", "3", "0.03", "rsi(close, 2)"] {
            for operand in [input, "target"] {
                for (a, b) in [("3%", operand), (operand, "3%")] {
                    let source = format!(
                        "on candle(1m) {{ target = {input}\n signal check = {a} {op} {b} }}"
                    );
                    let result = compile(&source);
                    if matches!(input, "3%" | "0" | "1 - 1") {
                        result.unwrap();
                    } else {
                        let error = result.unwrap_err();
                        assert_eq!(error.code, "E_UNIT", "{source}");
                        assert!(error.message.contains('%'), "{source}");
                    }
                }
            }
        }
    }
}

#[test]
fn sell_shortcuts_only_replace_the_quantity() {
    for (short, expanded) in [("all", "my.shares"), ("half", "my.shares / 2")] {
        for limit in ["", ", close", ", close, 5m"] {
            let plan = |qty: &str| {
                compile(&format!(
                    "on candle(1m) {{ if close > open {{ sell({qty}{limit}) }} }}"
                ))
                .unwrap()
                .module
                .to_text()
            };
            assert_eq!(plan(short), plan(expanded));
        }
        let buy =
            format!("guard {{ stop_loss = 3% }}\non candle(1m) {{ if true {{ buy({short}) }} }}");
        assert_eq!(compile(&buy).unwrap_err().code, "E_UNIT");
    }
}

#[test]
fn source_fields_are_distinct_from_wire_names() {
    let fields = |expr: &str| {
        compile(&format!(
            "leader = \"990010\"\non candle(1m) {{ x = {expr} }}"
        ))
        .map(|c| c.module.required_columns())
    };
    for (expr, column) in [
        ("last.close", "prev_day_close"),
        ("value", "traded_value"),
        ("day.value", "day_traded_value"),
        ("stock.code", "stock.ticker"),
    ] {
        assert!(fields(expr).unwrap().contains(column));
        assert_eq!(fields(column).unwrap_err().code, "E_NAME");
    }
    assert_eq!(
        compile("on candle(1m) { value = close }").unwrap_err().code,
        "E_NAME"
    );
    assert_eq!(
        fields("change_from_prev_close_pct").unwrap_err().code,
        "E_NAME"
    );
}

#[test]
fn only_current_calls_are_supported() {
    for old in [
        "plot(close)",
        "hline(100원)",
        "marker(true, \"A\")",
        "x = crosses_above(close, open)",
        "x = stock_count(leader.suppliers)",
    ] {
        assert!(
            compile(&format!("on candle(1m) {{ {old} }}")).is_err(),
            "{old}"
        );
    }
    compile(
        "on candle(1m) { draw(close) // plot\nmark(cross_up(close, open), \"plot\")\nline(100원) }",
    )
    .unwrap();
}

#[test]
fn korean_units_do_not_allow_korean_names_or_strings() {
    for input in ["10주", "8만원", "1.5억", "2천주", "1m"] {
        compile(&format!("on candle(1m) {{ ma_20 = {input} }}")).unwrap();
    }
    for line in [
        "평균 = close",
        "avg가격 = close",
        "signal 평균위 = true",
        "x = 주",
        "x = 10 주",
        "x = 1분",
        "panel(\"가격\") { draw(close) }",
        "draw(close, \"파랑\")",
        "mark(close > open, \"10주\")",
        r#"mark(true, "// 전일")"#,
        "x = leader.공급사",
    ] {
        let error = compile(&format!("on candle(1m) {{\n{line}\n}}")).unwrap_err();
        assert_eq!(error.span.start.line, 2, "{line}");
        if !line.ends_with("1분") {
            assert_eq!(
                error.span.start.column,
                line.chars().position(|c| !c.is_ascii()).unwrap() + 1,
                "{line}"
            );
        }
    }
}

#[test]
fn leader_previous_close_has_its_own_input_even_without_a_current_close() {
    let source = "leader = \"990010\"\non candle(1m) { draw(leader.last.close) }";
    let report = alchemy_compiler::check(source);
    assert!(report.contains(r#""ok":true"#));
    assert!(
        report.contains(r#""required_fields":["bar_close_time","leader.prev_day_close"]"#),
        "{report}"
    );
    assert!(report.contains(r#""requirements":{"leader":true"#));
    assert!(report.contains(r#""mode":"browser","reason":"field_unavailable""#));
    assert_eq!(compile(source).unwrap_err().code, "E_UNSUPPORTED");
    let missing = "on candle(1m) { draw(leader.last.close) }";
    assert_eq!(compile(missing).unwrap_err().code, "E_LEADER");
    assert_eq!(
        compile(&source.replace("leader.last.close", "leader.prev_day_close"))
            .unwrap_err()
            .code,
        "E_NAME"
    );
}

#[test]
fn relative_change_precedence_units_and_history() {
    for expr in [
        "close + 1원 vs open * 2 >= 3%",
        "volume vs volume[1] >= 100%",
        "close vs open == open vs close",
    ] {
        let source = format!("on candle(1m) {{ signal rise = {expr} }}");
        alchemy_compiler::validate(&source).unwrap();
        assert_eq!(compile(&source).unwrap_err().code, "E_UNSUPPORTED");
    }
    let err = compile("on candle(1m) { x = close vs volume }").unwrap_err();
    assert_eq!(err.code, "E_UNIT");
    assert!(err.message.contains("close vs open"));
    assert_eq!(
        compile("on candle(1m) { x = close vs open vs high }")
            .unwrap_err()
            .code,
        "E_SYNTAX"
    );
    assert_eq!(
        compile("on candle(1m) { x = close vs last.close >= 3 }")
            .unwrap_err()
            .code,
        "E_UNIT"
    );
    assert_eq!(
        compile("on candle(1m) { x = leader.close vs leader.last.close }")
            .unwrap_err()
            .code,
        "E_LEADER"
    );
    for base in ["0원", "-5원", "open", "close[1]"] {
        let source = format!("on candle(1m) {{ draw(close vs {base}) }}");
        assert_eq!(compile(&source).unwrap_err().code, "E_UNSUPPORTED");
    }
}

#[test]
fn supported_changes_round_trip_in_the_existing_module_format() {
    for (expr, opcode) in [
        ("(close vs last.close)[1]", "change_from_prev_close_pct"),
        (
            "leader.close vs leader.last.close",
            "leader.change_from_prev_close_pct",
        ),
        ("close vs 100원", "DIV "),
    ] {
        let source = format!("leader = \"990010\"\non candle(1m) {{ draw({expr}) }}");
        let compiled = compile(&source).unwrap();
        let text = compiled.module.to_text();
        assert!(text.contains(opcode), "{text}");
        assert_eq!(alchemy_module::Module::load(&text).unwrap().to_text(), text);
        if expr.starts_with("leader") {
            let columns = compiled.module.required_columns();
            assert!(columns.contains("leader.close") && columns.contains("leader.prev_day_close"));
        }
    }
}
