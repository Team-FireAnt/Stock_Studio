use alchemy_vm::compiler::compile;
use alchemy_vm::engine::{Bar, Engine, SCALE};
use alchemy_vm::event::Event;
use alchemy_vm::module::{Module, Value};

fn price(value: i64) -> Value {
    Value::Number(value * SCALE as i64)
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
