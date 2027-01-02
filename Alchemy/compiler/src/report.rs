//! 검사 결과를 화면과 서버가 읽는 JSON으로 적는다(명세 4.10, 10.7, 화면 명세 8.2 "코드 검사의 결과").

use alchemy_module::json::JsonWriter;
use alchemy_module::{Field, Module};

use crate::{analyze, Compiled, Diagnostic, Span, StockCatalog};

/// 장중 실행이 받는 봉 길이(명세 10.8).
const LIVE_MINUTES: [u16; 1] = [1];
/// 기간 백테스트가 받는 봉 길이(명세 10.8).
const BACKTEST_MINUTES: [u16; 5] = [1, 5, 15, 30, 60];

/// 소스를 검사한 결과를 JSON 한 줄로 준다.
pub fn check(source: &str) -> String {
    StockCatalog::default().check(source)
}

pub fn write_check(writer: &mut JsonWriter<'_>, result: &Result<Compiled, Diagnostic>) {
    write_result(writer, result.as_ref(), false, false);
}

/// CLI에서 검사 성공 여부와 실행 가능 여부를 구분한다.
pub fn write_source_check(writer: &mut JsonWriter<'_>, source: &str) -> bool {
    StockCatalog::default().write_source_check(writer, source)
}

impl StockCatalog {
    /// 검사 결과에 확정한 코드와 원문에서의 위치를 함께 기록한다.
    pub fn check(&self, source: &str) -> String {
        let mut writer = JsonWriter::new();
        self.write_source_check(&mut writer, source);
        writer.into_string()
    }

    pub fn write_source_check(&self, writer: &mut JsonWriter<'_>, source: &str) -> bool {
        match analyze(source, self) {
            Ok(analysis) => {
                write_result(
                    writer,
                    Ok(&analysis.draft),
                    analysis.unavailable.is_some(),
                    analysis.leader_previous,
                );
                true
            }
            Err(error) => {
                write_result(writer, Err(&error), false, false);
                false
            }
        }
    }
}

fn write_result(
    writer: &mut JsonWriter<'_>,
    result: Result<&Compiled, &Diagnostic>,
    unavailable: bool,
    leader_previous: bool,
) {
    let compiled = result.ok();
    let module = compiled.map(|compiled| &compiled.module);
    let fields = module.map(Module::fields).unwrap_or_default();
    writer.begin_object();
    writer.key("ok");
    writer.bool(compiled.is_some());
    writer.key("interval");
    writer.optional_string(
        module
            .map(|module| format!("{}m", module.minutes))
            .as_deref(),
    );
    writer.key("errors");
    write_errors(writer, result.err());
    writer.key("kind");
    writer.optional_string(module.map(|module| module.kind.name()));
    writer.key("required_fields");
    writer.begin_array();
    let mut columns = module.map(Module::required_columns).unwrap_or_default();
    if leader_previous {
        columns.insert("leader.prev_day_close");
    }
    for column in columns {
        writer.string(column);
    }
    writer.end_array();
    writer.key("requirements");
    writer.begin_object();
    let mut require = |name: &str, is_required: bool| {
        writer.key(name);
        writer.bool(is_required);
    };
    require(
        "leader",
        leader_previous || fields.iter().any(|field| field.is_leader()),
    );
    require("relations", fields.iter().any(|field| field.is_relation()));
    // 체결마다 계산하는 문법(on tick)은 없다. 체결가 손절은 코드가 아니라 실행 설정이 정한다.
    require("ticks", false);
    require("fills", fields.iter().any(|field| field.is_fill()));
    writer.end_object();
    writer.key("leader");
    match compiled.and_then(|compiled| compiled.leader.as_ref()) {
        Some(leader) => {
            writer.begin_object();
            writer.key("code");
            writer.string(&leader.code);
            write_span(writer, leader.span);
            writer.end_object();
        }
        None => writer.null(),
    }
    let warmup = compiled.map(|compiled| compiled.warmup);
    writer.key("warmup_bars");
    writer.integer(warmup.map_or(0, |warmup| i64::from(warmup.bars)));
    writer.key("warmup_capped");
    writer.bool(warmup.is_some_and(|warmup| warmup.is_capped));
    writer.key("warmup_from_day_start");
    writer.bool(warmup.is_some_and(|warmup| warmup.from_day_start));
    writer.key("cards");
    writer.begin_array();
    for card in compiled.into_iter().flat_map(|compiled| &compiled.cards) {
        writer.begin_object();
        writer.key("kind");
        writer.string(card.kind.name());
        writer.key("text");
        writer.string(&card.text);
        writer.key("values");
        writer.begin_array();
        for value in &card.values {
            writer.begin_object();
            writer.key("text");
            writer.string(&value.text);
            writer.key("unit");
            writer.string(&value.unit);
            write_span(writer, value.span);
            writer.end_object();
        }
        writer.end_array();
        writer.end_object();
    }
    writer.end_array();
    writer.key("unsupported_modes");
    writer.begin_array();
    for (mode, reason) in module
        .map(|module| find_unsupported_modes(module, unavailable))
        .unwrap_or_default()
    {
        writer.begin_object();
        writer.key("mode");
        writer.string(mode);
        writer.key("reason");
        writer.string(reason);
        writer.end_object();
    }
    writer.end_array();
    writer.end_object();
}

pub fn write_errors(writer: &mut JsonWriter<'_>, error: Option<&Diagnostic>) {
    writer.begin_array();
    if let Some(error) = error {
        writer.begin_object();
        write_span(writer, error.span);
        writer.key("type");
        writer.string(error.code);
        writer.key("message");
        writer.string(&error.message);
        writer.end_object();
    }
    writer.end_array();
}

fn write_span(writer: &mut JsonWriter<'_>, span: Span) {
    for (name, value) in [
        ("line", span.start.line),
        ("column", span.start.column),
        ("end_line", span.end.line),
        ("end_column", span.end.column),
    ] {
        writer.key(name);
        writer.integer(value as i64);
    }
}

/// 이 코드를 돌릴 수 없는 실행 방법과 까닭.
fn find_unsupported_modes(module: &Module, unavailable: bool) -> Vec<(&'static str, &'static str)> {
    let mut modes = Vec::new();
    // 우리 시세 표에 없는 값은 어느 경로에서도 넣어 줄 수 없다(명세 10.1). 명령줄에 넣는 TSV에는 직접 적을 수 있다.
    if unavailable || module.fields().into_iter().any(is_missing_in_our_data) {
        modes.extend([
            ("browser", "field_unavailable"),
            ("backtest", "field_unavailable"),
            ("live", "field_unavailable"),
        ]);
        return modes;
    }
    if !BACKTEST_MINUTES.contains(&module.minutes) {
        modes.push(("backtest", "interval_unavailable"));
    }
    if !LIVE_MINUTES.contains(&module.minutes) {
        modes.push(("live", "interval_unavailable"));
    }
    modes
}

fn is_missing_in_our_data(field: Field) -> bool {
    matches!(
        field,
        Field::ReferencePrice
            | Field::StockExchange
            | Field::MarketName
            | Field::SidecarDirection
            | Field::SidecarStarted
            | Field::SidecarEnded
            | Field::ViActive
            | Field::ViStarted
            | Field::ViEnded
    )
}
