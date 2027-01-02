//! 앞의 봉까지 기억한 값(명세 5.11, X30~X33). 소스 문법은 아직 정하지 않아 실행 계획을 바로 적는다.

mod common;

use std::collections::HashMap;
use std::sync::Arc;

use alchemy_module::Module;
use alchemy_vm::bar::{Bar, Column};
use alchemy_vm::plan::Plan;
use alchemy_vm::runner::{Runner, Settings, View};
use common::{closes, only, open_close, plot, run_vm, table, Scratch, OPEN, STOCK};

/// 처음 110원을 넘은 봉마다 하나씩 센다. 넘어 있는 동안은 다시 세지 않는다.
const COUNT: &str = "
close = FIELD close
line = NUM 110000000
high = GE close line
was_high = MEMORY 0 RUN FLAG false
was_low = NOT was_high
fresh = AND high was_low
count = MEMORY 1 RUN NUM 0
one = NUM 1000000
more = ADD count one
count_now = ASSIGN fresh more count
OUTPUTS
REMEMBER was_high high
REMEMBER count count_now
PLOT x6e count_now
";

/// 계산마다 붙인 이름을 번호로 바꿔 모듈의 글자로 만든다.
fn assemble(header: &str, lines: &str) -> String {
    let mut text = format!("{header}\n");
    let mut numbers = HashMap::new();
    for line in lines.trim().lines() {
        let (name, command) = line.split_once(" = ").unwrap_or(("", line));
        let words = command.split(' ').map(|word| match numbers.get(word) {
            Some(number) => format!("{number}"),
            None => word.to_owned(),
        });
        text += &(words.collect::<Vec<_>>().join(" ") + "\n");
        if !name.is_empty() {
            numbers.insert(name, numbers.len());
        }
    }
    text + "END\n"
}

fn chart(lines: &str) -> String {
    assemble("ALCHEMY 2 chart 1 0 1", lines)
}

fn run(module: &str, bars: &str) -> Vec<String> {
    let scratch = Scratch::new();
    let strategy = scratch.write("strategy.module", module);
    let bars = scratch.write("bars.tsv", bars);
    let output = run_vm(&[&strategy, &bars], "");
    assert_eq!(output.code, Some(0), "{}\n{module}", output.stderr);
    let lines = output.stdout.lines().map(|line| {
        let mut parts = line.split('\t').collect::<Vec<_>>();
        parts.remove(1);
        parts.join(" ")
    });
    lines.collect()
}

#[test]
fn a_count_grows_only_when_the_condition_starts() {
    let bars = closes(&[110, 120, 100, 110, 100, 130]);
    assert_eq!(
        plot(&run(&chart(COUNT), &bars), "n"),
        ["1", "1", "1", "2", "2", "3"]
    );
}

#[test]
fn an_average_return_after_a_signal_can_be_written_in_the_strategy() {
    // 두 봉 전에 막 넘었으면, 그다음 봉의 시가에 사서 이 봉의 종가까지의 수익률을 더한다.
    let lines = COUNT.split_once("count = ").unwrap().0.to_owned()
        + "
fired = LAG fresh 2
open = FIELD open
entry = LAG open 1
gain = SUB close entry
return = DIV gain entry
sum = MEMORY 1 RUN NUM 0
more_sum = ADD sum return
sum_now = ASSIGN fired more_sum sum
count = MEMORY 2 RUN NUM 0
one = NUM 1000000
more = ADD count one
count_now = ASSIGN fired more count
mean = DIV sum_now count_now
OUTPUTS
REMEMBER was_high high
REMEMBER sum sum_now
REMEMBER count count_now
PLOT x6d mean
";
    let bars = open_close(&[
        (100, 100),
        (100, 110), // 넘음. 120원에 사서 126원까지 +5%
        (120, 110),
        (115, 126),
        (126, 100),
        (100, 110), // 다시 넘음. 100원에 사서 90원까지 -10%
        (100, 100),
        (90, 90),
    ]);
    // 아직 센 것이 없으면 0으로 나누므로 모름이다.
    assert_eq!(
        plot(&run(&chart(&lines.replace("\n\n", "\n")), &bars), "m"),
        ["null", "null", "null", "0.05", "0.05", "0.05", "0.05", "-0.025"]
    );
}

#[test]
fn a_position_can_be_sold_below_its_highest_price() {
    // 산 뒤의 최고가에서 3% 내리면 판다. 가진 것이 없으면 최고가를 0원으로 되돌린다.
    let module = assemble(
        "ALCHEMY 2 trade 1 300000 1",
        "
shares = FIELD position.shares
zero = NUM 0
held = GT shares zero
empty = NOT held
peak = MEMORY 0 RUN NUM 0
peak_kept = ASSIGN empty zero peak
high = FIELD high
higher = GT high peak_kept
held_higher = AND held higher
peak_now = ASSIGN held_higher high peak_kept
keep = NUM 970000
line = MUL peak_now keep
close = FIELD close
below = LE close line
falls = AND held below
start = NUM 110000000
starts = EQ close start
OUTPUTS
REMEMBER peak peak_now
PLOT x70 peak_now
BUY starts 1
SELL falls 1
",
    );
    let bars = open_close(&[
        (130, 130), // 장의 첫 봉에서는 사지 않는다
        (130, 110), // 사기 전의 고가 130원은 최고가가 아니다
        (110, 112),
        (112, 120),
        (120, 118), // 116.4원보다 높다
        (118, 116),
        (115, 115),
    ]);
    let lines = run(&module, &bars);
    assert_eq!(
        plot(&lines, "p"),
        ["0", "0", "112", "120", "120", "120", "0"]
    );
    assert_eq!(
        only(&lines, &["fill"]),
        ["3 fill buy 1 110", "7 fill sell 1 115 5"]
    );
}

#[test]
fn a_daily_memory_starts_again_every_day() {
    let next_day = 24 * 60;
    let rows = [1, 2, next_day + 1, next_day + 2].map(|minute| format!("{minute} {STOCK} 110"));
    let bars = table("bar_close_time stock.ticker close", &rows);
    let count = |span: &str| {
        let module = chart(&format!(
            "
count = MEMORY 0 {span} NUM 0
one = NUM 1000000
more = ADD count one
OUTPUTS
REMEMBER count more
PLOT x6e more
"
        ));
        plot(&run(&module, &bars), "n")
    };
    assert_eq!(count("RUN"), ["1", "2", "3", "4"]);
    assert_eq!(count("DAY"), ["1", "2", "1", "2"]);
}

#[test]
fn an_unknown_value_is_not_taken_for_zero() {
    // 거래량을 더하다가 모르는 봉이 오면 합계도 모른다. 100원이 되면 0부터 다시 더한다.
    let module = chart(
        "
sum = MEMORY 0 RUN NUM 0
volume = FIELD volume
more = ADD sum volume
close = FIELD close
restart = NUM 100000000
restarts = EQ close restart
zero = NUM 0
sum_now = ASSIGN restarts zero more
OUTPUTS
REMEMBER sum sum_now
PLOT x73 sum_now
",
    );
    let rows = ["1 110 5", "2 110 -", "3 110 5", "4 100 5", "5 110 7"];
    let bars = table("bar_close_time close volume", &rows);
    assert_eq!(
        plot(&run(&module, &bars), "s"),
        ["5", "null", "null", "0", "7"]
    );
}

#[test]
fn an_unknown_condition_leaves_the_memory_alone() {
    let rows = ["1 110", "2 -", "3 110"];
    let bars = table("bar_close_time close", &rows);
    // 2번 봉을 모르면 그 앞에서 이어졌는지도 모르므로 3번 봉도 세지 않는다.
    assert_eq!(plot(&run(&chart(COUNT), &bars), "n"), ["1", "1", "1"]);
}

#[test]
fn a_forming_bar_is_never_remembered() {
    let plan = Arc::new(Plan::new(Module::load(&chart(COUNT)).unwrap()).unwrap());
    let bar = |minute: i64, close: i64| {
        let mut bar = Bar::new(OPEN + 60 * minute, OPEN + 60 * (minute + 1));
        bar.set(Column::Close, Some(close * 1_000_000));
        bar
    };
    let mut runner = Runner::new(Arc::clone(&plan), Settings::new(&plan), None);
    let stock = runner.stock(STOCK);
    let mut view = View::default();
    runner.push(stock, &bar(0, 100), &mut view).unwrap();
    let mut peeked = Vec::new();
    for _ in 0..3 {
        runner.peek(stock, &bar(1, 110), &mut view).unwrap();
        peeked.push(view.cells.clone());
    }
    runner.push(stock, &bar(1, 110), &mut view).unwrap();
    assert!(peeked.iter().all(|cells| *cells == view.cells));
}

#[test]
fn stocks_do_not_share_memories() {
    let rows = [
        "1 990010 110",
        "1 990020 110",
        "2 990010 100",
        "2 990020 110",
        "3 990010 110",
    ];
    let scratch = Scratch::new();
    let strategy = scratch.write("strategy.module", &chart(COUNT));
    let bars = scratch.write(
        "bars.tsv",
        &table("bar_close_time stock.ticker close", &rows),
    );
    let output = run_vm(&[&strategy, &bars, "--cash", "1000"], "");
    let counts = output
        .stdout
        .lines()
        .filter_map(|line| line.split('\t').nth(4));
    assert_eq!(counts.collect::<Vec<_>>(), ["1", "1", "1", "1", "2"]);
}
