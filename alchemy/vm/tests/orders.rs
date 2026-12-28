//! 매도 수량, 주문이 체결되지 않은 이유, 여러 전략의 상태가 섞이지 않는지를 확인한다.

use alchemy_vm::compiler::compile;
use alchemy_vm::engine::{Bar, Engine};
use alchemy_vm::module::{Module, Value};

const TREND: &str = "guard { stop_loss = 3% }
on candle(1m) {
    average = sma(close[1], 3)
    if close > average { buy(5주) }
    if close < average { sell(2주) }
}
";
const BREAKOUT: &str = "guard { stop_loss = 3% }
on candle(1m) {
    if close > 103원 { buy(7주) }
    if close < 104원 { sell(100주) }
}
";
/// 시가와 종가. `examples/expected/bars.tsv`와 같은 시세다.
const PRICES: [(i64, i64); 9] = [
    (100, 100),
    (100, 102),
    (102, 101),
    (101, 103),
    (103, 104),
    (104, 105),
    (105, 103),
    (102, 99),
    (98, 98),
];

fn won(price: i64) -> Value {
    Value::Number(price * 1_000_000)
}

fn bars() -> Vec<Bar> {
    create_bars(&PRICES)
}

fn create_bars(prices: &[(i64, i64)]) -> Vec<Bar> {
    let bar = |&(open, close): &(i64, i64)| {
        Bar::from([
            ("open".to_string(), won(open)),
            ("close".to_string(), won(close)),
            ("volume".to_string(), won(1000)),
        ])
    };
    prices.iter().map(bar).collect()
}

/// 전략들을 봉마다 주어진 순서로 번갈아 실행하고, 전략별로 `봉 번호 사건`을 모은다.
fn run_together(sources: &[&str], bars: &[Bar]) -> Vec<Vec<String>> {
    let modules: Vec<_> = sources
        .iter()
        .map(|source| compile(source).unwrap())
        .collect();
    let mut engines: Vec<_> = modules.iter().map(Engine::new).collect();
    let mut events = vec![Vec::new(); engines.len()];
    for (index, bar) in bars.iter().enumerate() {
        for (engine, events) in engines.iter_mut().zip(&mut events) {
            for event in engine.step(bar).unwrap() {
                events.push(format!(
                    "{} {}",
                    index + 1,
                    event.to_string().replace('\t', " ")
                ));
            }
        }
    }
    for (engine, events) in engines.iter_mut().zip(&mut events) {
        if let Some(event) = engine.finish() {
            events.push(format!(
                "{} {}",
                bars.len(),
                event.to_string().replace('\t', " ")
            ));
        }
    }
    events
}

fn run(source: &str, bars: &[Bar]) -> Vec<String> {
    run_together(&[source], bars).remove(0)
}

#[test]
fn order_without_a_price_is_cancelled_with_a_reason() {
    let mut bars = bars();
    bars[7].insert("open".into(), Value::Missing);
    // 8번 봉에서 일반 매도는 취소되고, 새로 걸린 손절이 9번 봉에서 체결된다.
    assert_eq!(
        run(BREAKOUT, &bars),
        [
            "5 intent buy 7 strategy",
            "6 fill buy 7 104",
            "7 intent sell 7 strategy",
            "8 unfilled sell 7 no_price",
            "8 intent sell 7 stop_loss",
            "9 fill sell 7 98 -42",
        ]
    );
}

#[test]
fn cancelled_buy_leaves_no_position() {
    let mut bars = bars();
    bars[4].insert("open".into(), Value::Missing);
    bars[4].insert("close".into(), won(100));
    // 사지 못했으므로 5번 봉의 매도 조건이 맞아도 팔 주식이 없다.
    assert_eq!(
        run(TREND, &bars[..5]),
        ["4 intent buy 5 strategy", "5 unfilled buy 5 no_price"]
    );
}

#[test]
fn order_on_the_last_bar_is_cancelled_with_a_reason() {
    let events = run(TREND, &bars()[..8]);
    assert_eq!(
        events[events.len() - 2..],
        ["8 intent sell 3 stop_loss", "8 unfilled sell 3 end_of_data"]
    );
}

#[test]
fn finished_strategy_without_a_pending_order_reports_nothing() {
    let events = run(TREND, &bars());
    assert_eq!(events.last().unwrap(), "9 fill sell 3 98 -15");
}

#[test]
fn strategy_order_does_not_change_each_result() {
    let mut bars = bars();
    bars[7].insert("open".into(), Value::Missing);
    let alone = [run(TREND, &bars), run(BREAKOUT, &bars)];
    assert_ne!(alone[0], alone[1]);

    let forward = run_together(&[TREND, BREAKOUT], &bars);
    let mut backward = run_together(&[BREAKOUT, TREND], &bars);
    backward.reverse();
    assert_eq!(forward, alone);
    assert_eq!(backward, alone);
}

/// 첫 봉에 `held`주를 사고, 종가가 시가보다 낮은 봉마다 `quantity`만큼 판다.
fn sell_on_falling(held: i64, quantity: &str) -> String {
    format!(
        "guard {{ stop_loss = 3% }}
on candle(1m) {{
    if close > open {{ buy({held}주) }}
    if close < open {{ sell({quantity}) }}
}}
"
    )
}

/// 시가와 종가로 봉을 만들어 실행한다. 저장했다가 다시 읽은 모듈의 결과도 같은지 함께 본다.
fn run_prices(source: &str, prices: &[(i64, i64)]) -> Vec<String> {
    let bars = create_bars(prices);
    let events = run(source, &bars);
    let text = compile(source).unwrap().to_text().unwrap();
    let loaded = Module::load(&text).unwrap();
    let mut engine = Engine::new(&loaded);
    let mut loaded_events = Vec::new();
    for (index, bar) in bars.iter().enumerate() {
        for event in engine.step(bar).unwrap() {
            loaded_events.push(format!("{} {}", index + 1, event).replace('\t', " "));
        }
    }
    if let Some(event) = engine.finish() {
        loaded_events.push(format!("{} {}", bars.len(), event).replace('\t', " "));
    }
    assert_eq!(loaded_events, events);
    events
}

const RISING: (i64, i64) = (100, 101);
const FALLING: (i64, i64) = (100, 99);

#[test]
fn half_sell_drops_the_fraction_and_skips_less_than_one_share() {
    let cases = [(1, None), (2, Some(1)), (5, Some(2))];
    for (held, sold) in cases {
        let events = run_prices(
            &sell_on_falling(held, "position.shares / 2"),
            &[RISING, FALLING, (100, 100)],
        );
        let mut expected = vec![
            format!("1 intent buy {held} strategy"),
            format!("2 fill buy {held} 100"),
        ];
        if let Some(sold) = sold {
            expected.push(format!("2 intent sell {sold} strategy"));
            expected.push(format!("3 fill sell {sold} 100 0"));
        }
        assert_eq!(events, expected, "{held}주");
    }
}

#[test]
fn selling_without_shares_orders_nothing() {
    let source = sell_on_falling(5, "position.shares / 2");
    assert!(run_prices(&source, &[FALLING, FALLING]).is_empty());
}

#[test]
fn half_sell_uses_the_shares_left_on_each_bar() {
    // 5주에서 2주, 남은 3주에서 1주, 남은 2주에서 1주를 팔고 1주는 남는다.
    let events = run_prices(
        &sell_on_falling(5, "position.shares / 2"),
        &[RISING, FALLING, FALLING, FALLING, FALLING, FALLING],
    );
    assert_eq!(
        events,
        [
            "1 intent buy 5 strategy",
            "2 fill buy 5 100",
            "2 intent sell 2 strategy",
            "3 fill sell 2 100 0",
            "3 intent sell 1 strategy",
            "4 fill sell 1 100 0",
            "4 intent sell 1 strategy",
            "5 fill sell 1 100 0",
        ]
    );
}

#[test]
fn quantity_above_the_position_sells_everything() {
    for quantity in ["position.shares", "position.shares * 2", "volume"] {
        let source = sell_on_falling(5, quantity);
        let events = run_prices(&source, &[RISING, FALLING, (100, 100)]);
        assert_eq!(
            events[2..],
            ["2 intent sell 5 strategy", "3 fill sell 5 100 0"],
            "{quantity}"
        );
    }
}

#[test]
fn unknown_quantity_orders_nothing() {
    let source = sell_on_falling(5, "volume[5]");
    let events = run_prices(&source, &[RISING, FALLING, FALLING]);
    assert_eq!(events, ["1 intent buy 5 strategy", "2 fill buy 5 100"]);
}

#[test]
fn stop_loss_sells_everything_instead_of_half() {
    let events = run_prices(
        &sell_on_falling(5, "position.shares / 2"),
        &[RISING, FALLING, (100, 96), (95, 95)],
    );
    assert_eq!(
        events[2..],
        [
            "2 intent sell 2 strategy",
            "3 fill sell 2 100 0",
            "3 intent sell 3 stop_loss",
            "4 fill sell 3 95 -15",
        ]
    );
}

#[test]
fn cancelled_half_sell_is_calculated_again() {
    let mut bars = create_bars(&[RISING, FALLING, (100, 100), FALLING, FALLING]);
    bars[2].insert("open".into(), Value::Missing);
    let events = run(&sell_on_falling(5, "position.shares / 2"), &bars);
    assert_eq!(
        events[2..],
        [
            "2 intent sell 2 strategy",
            "3 unfilled sell 2 no_price",
            "4 intent sell 2 strategy",
            "5 fill sell 2 100 0",
            "5 intent sell 1 strategy",
            "5 unfilled sell 1 end_of_data",
        ]
    );
}
