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
