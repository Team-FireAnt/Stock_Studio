use alchemy_vm::engine::{Bar, Engine};
use alchemy_vm::module::{Module, Output};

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
fn unsupported_vm_rejects_the_strategy_before_any_order() {
    let module = Module::load(&format!("{HEADER}BUY 5 5\nSELL_EXPR 5 2\n")).unwrap();
    let mut engine = Engine::new(&module);
    let error = engine.step(&Bar::new()).err().expect("expected a VM error");
    assert!(error.contains("SELL_EXPR"));
    assert!(engine.finish().is_none());
}
