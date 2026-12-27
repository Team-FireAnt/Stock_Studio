//! 화면에 주는 단위, 수익률, 조건 값을 확인한다. 모양은 이슈 #72에 있다.

use alchemy_vm::compiler::compile;
use alchemy_vm::engine::{Bar, Engine};
use alchemy_vm::module::{Module, Value};
use alchemy_vm::report::Report;
use serde_json::{json, Value as JsonValue};

/// 시가, 종가, 전날 종가
type Prices = (i64, i64, i64);

fn create_bar((open, close, prev_day_close): Prices) -> Bar {
    let won = |price: i64| Value::Number(price * 1_000_000);
    Bar::from([
        ("open".to_string(), won(open)),
        ("close".to_string(), won(close)),
        ("prev_day_close".to_string(), won(prev_day_close)),
    ])
}

fn replay(module: &Module, prices: &[Prices]) -> JsonValue {
    let mut engine = Engine::new(module);
    let mut report = Report::new();
    let mut close_time = 0;
    for &price in prices {
        close_time += 60;
        let events = engine.step(&create_bar(price)).unwrap();
        report.add_bar(close_time, events).unwrap();
    }
    if let Some(event) = engine.finish() {
        report.add_bar(close_time, vec![event]).unwrap();
    }
    serde_json::from_str(&report.to_json().unwrap()).unwrap()
}

/// 저장했다가 다시 읽은 모듈의 결과도 같은지 함께 확인한다.
fn run(body: &str, prices: &[Prices]) -> JsonValue {
    let source = format!("guard {{ stop_loss = 3% }}\non candle(1m) {{\n{body}\n}}\n");
    let module = compile(&source).unwrap();
    let report = replay(&module, prices);
    let loaded = Module::load(&module.to_text().unwrap()).unwrap();
    assert_eq!(replay(&loaded, prices), report);
    report
}

fn read_condition_texts(body: &str) -> Vec<String> {
    let report = run(body, &[(100, 100, 100)]);
    let conditions = report["unfilled"][0]["conditions"].as_array().unwrap();
    conditions
        .iter()
        .map(|condition| condition["text"].as_str().unwrap().to_string())
        .collect()
}

#[test]
fn plots_and_hlines_carry_units() {
    let report = run(
        "plot(close)
         plot(position.shares)
         panel(\"등락\") {
             plot(change_from_prev_close_pct)
             hline(3%)
         }
         panel(\"RSI\") { plot(rsi(close, 2)) }",
        &[(100, 103, 100)],
    );
    let units = report["plots"]
        .as_array()
        .unwrap()
        .iter()
        .map(|plot| plot["unit"].as_str().unwrap())
        .collect::<Vec<_>>();
    assert_eq!(units, ["원", "주", "%", ""]);
    assert_eq!(report["plots"][2]["points"][0]["value"], json!(3));
    assert_eq!(report["hlines"][0]["value"], json!(3));
    assert_eq!(report["hlines"][0]["unit"], "%");
}

#[test]
fn return_and_trade_count_cover_only_sold_shares() {
    let body = "if close == 100원 { buy(4주) }
                if close == 110원 { sell(1주) }
                if close == 120원 { sell(3주) }";
    let bought = [(100, 100, 100), (100, 105, 100)];
    let partly_sold = [&bought[..], &[(105, 110, 100), (110, 115, 100)]].concat();
    let all_sold = [&partly_sold[..], &[(115, 120, 100), (120, 125, 100)]].concat();

    let report = run(body, &bought);
    assert_eq!(report["return_pct"], JsonValue::Null);
    assert_eq!(report["trade_count"], json!(0));

    let report = run(body, &partly_sold);
    assert_eq!(report["return_pct"], json!(10));
    assert_eq!(report["trade_count"], json!(0));

    let report = run(body, &all_sold);
    assert_eq!(report["return_pct"], json!(17.5));
    assert_eq!(report["trade_count"], json!(1));
}

#[test]
fn fill_explains_the_bar_that_ordered_it() {
    let report = run(
        "rising = close > close[1]
         if rising and change_from_prev_close_pct >= 1% { buy(1주) }",
        &[(100, 100, 100), (100, 102, 100), (150, 150, 100)],
    );
    let fill = &report["fills"][0];
    assert_eq!(fill["bar_close_time"], "1970-01-01T09:03:00+09:00");
    assert_eq!(fill["ordered_at"], "1970-01-01T09:02:00+09:00");
    assert_eq!(
        fill["conditions"],
        json!([
            { "text": "close > close[1]", "left": 102, "right": 100, "unit": "원", "passed": true },
            {
                "text": "change_from_prev_close_pct >= 1%",
                "left": 2, "right": 1, "unit": "%", "passed": true
            },
        ])
    );
}

#[test]
fn stop_loss_explains_the_loss() {
    let report = run(
        "if close == 100원 { buy(1주) }",
        &[(100, 100, 100), (100, 96, 100), (95, 95, 100)],
    );
    assert_eq!(report["fills"][1]["reason"], "stop_loss");
    assert_eq!(
        report["fills"][1]["conditions"],
        json!([{
            "text": "position.return_pct <= -3%",
            "left": -4, "right": -3, "unit": "%", "passed": true
        }])
    );
}

#[test]
fn explaining_a_skipped_condition_does_not_stop_the_run() {
    let report = run(
        "if close > 1원 or close / (close - close) > 1% { buy(1주) }",
        &[(100, 100, 100)],
    );
    let skipped = &report["unfilled"][0]["conditions"][1];
    assert_eq!(skipped["left"], JsonValue::Null);
    assert_eq!(skipped["passed"], JsonValue::Null);
}

#[test]
fn condition_text_keeps_the_order_of_calculation() {
    let cases = [
        "(close + open) * 2 > close - (open - close)",
        "-(close - open) <= 0원",
        "not (close > 200원 or open > 200원)",
        "(close - open)[0] == 0원",
        "(close >= open) == true",
        "true == (close >= open)",
    ];
    for case in cases {
        assert_eq!(
            read_condition_texts(&format!("if {case} {{ buy(1주) }}")),
            [case]
        );
    }
}

#[test]
fn module_without_labels_still_trades_but_cannot_explain() {
    let source = "guard { stop_loss = 3% }
        on candle(1m) {
            plot(change_from_prev_close_pct)
            if change_from_prev_close_pct >= 3% { buy(1주) }
        }";
    let text = compile(source).unwrap().to_text().unwrap();
    let unlabeled = text
        .lines()
        .filter(|line| !line.starts_with("LABEL "))
        .collect::<Vec<_>>()
        .join("\n");
    let prices = [(100, 103, 100), (105, 105, 100)];
    let current = replay(&Module::load(&text).unwrap(), &prices);
    let old = replay(&Module::load(&unlabeled).unwrap(), &prices);

    assert_eq!(old["fills"][0]["price"], current["fills"][0]["price"]);
    assert_eq!(old["fills"][0]["shares"], current["fills"][0]["shares"]);
    assert_eq!(old["plots"][0]["unit"], "");
    assert_eq!(old["plots"][0]["points"][0]["value"], json!(0.03));
    assert_eq!(old["fills"][0]["conditions"][0]["text"], "");
    assert_eq!(current["plots"][0]["unit"], "%");
    assert_eq!(current["plots"][0]["points"][0]["value"], json!(3));
}
