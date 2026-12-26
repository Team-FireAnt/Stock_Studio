//! AI에게 주는 문법서의 예제가 실제 컴파일러와 어긋나지 않는지 확인한다.

use alchemy_vm::compiler::compile;

const GUIDE: &str = include_str!("../../spec/ai-guide.md");

#[test]
fn every_example_compiles() {
    let guide = GUIDE.replace("\r\n", "\n");
    let examples: Vec<_> = guide
        .split("```alchemy\n")
        .skip(1)
        .map(|rest| rest.split("```").next().unwrap())
        .collect();
    assert_eq!(examples.len(), 6);
    for example in examples {
        if let Err(error) = compile(example) {
            panic!("{error}\n{example}");
        }
    }
}

#[test]
fn every_mistake_reports_the_documented_error() {
    let section = GUIDE.split("## 틀린 예").nth(1).unwrap();
    let section = section.split("## ").next().unwrap();
    let mut count = 0;
    for row in section.lines().filter(|line| line.starts_with("| `")) {
        let mut cells = row.split('`');
        let (code, expected) = (cells.nth(1).unwrap(), cells.nth(1).unwrap());
        let source = format!("guard {{ stop_loss = 3% }}\non candle(1m) {{\n{code}\n}}\n");
        match compile(&source) {
            Ok(_) => panic!("{code}: 에러가 나야 합니다."),
            Err(error) => assert!(error.to_string().contains(expected), "{code}: {error}"),
        }
        count += 1;
    }
    assert_eq!(count, 6);
}

#[test]
fn buying_without_a_stop_loss_is_rejected() {
    let source = "on candle(1m) {\nif close > open { buy(10주) }\n}\n";
    match compile(source) {
        Ok(_) => panic!("손절이 없으면 에러가 나야 합니다."),
        Err(error) => assert!(error.to_string().contains("E_GUARD"), "{error}"),
    }
}
