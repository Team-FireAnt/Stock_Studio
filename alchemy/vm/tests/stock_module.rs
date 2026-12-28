use alchemy_vm::engine::{Bar, Engine, SCALE};
use alchemy_vm::event::Event;
use alchemy_vm::module::{Module, Value};

#[test]
fn stock_instructions_round_trip_without_embedding_graph_data() {
    let text = "ALCHEMY 1 1 0
FIELD leader.suppliers
FIELD stock
CONTAINS_STOCK 0 1
STOCK_COUNT 0
OUTPUTS
SIGNAL x6d656d626572 2
PLOT x636f756e74 3
";
    let module = Module::load(text).unwrap();
    let mut engine = Engine::new(&module);
    let mut bar = Bar::from([("stock.ticker".into(), Value::Text("042700".into()))]);
    for (codes, member, count) in [
        (
            Some(vec!["042700".into(), "042700".into()]),
            true,
            Value::Number(SCALE as i64),
        ),
        (None, false, Value::Missing),
        (Some(vec![]), false, Value::Number(0)),
        (
            Some(vec!["000660".into()]),
            false,
            Value::Number(SCALE as i64),
        ),
    ] {
        bar.insert("leader.suppliers".into(), Value::stock_set(codes));
        let events = engine.step(&bar).unwrap();
        assert_eq!(matches!(&events[0], Event::Signal { .. }), member);
        assert!(matches!(events.last(), Some(Event::Plot {value, ..}) if *value == count));
    }
    assert_eq!(module.to_text().unwrap(), text);
}

#[test]
fn loader_checks_both_relation_operands() {
    for instruction in [
        "CONTAINS_STOCK 0 5",
        "CONTAINS_STOCK 0 2",
        "CONTAINS_STOCK 2 1",
        "CONTAINS_STOCK 1 0",
        "CONTAINS_STOCK 0",
        "STOCK_COUNT 1",
        "STOCK_COUNT 3",
        "STOCK_COUNT 0 1",
    ] {
        let text = format!("ALCHEMY 1 1 0\nFIELD leader.customers\nFIELD stock\nFIELD stock.ticker\n{instruction}\nOUTPUTS\n");
        assert!(Module::load(&text).is_err(), "{instruction}");
    }
}
