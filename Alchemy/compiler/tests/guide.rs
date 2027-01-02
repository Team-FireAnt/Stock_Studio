//! `guide/ai-guide.md`의 코드가 실제 컴파일러와 어긋나지 않는지 본다. 이 글은 AI에게 그대로 간다.

use alchemy_compiler::{check, compile};
use alchemy_module::StrategyKind;

const GUIDE: &str = include_str!("../../guide/ai-guide.md");

/// `## 이름`부터 다음 제목 앞까지.
fn section(name: &str) -> &'static str {
    let after = GUIDE.split(&format!("\n## {name}\n")).nth(1);
    let after = after.unwrap_or_else(|| panic!("{name} 절이 없습니다."));
    after.split("\n## ").next().unwrap()
}

/// 표의 줄마다 칸을 준다. 제목과 가로줄은 뺀다.
fn rows(section: &str) -> impl Iterator<Item = Vec<&str>> {
    let is_row = |line: &&str| line.starts_with("| `") || line.contains(" | `");
    let cells = |line: &'static str| line.trim_matches('|').split(" | ").map(str::trim).collect();
    let section: &'static str = Box::leak(section.to_owned().into_boxed_str());
    section.lines().filter(is_row).map(cells)
}

/// 역따옴표 안의 코드.
fn codes(text: &str) -> Vec<&str> {
    text.split('`').skip(1).step_by(2).collect()
}

/// 문장 하나를 매매 전략에 넣는다.
fn trade(statement: &str) -> String {
    format!("trade\nguard {{ stop_loss = 3% }}\non candle(1m) {{\n    {statement}\n}}\n")
}

#[test]
fn every_program_runs_everywhere_and_says_its_kind() {
    let programs = GUIDE.split("```alchemy\n").skip(1);
    let programs = programs
        .map(|rest| rest.split("```").next().unwrap())
        .collect::<Vec<_>>();
    assert_eq!(programs.len(), 12);
    for program in programs {
        let kind = match compile(program) {
            Ok(compiled) => compiled.module.kind,
            Err(error) => panic!("{error}\n{program}"),
        };
        let first = program.lines().next().unwrap();
        assert_eq!(first, kind.name(), "{program}");
        // 화면, 백테스트, 켜 둔 전략 어디서나 돌아야 한다. 차트 전략도 같은 시세를 쓴다.
        assert!(
            check(program).contains("\"unsupported_modes\":[]"),
            "{program}"
        );
    }
}

#[test]
fn every_phrase_becomes_a_condition() {
    let conditions = rows(section("계산과 조건")).filter(|row| !row[0].starts_with('`'));
    let conditions = conditions
        .map(|row| codes(row[1])[0].to_owned())
        .collect::<Vec<_>>();
    assert_eq!(conditions.len(), 11);
    for condition in conditions {
        let source = trade(&format!("if {condition} {{ sell(1주) }}"));
        assert!(
            compile(&source).is_ok(),
            "{condition}: {:?}",
            compile(&source).err()
        );
    }
}

#[test]
fn every_order_and_drawing_is_accepted() {
    let orders = rows(section("사고팔기")).map(|row| codes(row[0])[0].to_owned());
    let orders = orders.collect::<Vec<_>>();
    assert_eq!(orders.len(), 6);
    for order in orders {
        let source = trade(&format!("if close > open {{ {order} }}"));
        assert!(
            compile(&source).is_ok(),
            "{order}: {:?}",
            compile(&source).err()
        );
    }
    let functions = rows(section("계산과 조건")).filter(|row| row[0].starts_with('`'));
    let functions = functions.flat_map(|row| {
        codes(row[0])
            .into_iter()
            .map(str::to_owned)
            .collect::<Vec<_>>()
    });
    let functions = functions.collect::<Vec<_>>();
    assert_eq!(functions.len(), 8);
    for function in functions {
        let call = function.replace("값", "volume").replace("가격", "close");
        let call = call.replace("(a, b)", "(close, open)");
        assert!(compile(&trade(&format!("a = {call}"))).is_ok(), "{call}");
    }
    for name in [
        "red", "orange", "yellow", "green", "blue", "purple", "gray", "black", "#2563EB",
    ] {
        assert!(section("차트와 알림").contains(name));
        for shape in ["circle", "star", "up", "down"] {
            let marker = format!("mark(close > open, \"Label\", \"{name}\", \"{shape}\", low)");
            assert!(compile(&trade(&marker)).is_ok(), "{marker}");
        }
    }
}

#[test]
fn every_value_and_unit_in_the_text_is_known() {
    for row in rows(section("값")) {
        for name in codes(row[0]) {
            let source = trade(&format!("a = {name}"));
            assert!(compile(&source).is_ok(), "{name}");
            assert!(
                check(&source).contains("\"unsupported_modes\":[]"),
                "{name}"
            );
        }
    }
    let line = section("숫자와 단위")
        .lines()
        .find(|line| line.starts_with("- 원:"))
        .unwrap();
    let literals = codes(line);
    assert_eq!(literals.len(), 8);
    for literal in literals {
        let source = trade(&format!("a = {literal}"));
        assert!(compile(&source).is_ok(), "{literal}");
    }
    for wrong in ["1억 5천만원", "100,000원", "3 %"] {
        assert!(compile(&trade(&format!("a = {wrong}"))).is_err(), "{wrong}");
    }
}

#[test]
fn every_mistake_reports_the_code_in_the_table() {
    let mistakes = rows(section("틀린 예")).collect::<Vec<_>>();
    assert_eq!(mistakes.len(), 12);
    for row in mistakes {
        let (code, expected) = (codes(row[0])[0], codes(row[1])[0]);
        match compile(&trade(code)) {
            Ok(_) => panic!("{code}: 걸려야 합니다."),
            Err(error) => assert_eq!(error.code, expected, "{code}: {error}"),
        }
    }
    let code_of = |source: &str| compile(source).unwrap_err().code;
    let body = "on candle(1m) {\n    if close > open { buy(10주) }\n}\n";
    assert_eq!(code_of(body), "E_GUARD");
    assert_eq!(code_of(&format!("chart\n{body}")), "E_KIND");
    assert_eq!(
        code_of("on candle(1m) {\n    draw(leader.close)\n}\n"),
        "E_LEADER"
    );
}

#[test]
fn what_is_said_about_kinds_holds() {
    let order = "on candle(1m) {\n    if close > open { sell(1주) }\n}\n";
    assert_eq!(compile(order).unwrap().module.kind, StrategyKind::Trade);
    // 비율과 비교할 때 0 이외의 무단위 수는 거절한다.
    assert_eq!(
        compile(&trade("signal a = close vs last.close >= 3"))
            .unwrap_err()
            .code,
        "E_UNIT"
    );
    assert!(compile(&trade("signal a = my.ratio <= -2%")).is_ok());
}
