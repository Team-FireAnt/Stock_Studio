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
