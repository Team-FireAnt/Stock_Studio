use alchemy_vm::compiler::compile;
use alchemy_vm::engine::{Bar, Engine, SCALE};
use alchemy_vm::module::{Binary, Module, Node, Output, Unit, Value};

const HEADER: &str = "ALCHEMY 1 1 30000
FIELD position.shares
NUM 2000000
DIV 0 1
FIELD close
FIELD open
LT 3 4
OUTPUTS
";

#[test]
fn same_operand_preserves_fixed_shares_and_quantity_node_separately() {
    let text = format!("{HEADER}BUY 5 5\nSELL 5 2\nSELL_EXPR 5 2\n");
    let module = Module::load(&text).unwrap();
    assert!(matches!(
        module.outputs.as_slice(),
        [
            Output::Order(true, 5, 5),
            Output::Order(false, 5, 2),
            Output::SellExpr {
                test: 5,
                quantity: 2
            }
        ]
    ));
    assert_eq!(module.to_text().unwrap(), text);
}

#[test]
fn loader_checks_both_references_and_rejects_invalid_order_forms() {
    for command in [
        "SELL_EXPR 6 2",
        "SELL_EXPR 5 6",
        "SELL_EXPR 5 -1",
        "SELL_EXPR 5",
        "SELL_EXPR 5 2 1",
        "BUY_EXPR 5 2",
        "SELL 5 0",
        "SELL 5 10001",
    ] {
        assert!(
            Module::load(&format!("{HEADER}{command}\n")).is_err(),
            "{command}"
        );
    }
    // 노드 0은 유효하다. 고정 수량 0주와 구분한다.
    assert!(Module::load(&format!("{HEADER}SELL_EXPR 5 0\n")).is_ok());
}

#[test]
fn quantity_that_is_not_a_number_stops_the_run() {
    // 컴파일러는 막지만 손으로 고친 모듈에서는 논리값 노드를 가리킬 수 있다.
    let module = Module::load(&format!("{HEADER}SELL_EXPR 5 5\n")).unwrap();
    let bar = Bar::from([
        ("open".into(), Value::Number(2 * SCALE as i64)),
        ("close".into(), Value::Number(SCALE as i64)),
    ]);
    let error = Engine::new(&module)
        .step(&bar)
        .err()
        .expect("expected a VM error");
    assert!(error.contains("매도 수량식"));
}

#[test]
fn full_position_sell_is_a_valid_quantity_node() {
    // 기존 오류 09번. 주 단위인 보유량을 직접 쓸 수 있다.
    let module = compile("on candle(1m) { if close > open { sell(position.shares) } }").unwrap();
    let [Output::SellExpr { quantity, .. }] = module.outputs.as_slice() else {
        panic!("expected SELL_EXPR");
    };
    assert!(matches!(&module.nodes[*quantity], Node::Field(name) if name == "position.shares"));
}

#[test]
fn dynamic_sell_keeps_fixed_order_and_unit_checks() {
    for (action, code) in [
        ("buy(position.shares / 2)", "E_UNIT"),
        ("sell(close / 2)", "E_UNIT"),
        ("sell(position.return_pct)", "E_UNIT"),
        ("sell(position.shares / 0)", "E_ZERO"),
        ("sell(1주 / 2)", "E_UNIT"),
        ("sell(10001주)", "E_LIMIT"),
    ] {
        let source =
            format!("guard {{ stop_loss = 3% }}\non candle(1m) {{ if true {{ {action} }} }}");
        assert_eq!(compile(&source).err().expect(action).code, code, "{action}");
    }
}

#[test]
fn previous_average_drives_signal_and_half_sell_before_and_after_reload() {
    let original = compile(include_str!("../../examples/composition/half_sell.alc")).unwrap();
    let text = original.to_text().unwrap();
    let loaded = Module::load(&text).unwrap();
    assert_eq!(loaded.to_text().unwrap(), text);
    for module in [&original, &loaded] {
        let [.., Output::Signal(name, signal), Output::Order(true, _, 5), Output::SellExpr { test, quantity }] =
            module.outputs.as_slice()
        else {
            panic!("unexpected orders: {text}");
        };
        assert_eq!(name, "falling");
        assert_eq!(test, signal);
        assert_eq!(module.labels[test].text, "close < moving[1]");
        assert!(module.unit(*test) == Unit::Won);
        let Node::Binary(Binary::Lt, _, previous) = module.nodes[*test] else {
            panic!("expected close below previous average");
        };
        assert!(matches!(module.nodes[previous], Node::Lag(_, 1)));
        let Node::Binary(Binary::Div, held, divisor) = module.nodes[*quantity] else {
            panic!("expected a division");
        };
        assert!(matches!(&module.nodes[held], Node::Field(name) if name == "position.shares"));
        assert!(
            matches!(module.nodes[divisor], Node::Const(Value::Number(n)) if n == 2 * SCALE as i64)
        );
    }
}
