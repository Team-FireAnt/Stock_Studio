//! Alchemy 소스를 검사하고 실행 계획으로 바꾼다. 시세나 계좌를 직접 읽지 않는다. 같은 소스와 종목 목록에는 항상 같은 결과가 나온다.
//!
//! 소스는 `lexer` → `parser` → `checker`와 `statements`를 차례로 지난다. 첫 오류 하나에서 멈춘다.

mod cards;
mod checker;
mod diagnostic;
mod lexer;
mod literal;
mod names;
mod parser;
mod report;
mod source_fields;
mod source_text;
mod statements;
mod stock_catalog;
mod types;
mod warmup;

use std::borrow::Cow;

use alchemy_module::fixed::SCALE;
use alchemy_module::{Kind, Module, StrategyKind};

pub use cards::{Card, CardKind, CardValue};
pub use diagnostic::{Diagnostic, Position, Span};
pub use parser::Leader;
pub use report::{check, write_check, write_errors, write_source_check};
pub use stock_catalog::StockCatalog;
pub use warmup::Warmup;

use checker::Checker;
use diagnostic::Result;
use lexer::Token;
use literal::read_number;
use parser::{ExprKind, Program};

/// 검사를 통과한 소스에서 알아낸 것.
#[derive(Debug, Clone)]
pub struct Compiled {
    pub module: Module,
    /// 소스에 적힌 기준 종목과 그 자리(결정 R20).
    pub leader: Option<Leader>,
    pub warmup: Warmup,
    pub cards: Vec<Card>,
}

/// 모듈 형식에 없는 입력도 원문의 타입과 위치는 검사한다.
/// 검사 전용 노드가 실행이나 직렬화로 넘어가지 않게 이 구조체는 공개하지 않는다.
struct Analysis {
    draft: Compiled,
    unavailable: Option<Diagnostic>,
    leader_previous: bool,
}

/// 현재 모듈에 담을 수 있는 실행 계획만 반환한다.
pub fn compile(source: &str) -> Result<Compiled> {
    StockCatalog::default().compile(source)
}

/// 실행 환경과 관계없이 소스의 문법과 단위를 검사한다.
pub fn validate(source: &str) -> Result<()> {
    StockCatalog::default().validate(source)
}

impl StockCatalog {
    /// 종목명을 코드로 확정하고 실행할 수 있는 모듈을 만든다.
    pub fn compile(&self, source: &str) -> Result<Compiled> {
        let analysis = analyze(source, self)?;
        match analysis.unavailable {
            Some(error) => Err(error),
            None => Ok(analysis.draft),
        }
    }

    /// 주어진 종목 목록으로 소스의 문법과 단위를 검사한다.
    pub fn validate(&self, source: &str) -> Result<()> {
        analyze(source, self).map(|_| ())
    }
}

fn analyze(source: &str, stocks: &StockCatalog) -> Result<Analysis> {
    let source = normalize(source);
    let program = parser::parse(&source, stocks)?;
    let kind = decide_kind(&program)?;
    let minutes = read_period(&program.period)?;
    let mut checker = Checker::new(&program, kind, minutes);
    if let Some(guard) = &program.guard {
        checker.guard(guard)?;
    }
    for statement in &program.statements {
        checker.statement(statement)?;
    }
    let cards = cards::make_cards(&checker, program.guard.as_ref());
    let mut module = checker.module;
    if program.kind.is_some() || module.needs_version_2() {
        module.version = 2;
    }
    Ok(Analysis {
        unavailable: checker.unavailable,
        leader_previous: checker.leader_previous,
        draft: Compiled {
            warmup: warmup::count_warmup(&module),
            module,
            leader: program.leader,
            cards,
        },
    })
}

/// 줄바꿈을 LF로 통일하고 맨 앞의 BOM을 뺀다. 진단의 줄과 칸은 이 글자를 기준으로 센다.
fn normalize(source: &str) -> Cow<'_, str> {
    let source = source.strip_prefix('\u{feff}').unwrap_or(source);
    if !source.contains('\r') {
        return Cow::Borrowed(source);
    }
    Cow::Owned(source.replace("\r\n", "\n").replace('\r', "\n"))
}

fn read_period(token: &Token<'_>) -> Result<u16> {
    let (kind, value) = read_number(token)?;
    let minutes = u16::try_from(value / SCALE)
        .ok()
        .filter(|minutes| kind == Kind::Duration && *minutes > 0);
    minutes.ok_or_else(|| {
        token.error(
            "E_TYPE",
            "봉 길이는 1~65535분을 candle(1m)이나 candle(60m)처럼 적으세요.",
        )
    })
}

/// 전략의 종류를 정한다(명세 4.10). 주석과 글자는 보지 않고 코드에 쓴 이름만 본다.
fn decide_kind(program: &Program<'_>) -> Result<StrategyKind> {
    let names = || {
        program.expressions.iter().filter_map(|expression| {
            let ExprKind::Name(name) = &expression.kind else {
                return None;
            };
            Some((source_fields::find(name)?, &expression.token))
        })
    };
    let orders = program.expressions.iter().filter_map(|expression| {
        let is_order = matches!(expression.kind, ExprKind::Call(_))
            && matches!(expression.token.text.as_ref(), "buy" | "sell");
        is_order.then_some(&expression.token)
    });
    let positions = names().filter_map(|(field, token)| field.is_position().then_some(token));
    let guard = program.guard.iter().map(|guard| &guard.token);
    let first_trading = find_first(guard.chain(orders).chain(positions));
    let first_fill =
        find_first(names().filter_map(|(field, token)| field.is_fill().then_some(token)));

    let detected = match first_trading {
        Some(_) => StrategyKind::Trade,
        None => StrategyKind::Chart,
    };
    let kind = program.kind.unwrap_or(detected);
    match (kind, first_trading, first_fill) {
        (StrategyKind::Chart, Some(token), _) => Err(token.error(
            "E_KIND",
            format!(
                "차트 전략에서는 주문, 손절, 보유 상태를 쓸 수 없습니다: {}. 이 줄을 지우거나 첫 줄을 trade로 바꾸세요.",
                token.text
            ),
        )),
        (StrategyKind::Trade, _, Some(token)) => Err(token.error(
            "E_KIND",
            "매매 기록(fill)은 차트 전략에서만 읽을 수 있습니다. 이 전략의 보유는 my.shares로 읽거나, 그리는 코드를 따로 chart 전략으로 나누세요.",
        )),
        _ => Ok(kind),
    }
}

fn find_first<'t, 'a: 't>(tokens: impl Iterator<Item = &'t Token<'a>>) -> Option<&'t Token<'a>> {
    tokens.min_by_key(|token| (token.span.start.line, token.span.start.column))
}
