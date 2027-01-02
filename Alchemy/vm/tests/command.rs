//! `alchemy-vm` 명령이 받는 것과 내보내는 것(명세 10.2·10.3·10.6, 접점 5장, 13.4의 V02·I01~I03, 13.11의 A-02).

mod common;

use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

use alchemy_compiler::compile;
use common::{
    at, closes, items, list, only, open_close, plot, replay, replay_error, replay_json,
    replay_with, run_vm, table, try_replay, Random, Scratch, OPEN, STOCK,
};

/// 앞 3봉의 평균을 넘으면 사고 아래로 내려가면 지정가로 절반을 판다. 결과의 모든 종류가 한 번씩 나온다.
const EVERYTHING: &str = "guard { stop_loss = 2% }
on candle(1m) {
    average = sma(close[1], 3)
    plot(average, \"빨강\")
    plot(change_from_prev_close_pct)
    hline(10000원, \"회색\")
    marker(crosses_above(close, average), \"위로\", \"노랑\", \"원\", low)
    signal 넘음 = close > average
    if close > average { buy(7주) }
    if close < average { sell(position.shares / 2, close + 20원, 2m) }
}
";

/// 종목 셋의 봉을 시각 순서로 섞은 표. 빈 칸과 빠진 봉이 섞여 있고 이틀에 걸친다.
fn made_up_table(seed: u64) -> String {
    let header = "bar_close_time stock.ticker open high low close volume prev_day_close \
        leader.close leader.prev_day_close leader.suppliers leader.customers";
    let mut random = Random(seed);
    let mut prices = [9_800, 10_000, 10_300];
    let mut leader = 50_000;
    let mut rows = Vec::new();
    for minute in (1..=390).chain(1441..=1700) {
        leader += (random.below(21) as i64 - 10) * 100;
        for (index, price) in prices.iter_mut().enumerate() {
            // 거래가 없던 분에는 봉이 없다.
            if random.below(25) == 0 {
                continue;
            }
            let open = *price;
            *price += (random.below(21) as i64 - 10) * 10;
            let (high, low) = (open.max(*price) + 10, open.min(*price) - 10);
            let close = match random.below(60) {
                0 => "-".to_string(),
                _ => price.to_string(),
            };
            let relation = ["null", "[]", "[\"990011\",\"990013\"]"][random.below(3) as usize];
            let volume = 1 + random.below(900);
            rows.push(format!(
                "{minute} 99001{} {open} {high} {low} {close} {volume} 10000 {leader} 50000 {relation} {relation}",
                index + 1
            ));
        }
    }
    table(header, &rows)
}

/// 선은 줄마다 나뉘어 오므로 종목과 이름으로 다시 잇는다.
fn join_plots<'a>(reports: impl IntoIterator<Item = &'a String>) -> BTreeMap<String, Vec<String>> {
    let mut plots = BTreeMap::<_, Vec<_>>::new();
    for report in reports {
        for (index, plot) in list(report, "plots", "code name color panel unit")
            .iter()
            .enumerate()
        {
            let points = list(report, "plots", "points").swap_remove(index);
            plots.entry(plot.clone()).or_default().push(points);
        }
    }
    plots
}

#[test]
fn lines_fed_one_by_one_add_up_to_the_file() {
    // I03, A-02
    let folder = Path::new(env!("CARGO_MANIFEST_DIR")).join("../examples");
    let mut sources = vec![EVERYTHING.to_string()];
    for entry in fs::read_dir(folder).unwrap() {
        let path = entry.unwrap().path();
        if path.extension().is_some_and(|extension| extension == "alc") {
            sources.push(fs::read_to_string(path).unwrap());
        }
    }
    assert_eq!(sources.len(), 12);
    let options = [
        "--cash", "200000", "--fee", "0.015", "--tax", "0.2", "--trace", "990012", "0",
    ];
    let until = (OPEN + 86_400).to_string();
    let options = [&options[..], &[&until]].concat();
    let compare = |source: &String, seed: u64| {
        let bars = made_up_table(seed);
        let whole = replay_json(source, &bars, &options);
        let scratch = Scratch::new();
        let strategy = scratch.write("strategy.alc", source);
        let output = run_vm(
            &[&[strategy.as_str(), "--stream"], &options[..]].concat(),
            &bars,
        );
        assert_eq!(output.code, Some(0), "{}", output.stdout);
        let lines = output.stdout.lines().map(str::to_owned).collect::<Vec<_>>();
        // 열 이름과 봉마다 한 줄이고, 끝나고는 기다리던 주문이 있던 종목만 한 줄씩 더 온다.
        let rows = bars.lines().count();
        assert!((rows..=rows + 3).contains(&lines.len()));
        let mut counts = Vec::new();
        for name in ["markers", "hlines", "signals", "fills", "unfilled", "trace"] {
            let parts = lines
                .iter()
                .flat_map(|line| items(line, name))
                .collect::<Vec<_>>();
            assert_eq!(parts, items(&whole, name), "{name}\n{source}");
            counts.push(parts.len());
        }
        // 같은 시각의 평가 금액은 나중에 온 것이 맞다.
        let mut equity = Vec::<(String, String)>::new();
        for point in lines.iter().flat_map(|line| items(line, "equity")) {
            let time = point.split("+09:00").next().unwrap().to_owned();
            equity.retain(|(other, _)| *other != time);
            equity.push((time, point));
        }
        let equity = equity
            .into_iter()
            .map(|(_, point)| point)
            .collect::<Vec<_>>();
        assert_eq!(equity, items(&whole, "equity"));
        let whole_plots = join_plots([&whole]);
        let joined = join_plots(&lines).into_iter().map(|(plot, points)| {
            let points = points.iter().map(|points| &points[1..points.len() - 1]);
            (
                plot,
                vec![format!("[{}]", points.collect::<Vec<_>>().join(" "))],
            )
        });
        assert_eq!(joined.collect::<BTreeMap<_, _>>(), whole_plots);
        for name in [
            "return_pct",
            "trade_count",
            "kind",
            "fill_model",
            "stop_mode",
        ] {
            assert_eq!(at(lines.last().unwrap(), name), at(&whole, name), "{name}");
        }
        counts
    };
    let counts = std::thread::scope(|scope| {
        let runs = sources.iter().enumerate().map(|(index, source)| {
            let compare = &compare;
            scope.spawn(move || compare(source, index as u64 + 1))
        });
        let runs = runs.collect::<Vec<_>>();
        runs.into_iter()
            .map(|run| run.join().unwrap())
            .collect::<Vec<_>>()
    });
    // 비교한 것이 비어 있지 않아야 뜻이 있다.
    assert!(counts[0].iter().all(|count| *count > 0), "{counts:?}");
}

#[test]
fn a_saved_module_runs_like_its_source() {
    // V02
    let bars = made_up_table(3);
    let scratch = Scratch::new();
    let table = scratch.write("bars.tsv", &bars);
    let options = ["--json", "--cash", "200000"];
    for (name, version) in [("chart\n", 2), ("", 1)] {
        let source = match version {
            2 => "chart\non candle(1m) {\n    폭 = stdev(close, 5)\n    plot(폭)\n    signal 넓음 = 폭 > 50원\n}\n",
            _ => "guard { stop_loss = 2% }\non candle(1m) {\n    signal 오름 = close > open\n    if close > sma(close[1], 3) { buy(7주) }\n}\n",
        };
        let text = compile(source).unwrap().module.to_text();
        assert!(
            text.starts_with(&format!("ALCHEMY {version} ")),
            "{name}{text}"
        );
        let run = |name: &str, content: &str| {
            let strategy = scratch.write(name, content);
            run_vm(&[&[strategy.as_str(), &table], &options[..]].concat(), "")
        };
        let from_source = run("strategy.alc", source);
        let from_module = run("strategy.module", &text);
        assert_eq!(from_source.code, Some(0), "{}", from_source.stdout);
        assert_eq!(from_source.stdout, from_module.stdout);
        // 고치거나 잘린 모듈은 이유를 말하고 돌지 않는다.
        for (from, to, reason) in [
            ("OUTPUTS\n", "GT 0 9999\nOUTPUTS\n", "아직 나오지 않은 노드"),
            ("OUTPUTS\n", "FUTURE 0 1\nOUTPUTS\n", "모르는 명령"),
            ("OUTPUTS\n", "\n", "올바르지 않은 명령"),
            ("ALCHEMY", "MODULE", "Alchemy 모듈이 아닙니다"),
        ] {
            let broken = run("broken.module", &text.replacen(from, to, 1));
            assert_eq!(broken.code, Some(1));
            assert!(
                at(&broken.stdout, "errors.0.message").contains(reason),
                "{}",
                broken.stdout
            );
        }
        let half = run("half.module", &text[..text.len() - 2]);
        assert!(
            at(&half.stdout, "errors.0.message").contains("잘렸습니다"),
            "{}",
            half.stdout
        );
    }
}

#[test]
fn bars_come_in_the_order_of_their_closing_times() {
    // I01
    let source = "on candle(1m) {\n    signal 있음 = close > 0원\n}\n";
    let run = |rows: &[&str], options: &[&str]| {
        try_replay(
            source,
            &table("bar_close_time stock.ticker close", rows),
            options,
        )
    };
    let cash = ["--cash", "1000"];
    let both = run(
        &["1 990010 10", "1 990020 10", "2 990020 10", "2 990010 10"],
        &cash,
    );
    assert_eq!(both.code, Some(0), "{}", both.stderr);
    for (rows, options, reason) in [
        (
            &["1 990010 10", "1 990010 10"][..],
            &cash[..],
            "입력 3행: 마감 시각은 중복 없이",
        ),
        (
            &["2 990010 10", "1 990010 10"],
            &[],
            "입력 3행: 마감 시각은 중복 없이",
        ),
        (
            &["2 990010 10", "1 990020 10"],
            &cash,
            "입력 3행: 여러 종목의 봉은 마감 시각 순서로",
        ),
        // 여러 종목을 섞는다고 하지 않았으면 종목이 바뀐 것은 파일이 섞인 것이다.
        (
            &["1 990010 10", "2 990020 10"],
            &[],
            "입력 3행: stock.ticker이(가) 앞의 봉과 다릅니다",
        ),
    ] {
        let output = run(rows, options);
        assert_eq!(output.code, Some(1));
        assert!(output.stderr.contains(reason), "{}", output.stderr);
    }
}

#[test]
fn a_bad_row_is_named_and_never_skipped() {
    let source =
        "on candle(1m) {\n    signal 있음 = close > 0원 and volume > 0주 and stock.vi.active\n}\n";
    let header = "bar_close_time\tclose\tvolume\tstock.vi.active\tmemo\n";
    let time = OPEN + 60;
    let check = |bars: &str, reason: &str| {
        let error = replay_error(source, bars, &[]);
        assert!(error.contains(reason), "{bars}\n{error}");
    };
    // 쓰지 않는 열에는 무엇이 있어도 된다. 빈 칸은 모름이다.
    let good = format!(
        "\u{feff}{header}{time}\t100\t3\ttrue\t아무 말\r\n{}\t\t\t\t",
        time + 60
    );
    assert_eq!(replay(source, &good), ["1 signal 있음"]);
    for (cells, reason) in [
        ("{t}\t100\t3\ttrue", "열 개수가 첫 줄과 다릅니다"),
        ("{t}\t100\t3\ttrue\t\t", "열 개수가 첫 줄과 다릅니다"),
        ("", "열 개수가 첫 줄과 다릅니다"),
        ("\t100\t3\ttrue\t", "마감 시각이 필요합니다"),
        (
            "{t}000\t100\t3\ttrue\t",
            "시각은 Unix 초로 적어야 합니다. 밀리초가 아닌지",
        ),
        ("{t}\t100원\t3\ttrue\t", "close: 단위 없는 0 이상의 수"),
        ("{t}\t-100\t3\ttrue\t", "close: 단위 없는 0 이상의 수"),
        ("{t}\t0\t3\ttrue\t", "close: 0보다"),
        ("{t}\t1.0000001\t3\ttrue\t", "close: 소수는 여섯 자리"),
        ("{t}\t99999999999999\t3\ttrue\t", "close: 담을 수 있는"),
        ("{t}\t100\t1.5\ttrue\t", "volume: 주 수는 정수여야"),
        ("{t}\t100\t3\tTRUE\t", "stock.vi.active에는 true 또는 false"),
    ] {
        let row = cells.replace("{t}", &time.to_string());
        check(&format!("{header}{row}\n"), &format!("입력 2행: {reason}"));
    }
    for (bars, reason) in [
        ("", "입력의 첫 줄에 열 이름이 필요합니다"),
        (
            "bar_close_time\tclose\n",
            "필요한 입력 열: stock.vi.active, volume",
        ),
        (
            "bar_close_time\tclose\tclose\n",
            "중복되거나 비어 있는 입력 열",
        ),
        ("bar_close_time\t\tclose\n", "중복되거나 비어 있는 입력 열"),
    ] {
        check(bars, reason);
    }
    // 시작한 시각이 있으면 봉의 길이가 전략과 맞는지 본다.
    let source = "on candle(5m) {\n    signal 있음 = close > 0원\n}\n";
    let bars = |start: i64| {
        format!(
            "bar_open_time\tbar_close_time\tclose\n{start}\t{}\t1\n",
            OPEN + 300
        )
    };
    assert_eq!(replay(source, &bars(OPEN)), ["1 signal 있음"]);
    assert!(replay_error(source, &bars(OPEN + 240), &[]).contains("봉 길이가 전략 주기와"));
}

#[test]
fn options_are_checked_before_anything_runs() {
    let missing = "/없는/파일";
    for (arguments, reason) in [
        (&[][..], "사용법"),
        (&[missing], "사용법"),
        (
            &[missing, missing, "--fast"],
            "쓸 수 없는 옵션입니다: --fast",
        ),
        (&[missing, missing, "--hits"], "--json과 함께"),
        (&[missing, missing, "--progress"], "--json과 함께"),
        (&[missing, missing, "--after", "5"], "--json과 함께"),
        (
            &[missing, missing, "--json", "--after", "잠깐"],
            "몇 분인지 정수로",
        ),
        (
            &[missing, "--stream", "--after", "5"],
            "쓸 수 없는 옵션입니다",
        ),
        (
            &[missing, missing, "--no-drawings"],
            "--json이나 --stream과 함께",
        ),
        (
            &[missing, missing, "--no-signals"],
            "--json이나 --stream과 함께",
        ),
        (
            &[missing, missing, "--json", "--memory-limit", "0"],
            "0보다 큰 MB",
        ),
        (
            &[missing, missing, "--external-fills"],
            "쓸 수 없는 옵션입니다",
        ),
        (&[missing, "--stream", "--json"], "쓸 수 없는 옵션입니다"),
        (
            &[missing, "--stream", "--halts", missing],
            "쓸 수 없는 옵션입니다",
        ),
        (&[missing, missing, "--fee", "0.1"], "--cash와 함께"),
        (&[missing, missing, "--cash", "0"], "0보다 큰 금액"),
        (
            &[missing, missing, "--cash", "1", "--tax", "100"],
            "0 이상 100 미만",
        ),
        (
            &[missing, missing, "--cash", "1", "--fee", "-1"],
            "0 이상 100 미만",
        ),
        (&[missing, missing, "--cash"], "--cash 뒤에 금액"),
        (&[missing, missing, "--trade-from", "내일"], "Unix 초"),
        (
            &[missing, missing, "--trace", "990010", "2", "1"],
            "시작이 끝보다",
        ),
        (
            &[missing, missing, "--stop-mode", "quote"],
            "bar_low_estimate 가운데 하나",
        ),
        (
            &[missing, "--stream", "--external-fills", "--cash", "1"],
            "계좌가 현금과 비용을",
        ),
        (
            &[
                missing,
                "--stream",
                "--external-fills",
                "--stop-mode",
                "bar_low_estimate",
            ],
            "지난 봉으로 어림할 때만",
        ),
    ] {
        let output = run_vm(arguments, "");
        assert_eq!(
            (output.code, output.stdout.as_str()),
            (Some(2), ""),
            "{arguments:?}"
        );
        assert!(
            output.stderr.contains(reason),
            "{arguments:?}\n{}",
            output.stderr
        );
    }
    let help = run_vm(&["--help"], "");
    assert_eq!(help.code, Some(0));
    assert!(help.stdout.starts_with("사용법"));
    let output = run_vm(&[missing, missing], "");
    assert_eq!(output.code, Some(1));
    assert!(output.stderr.contains("전략을 읽지 못했습니다"));
}

#[test]
fn a_failure_is_told_where_the_result_would_be() {
    let wrong = "on candle(1m) {\n    plot(그런것)\n}\n";
    let output = try_replay(wrong, "", &["--json"]);
    assert_eq!((output.code, output.stderr.as_str()), (Some(1), ""));
    assert_eq!(
        list(&output.stdout, "errors", "line column type"),
        ["2 10 E_NAME"]
    );
    assert_eq!(at(&output.stdout, "ok"), "false");
    assert!(replay_error(wrong, "", &[]).starts_with("2:10 E_NAME "));

    // 돌다가 멈추면 어느 종목의 어느 봉인지 적는다. 글자 출력에는 그 앞까지가 남는다.
    let too_big = "on candle(1m) {\n    큰값 = close * 900000000\n    plot(큰값)\n}\n";
    let bars = closes(&[102, 101, 100_000, 99]);
    let output = try_replay(too_big, &bars, &[]);
    assert_eq!(output.code, Some(1));
    assert_eq!(output.stdout.lines().count(), 2);
    let place = "990010의 2026-12-28 09:03에 끝난 봉(입력 4행)에서 멈췄습니다.";
    assert!(output.stderr.starts_with(place), "{}", output.stderr);
    let output = try_replay(too_big, &bars, &["--json"]);
    assert_eq!(output.code, Some(1));
    assert_eq!(at(&output.stdout, "plots"), "[]");
    assert!(at(&output.stdout, "errors.0.message").starts_with(place));
}

/// 한 실행이 메모리를 다 써서 다른 실행까지 멈추게 하지 않는다(명세 11.1, 13.4의 X07).
#[test]
fn a_run_that_grows_too_big_stops_by_itself() {
    // 긴 지표 하나는 1MB에 들어가서 여러 개를 쓴다.
    let averages = (1..=10)
        .map(|step| format!("sma(close + {step}원, 10000) < 1원"))
        .collect::<Vec<_>>()
        .join(" or ");
    let long = &format!(
        "guard {{ stop_loss = 3% }}\non candle(1m) {{\n    if {averages} {{ buy(1주) }}\n}}\n"
    );
    let rows = 1 << 16;
    let bars = closes(&vec![10_000; rows]);
    let fits = ["--json", "--memory-limit", "64"];
    assert_eq!(try_replay(long, &bars, &fits).code, Some(0));
    let output = try_replay(long, &bars, &["--json", "--memory-limit", "1"]);
    assert_eq!(output.code, Some(1));
    let message = at(&output.stdout, "errors.0.message");
    assert!(
        message.contains("메모리를 1MB 넘게 써서 멈췄습니다."),
        "{message}"
    );

    // 결과가 쌓이는 것도 센다.
    let noisy = "on candle(1m) {
    signal 하나 = close > 0원
    signal 둘 = close > 0원
}
";
    let output = try_replay(noisy, &bars, &["--json", "--memory-limit", "1"]);
    assert!(at(&output.stdout, "errors.0.message").contains("메모리를 1MB 넘게"));
    let quiet = ["--json", "--memory-limit", "1", "--no-signals"];
    let output = try_replay(noisy, &bars, &quiet);
    assert_eq!(
        (output.code, at(&output.stdout, "signals")),
        (Some(0), "[]".into())
    );

    // 켜 둔 전략은 넘은 그 줄의 답으로 알린다.
    let scratch = Scratch::new();
    let strategy = scratch.write("strategy.alc", long);
    let limited = [
        strategy.as_str(),
        "--stream",
        "--external-fills",
        "--memory-limit",
        "1",
    ];
    let output = run_vm(&limited, &bars);
    let answers = output.stdout.lines().collect::<Vec<_>>();
    let (last, before) = answers.split_last().unwrap();
    assert!(before.iter().all(|answer| at(answer, "ok") == "true"));
    assert!(at(last, "errors.0.message").contains("메모리를 1MB 넘게"));
    assert!(answers.len() < rows);
}

#[test]
fn progress_never_mixes_with_the_result() {
    let bars = made_up_table(1);
    let quiet = try_replay(EVERYTHING, &bars, &["--json", "--cash", "200000"]);
    let told = try_replay(
        EVERYTHING,
        &bars,
        &["--json", "--cash", "200000", "--progress"],
    );
    assert_eq!((quiet.stderr.as_str(), &quiet.stdout), ("", &told.stdout));
    let steps = told.stderr.lines().map(|line| {
        let number = line.strip_prefix("progress ").unwrap();
        number.parse::<f64>().unwrap()
    });
    let steps = steps.collect::<Vec<_>>();
    assert!((20..=100).contains(&steps.len()), "{}", steps.len());
    assert!(
        steps.windows(2).all(|pair| pair[1] - pair[0] > 0.009),
        "{steps:?}"
    );
    assert_eq!(steps.last(), Some(&1.0));
}

#[test]
fn orders_and_counts_start_at_the_given_time() {
    let source = "guard { stop_loss = 30% }
on candle(1m) {
    average = sma(close[1], 3)
    signal 넘음 = close > average
    plot(average)
    if close > average and close > 100원 { buy(1주) }
}
";
    let bars = closes(&[101, 102, 103, 104, 105, 106]);
    let from = (OPEN + 300).to_string();
    let lines = replay_with(source, &bars, &["--trade-from", &from]);
    // 앞의 봉은 지표를 준비한다. 그림과 신호는 그대로 나온다.
    assert_eq!(
        plot(&lines, "average"),
        ["null", "null", "null", "102", "103", "104"]
    );
    assert_eq!(only(&lines, &["signal"]).len(), 3);
    assert_eq!(
        only(&lines, &["intent", "fill"]),
        ["5 intent buy 1 strategy", "6 fill buy 1 106"]
    );
    let count = |options: &[&str]| {
        let json = replay_json(source, &bars, &[&["--hits"], options].concat());
        let hits = list(&json, "condition_hits.conditions", "text hits").join(", ");
        format!("{} | {hits}", at(&json, "condition_hits.bars"))
    };
    // 신호에 적은 조건과 주문에 적은 조건을 적힌 순서대로 센다.
    assert_eq!(
        count(&[]),
        "6 | close > average 3, close > average 3, close > 100원 6"
    );
    assert_eq!(
        count(&["--trade-from", &from]),
        "2 | close > average 2, close > average 2, close > 100원 2"
    );
    assert!(!replay_json(source, &bars, &[]).contains("condition_hits"));
}

#[test]
fn a_trace_covers_only_the_requested_bars() {
    let source = "guard { stop_loss = 3% }
on candle(1m) {
    if close > open and close[2] > 100원 { buy(10주) }
}
";
    let bars = open_close(&[(100, 101), (101, 102), (102, 103), (104, 104), (104, 105)]);
    let from = (OPEN + 180).to_string();
    let to = (OPEN + 240).to_string();
    let json = replay_json(source, &bars, &["--trace", STOCK, &from, &to]);
    assert_eq!(list(&json, "trace", "bar_close_time"), ["09:03", "09:04"]);
    assert_eq!(
        list(&json, "trace", "conditions")[0],
        "[{text:close > open left:103 right:102 unit:원 passed:true} \
          {text:close[2] > 100원 left:101 right:100 unit:원 passed:true}]"
    );
    assert_eq!(
        list(&json, "trace", "position"),
        [
            "{shares:0 avg_entry_price:null return_pct:null}",
            "{shares:10 avg_entry_price:104 return_pct:0}"
        ]
    );
    assert!(
        replay_json(source, &bars, &["--trace", "990099", &from, &to]).contains("\"trace\":[]")
    );
}
