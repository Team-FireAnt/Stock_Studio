//! 주문이 체결되지 않은 이유와, 여러 전략의 상태가 섞이지 않는지 확인한다.

use alchemy_vm::compiler::compile;
use alchemy_vm::engine::{Bar, Engine};
use alchemy_vm::module::Value;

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
    let bar = |&(open, close): &(i64, i64)| {
        Bar::from([
            ("open".to_string(), won(open)),
            ("close".to_string(), won(close)),
        ])
    };
    PRICES.iter().map(bar).collect()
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
