//! 화면의 조건 카드를 만든다(명세 4.10, 화면 명세 FE-STRAT-09).
//!
//! 카드의 글자에는 변수를 풀어 쓴다. 그래야 코드를 보지 않아도 무슨 조건인지 알 수 있고, 고칠 숫자가 카드 안에 보인다.
//! 숫자의 자리는 단위를 뺀 숫자만 가리킨다. 화면이 그 자리를 새 숫자로 바꾸면 단위는 그대로 남는다.

use std::collections::{HashMap, HashSet};

use alchemy_module::{Output, Side};

use crate::checker::Checker;
use crate::diagnostic::{Position, Span};
use crate::literal::split_number;
use crate::parser::{ExprId, Guard};
use crate::source_text::unfold_expression;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum CardKind {
    Buy,
    Sell,
    StopLoss,
}

impl CardKind {
    pub fn name(self) -> &'static str {
        match self {
            Self::Buy => "buy",
            Self::Sell => "sell",
            Self::StopLoss => "stop_loss",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Card {
    pub kind: CardKind,
    pub text: String,
    /// `text`에 나오는 순서대로의 숫자.
    pub values: Vec<CardValue>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CardValue {
    /// 단위를 뺀 숫자. 소스의 `span`에 있는 글자와 같다.
    pub text: String,
    /// 소스에 적힌 그대로다. `80000KRW`는 `KRW`이고 `5m`은 `m`이다. 화면이 이것으로 `text`에서 숫자를 찾는다.
    pub unit: String,
    pub span: Span,
}

/// 사고파는 조건마다 한 장씩 적힌 순서대로 만들고, 손절은 맨 뒤에 둔다.
pub fn make_cards(checker: &Checker<'_, '_>, guard: Option<&Guard<'_>>) -> Vec<Card> {
    let variables = checker
        .variables
        .iter()
        .map(|(name, (id, _))| (*name, *id))
        .collect::<HashMap<_, _>>();
    let make = |kind: CardKind, prefix: &str, id: ExprId| {
        let (text, numbers) = unfold_expression(checker.expressions, &variables, id);
        Card {
            kind,
            text: format!("{prefix}{text}"),
            values: numbers
                .into_iter()
                .map(|number| read_value(checker, number))
                .collect(),
        }
    };

    let mut cards = Vec::new();
    let mut visited = HashSet::new();
    for output in &checker.module.outputs {
        let Output::Order(order) = output else {
            continue;
        };
        let kind = match order.side {
            Side::Buy => CardKind::Buy,
            Side::Sell => CardKind::Sell,
        };
        for node in checker.module.split_conditions(order.test) {
            if visited.insert((kind, node)) {
                cards.push(make(kind, "", checker.sources[&node]));
            }
        }
    }
    if let Some(guard) = guard {
        cards.push(make(CardKind::StopLoss, "stop_loss = ", guard.stop_loss));
    }
    cards
}

fn read_value(checker: &Checker<'_, '_>, id: ExprId) -> CardValue {
    let token = &checker.expressions[id].token;
    let parts = split_number(&token.text);
    let start = token.span.start;
    CardValue {
        text: parts.digits.into(),
        unit: parts.unit.into(),
        span: Span {
            start,
            end: Position {
                line: start.line,
                column: start.column + parts.digits.len(),
            },
        },
    }
}
