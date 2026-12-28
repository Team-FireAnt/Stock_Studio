//! 수식을 화면에 보여 줄 코드로 되돌린다. 띄어쓰기는 원래 코드와 다를 수 있다.

use crate::module::Unary;

use super::parser::{operator, Expr, ExprId, ExprKind};

// ---------------------------------------------------------------------------
// 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
// ---------------------------------------------------------------------------

pub(super) fn format_expression(expressions: &[Expr<'_>], id: ExprId) -> String {
    let expression = &expressions[id];
    let token = &expression.token.text;
    let priority = find_priority(expression);
    match &expression.kind {
        ExprKind::Literal => token.to_string(),
        ExprKind::Name(name) => name.to_string(),
        ExprKind::Call(arguments) => {
            let arguments = arguments
                .iter()
                .map(|argument| format_expression(expressions, *argument))
                .collect::<Vec<_>>();
            format!("{token}({})", arguments.join(", "))
        }
        ExprKind::History(input, lag) => {
            let input = format_operand(expressions, *input, HIGHEST_PRIORITY);
            format!("{input}[{}]", format_expression(expressions, *lag))
        }
        ExprKind::Unary(Unary::Neg, input) => {
            format!("-{}", format_operand(expressions, *input, priority))
        }
        ExprKind::Unary(Unary::Not, input) => {
            format!("not {}", format_operand(expressions, *input, priority))
        }
        ExprKind::Binary(_, left, right) => {
            // `(a > b) == true`에서 괄호를 빼면 비교를 잇달아 쓴 것이 되어 문법에 어긋난다.
            let left_minimum = if priority == COMPARE_PRIORITY {
                priority + 1
            } else {
                priority
            };
            let left = format_operand(expressions, *left, left_minimum);
            let right = format_operand(expressions, *right, priority + 1);
            format!("{left} {token} {right}")
        }
    }
}

// ---------------------------------------------------------------------------
// 도우미: 이 파일 안에서만 쓴다. pub을 붙이지 않는다.
// ---------------------------------------------------------------------------

const NOT_PRIORITY: u8 = 3;
const COMPARE_PRIORITY: u8 = 4;
const NEGATE_PRIORITY: u8 = 7;
const HIGHEST_PRIORITY: u8 = 8;

fn find_priority(expression: &Expr<'_>) -> u8 {
    match expression.kind {
        ExprKind::Unary(Unary::Not, _) => NOT_PRIORITY,
        ExprKind::Unary(Unary::Neg, _) => NEGATE_PRIORITY,
        ExprKind::Binary(..) => {
            operator(expression.token.kind).map_or(HIGHEST_PRIORITY, |(priority, _)| priority)
        }
        _ => HIGHEST_PRIORITY,
    }
}

/// 괄호를 빼면 계산 순서가 달라지는 곳에만 괄호를 붙인다.
fn format_operand(expressions: &[Expr<'_>], id: ExprId, minimum: u8) -> String {
    let text = format_expression(expressions, id);
    if find_priority(&expressions[id]) < minimum {
        return format!("({text})");
    }
    text
}
