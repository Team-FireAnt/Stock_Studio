//! 표식의 가격 위치와 가로 기준선을 확인한다.

use alchemy_vm::compiler::compile;
use alchemy_vm::engine::{Bar, Engine};
use alchemy_vm::module::{Module, Value};

/// 저가와 종가
const PRICES: [(i64, i64); 3] = [(90, 100), (95, 110), (105, 120)];

fn bars() -> Vec<Bar> {
    let won = |price: i64| Value::Number(price * 1_000_000);
    PRICES
        .iter()
        .map(|&(low, close)| {
            Bar::from([
                ("low".to_string(), won(low)),
                ("close".to_string(), won(close)),
            ])
        })
        .collect()
}

fn replay(module: &Module) -> Vec<String> {
    let mut engine = Engine::new(module);
    let mut events = Vec::new();
    for (index, bar) in bars().iter().enumerate() {
        for event in engine.step(bar).unwrap() {
            events.push(format!(
                "{} {}",
                index + 1,
                event.to_string().replace('\t', "|")
            ));
        }
    }
    events
}

/// 저장했다가 다시 읽은 모듈의 결과도 같은지 함께 확인한다.
fn run(body: &str) -> Vec<String> {
    let module = compile(&format!("on candle(1m) {{\n{body}\n}}\n")).unwrap();
    let events = replay(&module);
    let loaded = Module::load(&module.to_text().unwrap()).unwrap();
    assert_eq!(replay(&loaded), events);
    events
}

fn error(body: &str) -> String {
    match compile(&format!("on candle(1m) {{\n{body}\n}}\n")) {
        Ok(_) => panic!("{body}: 컴파일 에러가 나야 합니다."),
        Err(error) => error.to_string(),
    }
}

#[test]
fn marker_carries_the_price_of_its_bar() {
    assert_eq!(
        run("marker(close > 105원, \"돌파\", \"노랑\", \"별\", low)"),
        [
            "2 marker|돌파|#FDD835|star|95",
            "3 marker|돌파|#FDD835|star|105",
        ]
    );
}

#[test]
fn marker_price_works_without_color_or_shape() {
    assert_eq!(
        run("marker(close > 115원, \"높음\", 80원)"),
        ["3 marker|높음||circle|80"]
    );
    assert_eq!(
        run("marker(close > 115원, \"높음\", \"빨강\", low * 0.5)"),
        ["3 marker|높음|#E53935|circle|52.5"]
    );
    assert_eq!(
        run("marker(close > 115원, \"높음\")"),
        ["3 marker|높음||circle"]
    );
}

#[test]
fn marker_price_can_be_missing() {
    assert_eq!(
        run("marker(close > 95원, \"시작\", low[1])")[0],
        "1 marker|시작||circle|null"
    );
}

#[test]
fn hline_is_sent_once_with_its_panel() {
    assert_eq!(
        run("hline(80원)\npanel(\"RSI\") { hline(30, \"회색\") }"),
        ["1 hline|80||", "1 hline|30|#757575|RSI"]
    );
}

#[test]
fn chart_position_mistakes_are_rejected() {
    let cases = [
        ("marker(close > 1원, \"표시\", 30)", "E_UNIT"),
        ("marker(close > 1원, \"표시\", volume)", "E_UNIT"),
        ("marker(close > 1원, low)", "E_TYPE"),
        ("hline(close)", "E_TYPE"),
        ("hline(30)", "E_UNIT"),
        ("hline()", "E_CALL"),
        ("panel(\"RSI\") { signal a = close > 1원 }", "E_SYNTAX"),
    ];
    for (body, code) in cases {
        let error = error(body);
        assert!(error.contains(code), "{body}: {error}");
    }
}
