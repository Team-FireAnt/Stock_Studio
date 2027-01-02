//! 식을 화면에 보여 줄 글자로 되돌린다. 띄어쓰기는 원래 소스와 다를 수 있고, 뜻이 달라지는 곳에만 괄호를 붙인다.

use std::collections::HashMap;

use crate::parser::{find_operator, priority, Expr, ExprId, ExprKind};

/// 이보다 긴 식은 카드에 풀어 쓰지 않는다. 변수를 거듭 이어 쓴 코드가 글자를 끝없이 늘릴 수 있어서다.
const MAX_UNFOLDED_STEPS: usize = 60;

/// 소스에 적힌 그대로 보여 준다. 변수는 이름으로 남는다.
pub fn format_expression(expressions: &[Expr<'_>], id: ExprId) -> String {
    let no_variables = HashMap::new();
    let mut writer = Writer::new(expressions, &no_variables, usize::MAX);
    writer.expression(id);
    writer.text
}

/// 변수를 그 정의로 바꿔 쓴 글자와, 그 안에 보이는 숫자들의 식. 너무 길면 변수를 이름으로 남긴다.
pub fn unfold_expression(
    expressions: &[Expr<'_>],
    variables: &HashMap<&str, ExprId>,
    id: ExprId,
) -> (String, Vec<ExprId>) {
    let mut writer = Writer::new(expressions, variables, MAX_UNFOLDED_STEPS);
    writer.expression(id);
    if writer.steps_left > 0 {
        return (writer.text, writer.numbers);
    }
    let no_variables = HashMap::new();
    let mut writer = Writer::new(expressions, &no_variables, usize::MAX);
    writer.expression(id);
    (writer.text, writer.numbers)
}

struct Writer<'w, 'a> {
    expressions: &'w [Expr<'a>],
    variables: &'w HashMap<&'w str, ExprId>,
    text: String,
    /// 적은 순서대로의 숫자 리터럴.
    numbers: Vec<ExprId>,
    steps_left: usize,
}

impl<'w, 'a> Writer<'w, 'a> {
    fn new(
        expressions: &'w [Expr<'a>],
        variables: &'w HashMap<&'w str, ExprId>,
        steps_left: usize,
    ) -> Self {
        Self {
            expressions,
            variables,
            text: String::new(),
            numbers: Vec::new(),
            steps_left,
        }
    }

    fn expression(&mut self, id: ExprId) {
        self.steps_left = self.steps_left.saturating_sub(1);
        if self.steps_left == 0 {
            return;
        }
        let id = self.resolve(id);
        let expression = &self.expressions[id];
        let token = &expression.token;
        match &expression.kind {
            ExprKind::Literal => {
                if token.text.starts_with(|first: char| first.is_ascii_digit()) {
                    self.numbers.push(id);
                }
                self.text.push_str(&token.text);
            }
            ExprKind::Name(name) => self.text.push_str(name),
            ExprKind::Call(arguments) => {
                self.text.push_str(&token.text);
                self.text.push('(');
                for (index, argument) in arguments.iter().enumerate() {
                    if index > 0 {
                        self.text.push_str(", ");
                    }
                    self.expression(*argument);
                }
                self.text.push(')');
            }
            ExprKind::History(input, bars) => {
                self.operand(*input, priority::HIGHEST);
                self.text.push('[');
                self.expression(*bars);
                self.text.push(']');
            }
            ExprKind::Negate(input) => {
                self.text.push('-');
                self.operand(*input, priority::NEGATE);
            }
            ExprKind::Not(input) => {
                self.text.push_str("not ");
                self.operand(*input, priority::NOT);
            }
            ExprKind::Binary(_, left, right) => {
                let own = find_priority(expression);
                // `(a > b) == true`에서 괄호를 빼면 비교를 잇달아 쓴 것이 되어 문법에 어긋난다.
                let left_minimum =
                    own + u8::from(matches!(own, priority::COMPARE | priority::RELATIVE));
                self.operand(*left, left_minimum);
                self.text.push(' ');
                self.text.push_str(&token.text);
                self.text.push(' ');
                self.operand(*right, own + 1);
            }
        }
    }

    fn operand(&mut self, id: ExprId, minimum: u8) {
        let needs_brackets = find_priority(&self.expressions[self.resolve(id)]) < minimum;
        if needs_brackets {
            self.text.push('(');
        }
        self.expression(id);
        if needs_brackets {
            self.text.push(')');
        }
    }

    /// 변수 이름이면 그 정의를 따라간다. 변수는 앞에서 정의한 것만 쓸 수 있어 언젠가 끝난다.
    fn resolve(&self, mut id: ExprId) -> ExprId {
        while let ExprKind::Name(name) = &self.expressions[id].kind {
            let Some(definition) = self.variables.get(name.as_ref()) else {
                break;
            };
            id = *definition;
        }
        id
    }
}

fn find_priority(expression: &Expr<'_>) -> u8 {
    match expression.kind {
        ExprKind::Not(_) => priority::NOT,
        ExprKind::Negate(_) => priority::NEGATE,
        ExprKind::Binary(..) => {
            find_operator(&expression.token).map_or(priority::HIGHEST, |(priority, _)| priority)
        }
        _ => priority::HIGHEST,
    }
}
