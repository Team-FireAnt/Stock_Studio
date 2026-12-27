//! 같은 시세와 기대 결과에 대해 직접 작성한 식과 변수로 조합한 식을 비교한다.
use std::fs;
use std::path::Path;
use std::process::Command;

use alchemy_vm::{
    compiler,
    engine::{Bar, Engine, SCALE},
    module::{Module, Output, Value::Number},
};

fn check_example(name: &str) {
    let examples = Path::new(env!("CARGO_MANIFEST_DIR")).join("../examples");
    let fixtures = examples.join("expected");
    let expected = fs::read_to_string(fixtures.join(format!("{name}.expected.tsv"))).unwrap();

    for folder in ["expected", "composition"] {
        let path = examples.join(folder).join(format!("{name}.alc"));
        let output = Command::new(env!("CARGO_BIN_EXE_alchemy-vm"))
            .arg(&path)
            .arg(fixtures.join("bars.tsv"))
            .output()
            .unwrap();
        assert!(
            output.status.success(),
            "{}: {}",
            path.display(),
            String::from_utf8_lossy(&output.stderr)
        );
        let actual = String::from_utf8(output.stdout).unwrap();
        assert_eq!(
            actual.lines().collect::<Vec<_>>(),
            expected.lines().collect::<Vec<_>>(),
            "{}",
            path.display()
        );
    }
}

#[test]
fn previous_window_high_excludes_the_current_close() {
    check_example("alert");
}

#[test]
fn named_period_keeps_the_same_warmup_and_plot() {
    check_example("chart");
}

#[test]
fn previous_average_keeps_orders_and_stop_loss_on_the_same_bars() {
    check_example("trade");
}

fn saved_module(source: &str) -> Module {
    let text = compiler::compile(source).unwrap().to_text().unwrap();
    Module::load(&text).unwrap()
}

fn bar(open: i64, close: i64) -> Bar {
    Bar::from([
        ("open".into(), Number(open * SCALE as i64)),
        ("close".into(), Number(close * SCALE as i64)),
    ])
}

fn step_text(vm: &mut Engine, bar: &Bar) -> Vec<String> {
    let events = vm.step(bar).unwrap();
    events.iter().map(ToString::to_string).collect()
}

#[test]
fn one_condition_drives_a_signal_and_an_order_after_reload() {
    let module = saved_module(
        "guard { stop_loss = 3% }
         on candle(1m) {
             up = close > close[1]
             signal rising = up
             if up { buy(1주) }
         }",
    );
    let mut vm = Engine::new(&module);
    assert!(step_text(&mut vm, &bar(100, 100)).is_empty());
    assert_eq!(
        step_text(&mut vm, &bar(100, 101)),
        ["signal\trising", "intent\tbuy\t1\tstrategy"]
    );
    assert_eq!(step_text(&mut vm, &bar(102, 101)), ["fill\tbuy\t1\t102"]);
}

#[test]
fn half_of_position_keeps_fractional_shares_in_expressions() {
    // 수량식의 계산 결과를 검사한다. 주문 단계에서의 정수 변환은 별도다.
    for (shares, half) in [(1, "0.5"), (5, "2.5")] {
        let module = saved_module(&format!(
            "guard {{ stop_loss = 3% }}
             on candle(1m) {{
                 half = position.shares / 2
                 plot(half)
                 if close > open {{ buy({shares}주) }}
             }}"
        ));
        let mut vm = Engine::new(&module);
        assert_eq!(
            step_text(&mut vm, &bar(100, 101)),
            [
                "plot\thalf\t0".to_owned(),
                format!("intent\tbuy\t{shares}\tstrategy")
            ]
        );
        assert_eq!(
            step_text(&mut vm, &bar(102, 102)),
            [
                format!("fill\tbuy\t{shares}\t102"),
                format!("plot\thalf\t{half}")
            ]
        );
    }
}

#[test]
fn sell_quantity_matches_the_plotted_value_before_and_after_reload() {
    let source = "guard { stop_loss = 3% }
        on candle(1m) {
            half = position.shares / 2
            plot(half)
            if close > open { buy(5주) }
            if close < open { sell(half) }
        }";
    let original = compiler::compile(source).unwrap();
    let loaded = Module::load(&original.to_text().unwrap()).unwrap();
    for mut module in [original, loaded] {
        // #40의 주문 처리를 흉내 내지 않고 동일한 수량 노드의 실제 값을 읽는다.
        let Some(Output::SellExpr { quantity, .. }) = module.outputs.pop() else {
            panic!("expected SELL_EXPR");
        };
        assert!(module
            .outputs
            .iter()
            .any(|output| matches!(output, Output::Plot(plot) if plot.node == quantity)));
        let mut vm = Engine::new(&module);
        assert_eq!(
            step_text(&mut vm, &bar(100, 101)),
            ["plot\thalf\t0", "intent\tbuy\t5\tstrategy"]
        );
        assert_eq!(
            step_text(&mut vm, &bar(102, 101)),
            ["fill\tbuy\t5\t102", "plot\thalf\t2.5"]
        );
    }
}

#[test]
fn fixed_sell_uses_whole_shares_in_the_saved_module() {
    let source = include_str!("../../examples/composition/trade.alc");
    let text = compiler::compile(source).unwrap().to_text().unwrap();
    let sell = text.lines().find(|line| line.starts_with("SELL ")).unwrap();
    let fields = sell.split_whitespace().collect::<Vec<_>>();
    assert_eq!(fields.len(), 3);
    assert_eq!(fields[2], "2");
    assert_eq!(Module::load(&text).unwrap().to_text().unwrap(), text);
}
