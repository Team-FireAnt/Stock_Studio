//! 회사 관계를 조건으로 쓰는 것(명세 9장, 13.4의 G01~G03, 13.10의 X05, 13.11의 S-02). 종목과 관계는 모두 지어낸 것이다.

mod common;

use std::io::{BufRead, BufReader, Write};
use std::net::TcpListener;
use std::sync::mpsc::{channel, Receiver};

use common::{list, only, plot, replay, replay_error, replay_with, stream, table, OPEN};

/// 기준 종목 990010이 오른 봉에서 990020이 공급사인지 본다.
const STRATEGY: &str = "leader = \"990010\"
guard { stop_loss = 3% }
on candle(1m) {
    supplier = has(leader.suppliers, stock)
    signal is_supplier = supplier
    signal not_supplier = not supplier
    total = count(leader.suppliers)
    draw(total)
    if supplier { buy(10주) }
}
";
const HEADER: &str = "bar_close_time stock.ticker open close leader.suppliers";

/// 물음마다 `answers`를 차례로 돌려주는 서버. `None`이면 답하지 않고 연결을 끊는다.
fn serve(answers: &[Option<&str>]) -> (String, Receiver<String>) {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let address = listener.local_addr().unwrap().to_string();
    let answers = answers
        .iter()
        .map(|it| it.map(str::to_owned))
        .collect::<Vec<_>>();
    let (sender, questions) = channel();
    std::thread::spawn(move || {
        let mut answers = answers.into_iter();
        for link in listener.incoming() {
            let mut link = BufReader::new(link.unwrap());
            let mut question = String::new();
            while link.read_line(&mut question).unwrap_or(0) > 0 {
                let _ = sender.send(question.trim_end().to_owned());
                question.clear();
                match answers.next().flatten() {
                    Some(answer) => link.get_mut().write_all(answer.as_bytes()).unwrap(),
                    None => break,
                }
            }
        }
    });
    (address, questions)
}

#[test]
fn an_unknown_relation_is_not_the_same_as_none() {
    // G01과 X05의 관계 부분. 모르는 것에 not을 붙여도 참이 되지 않는다.
    let bars = [
        "1 990020 100 100 null",
        "2 990020 100 100 []",
        "3 990020 100 100 [\"990030\",\"990030\"]",
        "4 990020 100 100 [\"990020\"]",
        "5 990020 100 100 -",
    ];
    let lines = replay(STRATEGY, &table(HEADER, &bars));
    assert_eq!(
        only(&lines, &["signal", "intent"]),
        [
            "2 signal not_supplier",
            "3 signal not_supplier",
            "4 signal is_supplier",
            "4 intent buy 10 strategy"
        ]
    );
    assert_eq!(plot(&lines, "total"), ["null", "0", "1", "1", "null"]);
}

#[test]
fn suppliers_and_customers_are_two_different_lists() {
    let source = "leader = \"990010\"
on candle(1m) {
    signal supplier = has(leader.suppliers, stock)
    signal customer = has(leader.customers, stock)
    signal both = has(leader.suppliers, stock) and has(leader.customers, stock)
}
";
    let header = "bar_close_time stock.ticker leader.suppliers leader.customers";
    let bars = [
        "1 990020 [\"990020\"] []",
        "2 990020 [] [\"990020\"]",
        "3 990020 [\"990020\"] [\"990030\",\"990020\"]",
    ];
    assert_eq!(
        replay(source, &table(header, &bars)),
        [
            "1 signal supplier",
            "2 signal customer",
            "3 signal supplier",
            "3 signal customer",
            "3 signal both"
        ]
    );
}

#[test]
fn a_relation_must_be_a_list_of_codes() {
    for text in [
        "990020",
        "[990020]",
        "{\"990020\":1}",
        "[\"990020\"",
        "true",
    ] {
        let bars = table(HEADER, &[format!("1 990020 100 100 {text}")]);
        let error = replay_error(STRATEGY, &bars, &[]);
        assert!(
            error.contains("leader.suppliers에는 종목코드 문자열 배열"),
            "{text}: {error}"
        );
    }
}

#[test]
fn the_server_is_asked_once_for_every_closing_time() {
    let (address, questions) = serve(&[Some("[\"990020\"]\n"), Some("null\n"), Some("[]\r\n")]);
    let bars = [
        "1 990020 100 100",
        "1 990030 100 100",
        "2 990020 100 100",
        "3 990020 100 100",
    ];
    let bars = table("bar_close_time stock.ticker open close", &bars);
    let options = ["--graph", &address, "--cash", "10000"];
    let lines = replay_with(STRATEGY, &bars, &options);
    assert_eq!(
        only(&lines, &["signal"]),
        [
            "1 signal is_supplier",
            "2 signal not_supplier",
            "4 signal not_supplier"
        ]
    );
    assert_eq!(plot(&lines, "total"), ["1", "1", "null", "0"]);
    // 봉이 끝난 때까지 알려진 관계만 묻는다. 두 번째 종목은 같은 답을 쓴다.
    let asked = questions.try_iter().collect::<Vec<_>>();
    let expected = [1, 2, 3].map(|minute| format!("SUPPLIERS 990010 {}", OPEN + 60 * minute));
    assert_eq!(asked, expected);
}

#[test]
fn a_replay_stops_when_the_server_does_not_answer() {
    // G03. 지난 봉에서 모름으로 넘어가면 사지 않은 까닭이 전략인지 서버인지 알 수 없다.
    let bars = table(
        "bar_close_time stock.ticker open close",
        &["1 990020 100 100"],
    );
    for (answer, reason) in [
        (None, "연결이 끊겼습니다"),
        (
            Some("ERROR 모르는 종목\n"),
            "뜻을 알 수 없는 답입니다: ERROR",
        ),
        (Some("{\"suppliers\":[]}\n"), "뜻을 알 수 없는 답입니다"),
    ] {
        let (address, _questions) = serve(&[answer]);
        let error = replay_error(STRATEGY, &bars, &["--graph", &address]);
        assert!(error.contains(reason), "{error}");
    }
    let error = replay_error(STRATEGY, &bars, &["--graph", "주소가 아님"]);
    assert!(error.contains("127.0.0.1:18301처럼"), "{error}");
}

#[test]
fn a_running_strategy_keeps_its_stop_loss_without_the_server() {
    // G03과 S-02. 답이 없는 동안은 모름이고, 손절은 관계와 상관없이 나간다.
    let (address, questions) = serve(&[
        Some("[]\n"),
        Some("[\"990020\"]\n"),
        None,
        Some("ERROR 준비 중\n"),
        Some("[\"990020\"]\n"),
    ]);
    let header = "bar_close_time stock.ticker open close";
    let bars = [
        "1 990020 100 100",
        "2 990020 100 100",
        "3 990020 100 100",
        "4 990020 100 97",
        "5 990020 96 100",
    ];
    let lines = bars.map(str::to_owned);
    let answers = stream(STRATEGY, &["--graph", &address], header, &lines);
    let signals = answers[1..6]
        .iter()
        .map(|answer| list(answer, "signals", "name").join(","));
    assert_eq!(
        signals.collect::<Vec<_>>(),
        ["not_supplier", "is_supplier", "", "", "is_supplier"]
    );
    let fills = answers[1..6]
        .iter()
        .map(|answer| list(answer, "fills", "side price reason").join(","));
    assert_eq!(
        fills.collect::<Vec<_>>(),
        ["", "", "buy 100 strategy", "", "sell 96 stop_loss"]
    );
    assert_eq!(questions.try_iter().count(), 5);
}

#[test]
fn a_column_and_the_server_cannot_both_be_used() {
    let bars = table(HEADER, &["1 990020 100 100 []"]);
    let error = replay_error(STRATEGY, &bars, &["--graph", "127.0.0.1:1"]);
    assert!(error.contains("--graph 중 하나만 쓰세요"), "{error}");
}
