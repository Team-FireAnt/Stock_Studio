//! 기준 종목 선언과 종목 검색 결과의 연결(R20, R25, LEX-06·07·17).
use alchemy_compiler::{compile, StockCatalog};
use alchemy_module::json::Json;

const STOCKS: &str = r#"{"stocks":[
    {"code":"005930","name":"삼성전자","market":"KOSPI"},
    {"code":"000660","name":"SK하이닉스"},
    {"code":"005930","name":"삼성전자"}
]}"#;

fn source(name: &str) -> String {
    format!("chart\nleader = \"{name}\"\non candle(1m) {{\n    signal watch = has(leader.suppliers, stock) and leader.close vs leader.last.close >= 3%\n}}\n")
}

#[test]
fn an_exact_name_and_its_code_build_the_same_module() {
    let stocks = StockCatalog::from_json(STOCKS).unwrap();
    for (name, code) in [
        ("삼성전자", "005930"),
        ("SK하이닉스", "000660"),
        (" sk하이닉스 ", "000660"),
    ] {
        let named = source(name);
        let expected = compile(&source(code)).unwrap();
        stocks.validate(&named).unwrap();
        let actual = stocks.compile(&named).unwrap();
        assert_eq!(actual.module.to_text(), expected.module.to_text());
        assert_eq!(actual.module.leader.as_deref(), Some(code));
        assert_eq!(actual.leader.unwrap().code, code);

        let text = stocks.check(&named);
        let check = Json::parse(&text).unwrap();
        let leader = check.get("leader").unwrap();
        assert_eq!(leader.get("code").unwrap().as_str(), Some(code));
        let position = |field| leader.get(field).unwrap().as_integer().unwrap();
        assert_eq!((position("line"), position("column")), (2, 10));
        assert_eq!(
            (position("end_line"), position("end_column")),
            (2, 12 + name.chars().count() as i64)
        );
    }
}

#[test]
fn never_guess_from_a_partial_unknown_or_ambiguous_name() {
    let stocks = StockCatalog::from_json(STOCKS).unwrap();
    for name in [
        "삼성",
        "없는회사",
        "삼성 전자",
        "",
        "삼성\u{200b}전자",
        "00593",
    ] {
        let text = source(name);
        let error = stocks.compile(&text).unwrap_err();
        assert_eq!(error.code, "E_LEADER");
        assert_eq!((error.span.start.line, error.span.start.column), (2, 10));
        assert_eq!(error.span.end.column, 12 + name.chars().count());
        assert_eq!(stocks.validate(&text).unwrap_err(), error);
        assert!(stocks.check(&text).contains(r#""type":"E_LEADER""#));
    }
    assert_eq!(compile(&source("삼성전자")).unwrap_err().code, "E_LEADER");
    let ambiguous = StockCatalog::from_json(
        r#"{"stocks":[
        {"code":"990010","name":"동명기업"},
        {"code":"990020","name":"동명기업"},
        {"code":"990010","name":"동명기업"}
    ]}"#,
    )
    .unwrap();
    let error = ambiguous.compile(&source("동명기업")).unwrap_err();
    assert_eq!(error.code, "E_LEADER");
    assert!(error.message.contains("여러 개"));
    ambiguous.compile(&source("990020")).unwrap();
}

#[test]
fn malformed_catalog_rows_do_not_hide_an_ambiguous_match() {
    for bad in [
        r#"{}"#,
        r#"{"stocks":[{"code":5930,"name":"삼성전자"}]}"#,
        r#"{"stocks":[{"code":"005930","name":"삼성전자"},{"code":"bad","name":"삼성전자"}]}"#,
        r#"{"stocks":[{"code":"005930","name":"  "}]}"#,
    ] {
        assert!(StockCatalog::from_json(bad).is_err(), "{bad}");
    }
}

#[test]
fn saving_pins_only_the_declared_name_for_replay() {
    let stocks = StockCatalog::from_json(STOCKS).unwrap();
    for newline in ["\n", "\r\n", "\r"] {
        let original = "\u{feff}// leader = \"삼성전자\" 📈\nchart\n\n\tleader  =  \"삼성전자\" // 삼성전자\non candle(1m) { draw(leader.close) }".replace('\n', newline);
        let saved = stocks.resolve_source(&original).unwrap();
        assert_eq!(
            saved,
            original.replace("  \"삼성전자\" //", "  \"005930\" //")
        );
        assert_eq!(stocks.resolve_source(&saved).unwrap(), saved);
        assert_eq!(
            compile(&saved).unwrap().module.to_text(),
            stocks.compile(&original).unwrap().module.to_text()
        );
    }
    let comment = "on candle(1m) { draw(close) } // leader = \"삼성전자\"";
    assert_eq!(stocks.resolve_source(comment).unwrap(), comment);
    assert_eq!(
        stocks.resolve_source(&source("삼성")).unwrap_err().code,
        "E_LEADER"
    );
}

#[test]
fn a_code_has_priority_and_invalid_codes_cannot_be_aliases() {
    let catalog = StockCatalog::from_json(
        r#"{"stocks":[
        {"code":"990010","name":"005930"},
        {"code":"990020","name":"00593"},
        {"code":"990030","name":"00593a"},
        {"code":"990040","name":"3세대 기업"}
    ]}"#,
    )
    .unwrap();
    for code in ["005930", "00593A"] {
        assert_eq!(
            catalog
                .compile(&source(code))
                .unwrap()
                .module
                .leader
                .as_deref(),
            Some(code)
        );
    }
    for invalid in ["00593", "00593a", " 005930 "] {
        assert_eq!(
            catalog.compile(&source(invalid)).unwrap_err().code,
            "E_LEADER"
        );
    }
    catalog.validate(&source("3세대 기업")).unwrap();
}

#[test]
fn the_name_example_can_be_replayed_without_a_catalog() {
    let catalog =
        StockCatalog::from_json(include_str!("../../examples/leader-by-name/stocks.json")).unwrap();
    let named = include_str!("../../examples/leader-by-name/chart.alc");
    let saved = catalog.resolve_source(named).unwrap();
    assert!(saved.contains(r#"leader = "005930""#));
    assert_eq!(
        catalog.compile(named).unwrap().module.to_text(),
        compile(&saved).unwrap().module.to_text()
    );
}
