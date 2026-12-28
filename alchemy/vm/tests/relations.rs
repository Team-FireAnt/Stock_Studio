use alchemy_vm::compiler::compile;
use alchemy_vm::engine::{Bar, Engine, SCALE};
use alchemy_vm::event::Event;
use alchemy_vm::module::{Module, Value};

fn price(value: i64) -> Value {
    Value::Number(value * SCALE as i64)
}

#[test]
fn unknown_relationship_does_not_become_a_negative_match_or_zero() {
    let module = round_trip(
        "guard { stop_loss = 5% }
on candle(1m) {
    absent = not contains_stock(leader.suppliers, stock)
    empty = stock_count(leader.suppliers) == 0
    if absent or empty { buy(1주) }
}",
    );
    let mut engine = Engine::new(&module);
    let mut bar = Bar::from([
        ("stock.ticker".into(), Value::Text("042700".into())),
        ("leader.suppliers".into(), Value::stock_set(None)),
    ]);
    assert!(engine.step(&bar).unwrap().is_empty());
    bar.insert("leader.suppliers".into(), Value::stock_set(Some(vec![])));
    assert!(matches!(
        &engine.step(&bar).unwrap()[..],
        [Event::Intent { shares: 1, .. }]
    ));
}

fn round_trip(source: &str) -> Module {
    let text = compile(source).unwrap().to_text().unwrap();
    let saved = Module::load(&text).unwrap();
    assert_eq!(saved.to_text().unwrap(), text);
    saved
}

#[test]
fn leader_prices_and_history_are_separate_from_the_traded_stock() {
    let module = round_trip(
        r#"on candle(1m) {
        rise = leader.change_from_prev_close_pct
        same_day = leader.ticker == "000660" and leader.close > close
        signal crossed = same_day and rise[1] < 3% and rise >= 3%
    }"#,
    );
    let mut engine = Engine::new(&module);
    let mut bar = Bar::from([
        ("leader.ticker".into(), Value::Text("000660".into())),
        ("leader.prev_day_close".into(), price(100)),
        ("close".into(), price(70)),
        ("prev_day_close".into(), price(80)),
    ]);
    for (close, crossed) in [(102, false), (103, true), (104, false)] {
        bar.insert("leader.close".into(), price(close));
        let events = engine.step(&bar).unwrap();
        assert_eq!(
            matches!(&events[..], [Event::Signal { name }] if name == "crossed"),
            crossed
        );
    }
}

#[test]
fn leader_fields_keep_their_units() {
    for (expr, code) in [
        ("leader.close > 3주", "E_UNIT"),
        ("leader.ticker == 660", "E_UNIT"),
        ("leader.change_from_prev_close_pct > close", "E_UNIT"),
        ("leader.volume > 0주", "E_NAME"),
        ("leader.close[-1] > close", "E_HISTORY"),
    ] {
        let source = format!("on candle(1m) {{\n    signal bad = {expr}\n}}");
        let err = compile(&source).err().expect(expr);
        assert_eq!((err.code, err.line), (code, 2), "{expr}");
    }
}

#[test]
fn both_directions_accept_aliases_and_preserve_node_references() {
    let module = round_trip(
        "on candle(10s) {
        buyers = leader.customers
        target = stock
        member = contains_stock(buyers, target)
        size = stock_count(buyers)
        signal new_customer = member and size > size[1]
        signal supplier = contains_stock(leader.suppliers, stock)
    }",
    );
    let text = module.to_text().unwrap();
    assert!(
        text.contains("FIELD leader.customers\nFIELD stock\nCONTAINS_STOCK 0 1\nSTOCK_COUNT 0\n")
    );
    let mut engine = Engine::new(&module);
    let mut bar = Bar::from([
        ("stock.ticker".into(), Value::Text("000660".into())),
        ("leader.customers".into(), Value::stock_set(Some(vec![]))),
        (
            "leader.suppliers".into(),
            Value::stock_set(Some(vec!["042700".into()])),
        ),
    ]);
    assert!(engine.step(&bar).unwrap().is_empty());
    bar.insert(
        "leader.customers".into(),
        Value::stock_set(Some(vec!["000660".into()])),
    );
    assert!(
        matches!(&engine.step(&bar).unwrap()[..], [Event::Signal { name }] if name == "new_customer")
    );
    assert!(engine.step(&bar).unwrap().is_empty());
}

#[test]
fn relation_errors_point_to_the_bad_argument_or_call() {
    for (expr, code, target) in [
        ("contains_stock(close, stock)", "E_TYPE", "close"),
        (
            "contains_stock(leader.suppliers, stock.ticker)",
            "E_TYPE",
            "stock.ticker",
        ),
        ("contains_stock(leader.customers, 3주)", "E_TYPE", "3주"),
        (
            "contains_stock(leader.customers)",
            "E_ARITY",
            "contains_stock",
        ),
        ("stock_count()", "E_ARITY", "stock_count"),
        (
            "stock_count(leader.suppliers, stock)",
            "E_ARITY",
            "stock_count",
        ),
        ("stock_count(leader.ticker)", "E_TYPE", "leader.ticker"),
        ("leader.suppliers == leader.customers", "E_UNIT", "=="),
        ("leader.suppliers[1]", "E_HISTORY", "["),
        ("leader.customers + 1", "E_UNIT", "+"),
        ("leader.unknown", "E_NAME", "leader.unknown"),
    ] {
        let line = format!("    관계 = {expr}");
        let source = format!("on candle(1m) {{\n{line}\n}}");
        let error = compile(&source).err().expect(expr);
        let column = line.split_once(target).unwrap().0.chars().count() + 1;
        assert_eq!(
            (error.code, error.line, error.column),
            (code, 2, column),
            "{expr}"
        );
    }
}
