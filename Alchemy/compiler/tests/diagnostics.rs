//! 잘못된 소스마다 오류의 코드와 처음과 끝 자리가 그대로인지 본다.
//!
//! 사례는 `fixtures/diagnostics.txt`에 있다. `=== 번호` 다음 줄이 `줄:칸-끝줄:끝칸 코드`이고 나머지가 소스다.
//! 화면은 이 자리에 밑줄을 긋는다. 문장은 다듬을 수 있어 여기서 견주지 않는다.

use alchemy_compiler::{compile, Diagnostic};

const CASES: &str = include_str!("fixtures/diagnostics.txt");

fn place(error: &Diagnostic) -> String {
    let (start, end) = (error.span.start, error.span.end);
    format!(
        "{}:{}-{}:{} {}",
        start.line, start.column, end.line, end.column, error.code
    )
}

#[test]
fn every_mistake_is_reported_at_its_own_place() {
    let cases = CASES.split("=== ").skip(1).collect::<Vec<_>>();
    assert_eq!(cases.len(), 42);
    for case in cases {
        let (number, rest) = case.split_once('\n').unwrap();
        let (expected, source) = rest.split_once('\n').unwrap();
        let error = compile(source).expect_err(number);
        assert_eq!(place(&error), expected, "사례 {number}\n{source}");
    }
}

#[test]
fn a_message_tells_how_to_fix_the_problem() {
    // 코드와 자리만으로는 고칠 수 없는 것들. 문장에 고친 모습이나 쓸 수 있는 것이 들어 있어야 한다.
    let block =
        |line: &str| format!("guard {{ stop_loss = 3% }}\non candle(1m) {{\n    {line}\n}}\n");
    for (line, needed) in [
        ("x = close > 80000", "원을 붙여"),
        ("x = volume > 1000", "주를 붙여"),
        ("x = bollinger(close, 20)", "stdev(close, 20)"),
        ("x = macd(close)", "ema(close, 12)"),
        ("x = 평균", "평균 = …"),
        ("x = position.profit", "position.return_pct"),
        ("x = 3 %", "3%"),
        ("x = low < close < high", "and"),
        ("x = close > open && close > low", "and"),
        ("if close > open { buy(10) }", "buy(10주)"),
        ("if close > open { alert(\"삼\") }", "buy(10주)"),
        ("alert(close > open)", "signal"),
        ("plot(close, \"분홍\")", "빨강"),
        ("marker(close > open, \"가\", \"빨강\", \"네모\")", "별"),
        ("hline(70)", "80000원"),
        ("signal x = close > open or", "값이나 식"),
    ] {
        let error = compile(&block(line)).expect_err(line);
        assert!(
            error.message.contains(needed),
            "{line}\n{} {}",
            error.code,
            error.message
        );
    }
}
