//! 문장을 확인하고 출력 명령을 만든다(명세 3.7, 3.10, 4.5).

use alchemy_module::fixed::SCALE;
use alchemy_module::limits::{MAX_BUYS, MAX_ORDER_SHARES, MAX_STOP_LOSS};
use alchemy_module::{
    BinaryOp, Field, Kind, Label, Limit, Node, Order, Output, Quantity, Side, Unit,
};

use crate::checker::{read_minutes, Checker, Value};
use crate::diagnostic::{Diagnostic, Result};
use crate::lexer::{Token, TokenKind};
use crate::literal::read_text;
use crate::names::{find_color, find_shape, is_function, is_reserved, suggest_order};
use crate::parser::{ExprId, ExprKind, Guard, Statement, STATEMENT_STARTS};
use crate::source_text::format_expression;

const PANEL_CONTENT: &str = "panel 안에는 draw과 line만 쓸 수 있습니다.";
const IF_CONTENT: &str = "if 안에는 buy(10주)나 sell(10주) 같은 주문만 한 개 이상 적습니다.";

impl<'p, 'a> Checker<'p, 'a> {
    pub fn guard(&mut self, guard: &Guard<'_>) -> Result<()> {
        let value = self.check(guard.stop_loss)?;
        let stop_loss = value
            .fixed
            .filter(|fixed| value.kind == Kind::Ratio && (1..=MAX_STOP_LOSS).contains(fixed));
        if stop_loss.is_none() {
            return Err(self.error_at(
                guard.stop_loss,
                "E_GUARD",
                "손절은 0%보다 크고 30% 이하인 고정된 비율이어야 합니다. stop_loss = 3%처럼 적으세요.",
            ));
        }
        self.module.stop_loss = stop_loss;
        if let Some(max_buys) = guard.max_buys {
            self.module.max_buys = self.max_buys(max_buys)?;
        }
        Ok(())
    }

    fn max_buys(&mut self, id: ExprId) -> Result<u32> {
        let value = self.check(id)?;
        value
            .fixed
            .filter(|fixed| value.kind == Kind::Number && fixed % SCALE == 0)
            .and_then(|fixed| u32::try_from(fixed / SCALE).ok())
            .filter(|count| (1..=MAX_BUYS).contains(count))
            .ok_or_else(|| {
                let reason = format!(
                    "나눠 사는 횟수는 1부터 {MAX_BUYS}까지의 정수여야 합니다. max_buys = 3처럼 단위 없이 적으세요."
                );
                self.error_at(id, "E_GUARD", reason)
            })
    }

    pub fn statement(&mut self, statement: &'p Statement<'a>) -> Result<()> {
        match statement {
            Statement::Bind(name, value) => self.bind(name, *value),
            Statement::Signal(name, test) => self.signal(name, *test),
            Statement::Call(call) => self.call_statement(*call),
            Statement::If(token, test, body) => self.condition(token, *test, body),
            Statement::Panel(call, body) => self.panel(*call, body),
        }
    }

    fn check_new_name(&self, token: &Token<'_>) -> Result<()> {
        let name = token.text.as_ref();
        if name == "leader" {
            return Err(token.error(
                "E_NAME",
                "leader 줄은 on 블록 안이 아니라 on 앞에 적으세요.",
            ));
        }
        if is_reserved(name) {
            return Err(token.error(
                "E_NAME",
                format!(
                    "언어가 쓰는 이름이라 다시 정의할 수 없습니다: {name}. 다른 이름을 쓰세요."
                ),
            ));
        }
        if self.variables.contains_key(name) || self.signals.contains(name) {
            return Err(token.error(
                "E_NAME",
                format!("이미 정의한 이름입니다: {name}. 이름은 한 번만 정의할 수 있으니 다른 이름을 쓰세요."),
            ));
        }
        Ok(())
    }

    fn bind(&mut self, name: &'p Token<'a>, id: ExprId) -> Result<()> {
        self.check_new_name(name)?;
        let value = self.check(id)?;
        self.variables.insert(&name.text, (id, value));
        self.module.outputs.push(Output::Eval(value.node));
        Ok(())
    }

    fn signal(&mut self, name: &'p Token<'a>, id: ExprId) -> Result<()> {
        self.check_new_name(name)?;
        let value = self.check(id)?;
        if value.kind != Kind::Bool {
            // 이름부터 식 끝까지 가리킨다. 신호라는 것이 드러나야 왜 틀렸는지 알 수 있다.
            return Err(Diagnostic::new(
                "E_TYPE",
                name.span.to(self.expressions[id].span),
                format!(
                    "신호에는 close > open 같은 조건이 필요합니다. 적힌 것: {}",
                    value.kind.name()
                ),
            ));
        }
        self.signals.insert(&name.text);
        self.module.outputs.push(Output::Signal {
            name: name.text.to_string(),
            test: value.node,
        });
        self.label_conditions(value.node);
        Ok(())
    }

    fn call_statement(&mut self, id: ExprId) -> Result<()> {
        let output = match self.expressions[id].token.text.as_ref() {
            "draw" => self.draw(id, "")?,
            "line" => self.line(id, "")?,
            "mark" => self.mark(id)?,
            name @ ("buy" | "sell") => {
                return Err(self.error_from(
                    id,
                    "E_CALL",
                    format!("주문은 if 조건 {{ {name}(10주) }}처럼 if 안에 적으세요."),
                ));
            }
            "panel" => {
                return Err(self.error_from(
                    id,
                    "E_CALL",
                    "panel(\"RSI\") { draw(…) }처럼 뒤에 { }를 붙이고 그 안에 선을 적으세요.",
                ));
            }
            name if is_function(name) => {
                return Err(self.error_from(
                    id,
                    "E_CALL",
                    format!("값을 돌려주는 함수는 혼자 쓸 수 없습니다. 평균 = {name}(…)처럼 변수에 담으세요."),
                ));
            }
            name => {
                return Err(self.expressions[id].token.error(
                    "E_NAME",
                    format!("모르는 문장입니다: {name}. {STATEMENT_STARTS}"),
                ));
            }
        };
        self.module.outputs.push(output);
        Ok(())
    }

    fn arguments(&self, id: ExprId) -> &'p [ExprId] {
        match &self.expressions[id].kind {
            ExprKind::Call(arguments) => arguments,
            _ => &[],
        }
    }

    fn condition(&mut self, token: &Token<'_>, id: ExprId, body: &[Statement<'_>]) -> Result<()> {
        let is_order_block = !body.is_empty()
            && body
                .iter()
                .all(|statement| matches!(statement, Statement::Call(_)));
        if !is_order_block {
            return Err(token.error("E_SYNTAX", IF_CONTENT));
        }
        let test = self.check(id)?;
        if test.kind != Kind::Bool {
            let span = token.span.to(self.expressions[id].span);
            let message = format!(
                "if 뒤에는 close > open 같은 조건이 필요합니다. 적힌 것: {}",
                test.kind.name()
            );
            return Err(crate::Diagnostic::new("E_TYPE", span, message));
        }
        for statement in body {
            if let Statement::Call(call) = statement {
                self.order(*call, test.node)?;
            }
        }
        Ok(())
    }

    fn order(&mut self, id: ExprId, test: usize) -> Result<()> {
        let name = self.expressions[id].token.text.as_ref();
        let side = match name {
            "buy" => Side::Buy,
            "sell" => Side::Sell,
            "draw" | "line" | "mark" | "panel" => {
                return Err(self.error_from(
                    id,
                    "E_CALL",
                    format!("if 안에는 주문만 적습니다. 이 줄은 if 밖으로 옮기세요: {name}"),
                ));
            }
            _ if is_function(name) => {
                return Err(self.error_from(id, "E_CALL", IF_CONTENT));
            }
            _ => {
                return Err(self.expressions[id].token.error(
                    "E_NAME",
                    format!("모르는 주문입니다: {name}. {}", suggest_order(name)),
                ));
            }
        };
        let (shares, price, minutes) = match *self.arguments(id) {
            [shares] => (shares, None, None),
            [shares, price] => (shares, Some(price), None),
            [shares, price, minutes] => (shares, Some(price), Some(minutes)),
            _ => {
                return Err(self.error_from(
                    id,
                    "E_CALL",
                    format!("{name}(10주)나 {name}(10주, 가격, 5m)처럼 수량, 가격, 유효 시간 순서로 적으세요."),
                ));
            }
        };
        let quantity = self.quantity(id, side, shares)?;
        if side == Side::Buy && self.module.stop_loss.is_none() {
            return Err(self.error_from(
                id,
                "E_GUARD",
                "사는 코드에는 손절이 필요합니다. on 앞에 guard { stop_loss = 3% }를 적으세요.",
            ));
        }
        let limit = price.map(|price| self.limit(price, minutes)).transpose()?;
        self.module.outputs.push(Output::Order(Order {
            side,
            test,
            quantity,
            limit,
        }));
        self.label_conditions(test);
        Ok(())
    }

    fn quantity(&mut self, id: ExprId, side: Side, shares: ExprId) -> Result<Quantity> {
        // 수량 약어는 매도 첫 인자에서만 기존 보유 수량 계산으로 내린다.
        if let ExprKind::Name(name) = &self.expressions[shares].kind {
            if matches!(name.as_ref(), "all" | "half") {
                if side != Side::Sell {
                    return Err(self.error_at(
                        shares,
                        "E_UNIT",
                        "all과 half는 매도 수량입니다. 매수는 buy(10주)처럼 적으세요.",
                    ));
                }
                let held = self.push(
                    Node::Field(Field::PositionShares),
                    Kind::Quantity,
                    true,
                    None,
                );
                let node = if name == "half" {
                    let two = self.push(
                        Node::Number(2 * SCALE),
                        Kind::Number,
                        false,
                        Some(2 * SCALE),
                    );
                    self.push(
                        Node::Binary(BinaryOp::Div, held.node, two.node),
                        Kind::Quantity,
                        true,
                        None,
                    )
                    .node
                } else {
                    held.node
                };
                return Ok(Quantity::Node(node));
            }
        }
        let value = self.check(shares)?;
        // 상수끼리 나눈 식은 값을 따라가지 않으므로, 봉마다 변하는 식인지로 구분한다.
        if side == Side::Sell && value.is_series {
            if value.kind != Kind::Quantity {
                return Err(self.error_from(
                    id,
                    "E_UNIT",
                    format!(
                        "파는 수량은 주 단위여야 합니다. sell(my.shares / 2)처럼 적으세요. 적힌 것: {}",
                        value.kind.name()
                    ),
                ));
            }
            return Ok(Quantity::Node(value.node));
        }
        let count = value
            .fixed
            .filter(|fixed| value.kind == Kind::Quantity && *fixed > 0 && fixed % SCALE == 0)
            .map(|fixed| fixed / SCALE)
            .ok_or_else(|| self.error_from(id, "E_UNIT", explain_quantity(side, value)))?;
        if count > MAX_ORDER_SHARES {
            return Err(self.error_from(
                id,
                "E_LIMIT",
                format!("한 번에 {MAX_ORDER_SHARES}주까지 주문할 수 있습니다. 수량을 줄이세요."),
            ));
        }
        Ok(Quantity::Fixed(count))
    }

    fn limit(&mut self, price: ExprId, minutes: Option<ExprId>) -> Result<Limit> {
        let value = self.check(price)?;
        if !matches!(value.kind, Kind::Price | Kind::Krw) {
            return Err(self.error_at(
                price,
                "E_UNIT",
                format!(
                    "주문의 두 번째 인자는 close나 70000원 같은 가격이어야 합니다. 적힌 것: {}",
                    value.kind.name()
                ),
            ));
        }
        let minutes = match minutes {
            None => None,
            Some(id) => {
                let minutes = self.check(id)?;
                Some(read_minutes(minutes).ok_or_else(|| {
                    self.error_at(
                        id,
                        "E_UNIT",
                        "주문의 유효 시간은 1~65535분을 5m처럼 고정된 값으로 적으세요.",
                    )
                })?)
            }
        };
        Ok(Limit {
            price: value.node,
            minutes,
        })
    }

    fn panel(&mut self, id: ExprId, body: &[Statement<'_>]) -> Result<()> {
        let [title] = *self.arguments(id) else {
            return Err(self.error_from(
                id,
                "E_CALL",
                "panel에는 칸 이름 하나만 적습니다. 예: panel(\"RSI\") { … }",
            ));
        };
        let title = self.text(title)?;
        if title.is_empty() || body.is_empty() {
            return Err(self.error_from(
                id,
                "E_SYNTAX",
                "panel에는 이름이 있어야 하고, 안에 draw이나 line이 하나 이상 있어야 합니다.",
            ));
        }
        for statement in body {
            let call = match statement {
                Statement::Call(call) | Statement::Panel(call, _) => *call,
                Statement::Bind(token, _)
                | Statement::Signal(token, _)
                | Statement::If(token, ..) => {
                    return Err(token.error("E_SYNTAX", PANEL_CONTENT));
                }
            };
            let output = match self.expressions[call].token.text.as_ref() {
                "draw" => self.draw(call, &title)?,
                "line" => self.line(call, &title)?,
                _ => return Err(self.error_from(call, "E_SYNTAX", PANEL_CONTENT)),
            };
            self.module.outputs.push(output);
        }
        Ok(())
    }

    fn draw(&mut self, id: ExprId, panel: &str) -> Result<Output> {
        let (input, color) = match *self.arguments(id) {
            [input] => (input, String::new()),
            [input, color] => (input, self.color(color)?),
            _ => {
                return Err(self.error_from(
                    id,
                    "E_CALL",
                    "draw(값)이나 draw(값, \"red\")처럼 적으세요.",
                ));
            }
        };
        let value = self.check(input)?;
        if !value.kind.is_numeric() || !value.is_series {
            return Err(self.error_from(
                id,
                "E_TYPE",
                "draw에는 close나 sma(close, 20)처럼 봉마다 변하는 수가 필요합니다. 고정된 값은 line(80000원)으로 그리세요.",
            ));
        }
        let start = self.expressions[id].token.span.start;
        let name = match &self.expressions[input].kind {
            ExprKind::Name(name) => name.to_string(),
            _ => format!("plot_{}_{}", start.line, start.column),
        };
        self.label_unit(value);
        Ok(Output::Plot {
            name,
            node: value.node,
            color,
            panel: panel.into(),
        })
    }

    fn line(&mut self, id: ExprId, panel: &str) -> Result<Output> {
        let (input, color) = match *self.arguments(id) {
            [input] => (input, String::new()),
            [input, color] => (input, self.color(color)?),
            _ => {
                return Err(self.error_from(
                    id,
                    "E_CALL",
                    "line(80000원)이나 line(80000원, \"gray\")처럼 적으세요.",
                ));
            }
        };
        let value = self.check(input)?;
        if value.fixed.is_none() || !value.kind.is_numeric() {
            return Err(self.error_from(
                id,
                "E_TYPE",
                "line에는 80000원이나 30처럼 고정된 수가 필요합니다. 변하는 값은 draw으로 그리세요.",
            ));
        }
        if panel.is_empty() && value.kind != Kind::Krw {
            return Err(self.error_from(
                id,
                "E_UNIT",
                "가격 칸의 line에는 80000원처럼 원 단위가 필요합니다. 다른 단위는 panel 안에 그리세요.",
            ));
        }
        self.label_unit(value);
        Ok(Output::Hline {
            node: value.node,
            color,
            panel: panel.into(),
        })
    }

    fn mark(&mut self, id: ExprId) -> Result<Output> {
        let arguments = self.arguments(id);
        // 가격은 글자가 아니므로 색과 모양을 생략해도 마지막 인자로 구분할 수 있다.
        let (arguments, price) = match arguments {
            [rest @ .., last] if rest.len() >= 2 && !self.is_text(*last) => (rest, Some(*last)),
            _ => (arguments, None),
        };
        let [test, label, ref style @ ..] = *arguments else {
            return Err(self.marker_error(id));
        };
        if style.len() > 2 {
            return Err(self.marker_error(id));
        }
        let test = self.check(test)?;
        if test.kind != Kind::Bool || !test.is_series {
            return Err(self.error_from(
                id,
                "E_TYPE",
                "mark의 첫 인자에는 cross_up(close, average)처럼 봉마다 달라지는 조건이 필요합니다.",
            ));
        }
        let label = self.text(label)?;
        let color = style.first().map(|color| self.color(*color)).transpose()?;
        let shape = style.get(1).map(|shape| self.shape(*shape)).transpose()?;
        let price = price.map(|price| self.marker_price(price)).transpose()?;
        Ok(Output::Marker {
            test: test.node,
            label,
            color: color.unwrap_or_default(),
            shape: shape.unwrap_or("circle").into(),
            price,
        })
    }

    fn marker_error(&self, id: ExprId) -> crate::Diagnostic {
        self.error_from(
            id,
            "E_CALL",
            "mark(조건, \"Breakout\", \"blue\", \"star\", 가격) 순서로 적으세요. 색, 모양, 가격은 뺄 수 있습니다.",
        )
    }

    fn marker_price(&mut self, id: ExprId) -> Result<usize> {
        let value = self.check(id)?;
        if !matches!(value.kind, Kind::Price | Kind::Krw) {
            return Err(self.error_at(
                id,
                "E_UNIT",
                format!(
                    "표식의 자리에는 low나 80000원 같은 가격이 필요합니다. 적힌 것: {}",
                    value.kind.name()
                ),
            ));
        }
        Ok(value.node)
    }

    fn is_text(&self, id: ExprId) -> bool {
        self.expressions[id].token.kind == TokenKind::Text
    }

    fn text(&self, id: ExprId) -> Result<String> {
        if !self.is_text(id) {
            return Err(self.error_at(
                id,
                "E_TYPE",
                "이 자리에는 \"매수\"처럼 큰따옴표로 감싼 글자를 직접 적으세요.",
            ));
        }
        let text = read_text(&self.expressions[id].token);
        // 탭은 VM의 글자 출력에서 칸을 나누는 데 쓴다.
        if text.chars().any(char::is_control) {
            return Err(self.error_at(
                id,
                "E_LITERAL",
                "글자에 탭 같은 제어 문자를 쓸 수 없습니다. 공백으로 바꾸세요.",
            ));
        }
        Ok(text)
    }

    fn color(&self, id: ExprId) -> Result<String> {
        let name = self.text(id)?;
        find_color(&name).ok_or_else(|| {
            self.error_at(
                id,
                "E_COLOR",
                "색은 red, orange, yellow, green, blue, purple, gray, black 또는 #RRGGBB로 적으세요.",
            )
        })
    }

    fn shape(&self, id: ExprId) -> Result<&'static str> {
        let name = self.text(id)?;
        find_shape(&name).ok_or_else(|| {
            self.error_at(
                id,
                "E_SHAPE",
                "모양은 circle, star, up, down 중 하나로 적으세요.",
            )
        })
    }

    fn label_unit(&mut self, value: Value) {
        let label = Label {
            unit: value.kind.unit(),
            text: String::new(),
        };
        self.module.labels.insert(value.node, label);
    }

    fn label_conditions(&mut self, test: usize) {
        for node in self.module.split_conditions(test) {
            let label = Label {
                unit: self.compared_unit(node),
                text: format_expression(self.expressions, self.sources[&node]),
            };
            self.module.labels.insert(node, label);
        }
    }

    /// 비율은 `0.03`처럼 단위 없는 수와도 견줄 수 있어 한쪽만 비율이어도 %로 본다.
    fn compared_unit(&self, node: usize) -> Unit {
        let Some((left, right)) = self.module.nodes[node].compared() else {
            return Unit::Plain;
        };
        let kinds = [self.kinds[left], self.kinds[right]];
        if kinds.contains(&Kind::Ratio) {
            return Unit::Percent;
        }
        kinds[0].unit()
    }
}

fn explain_quantity(side: Side, value: Value) -> String {
    let name = side.name();
    if side == Side::Buy && matches!(value.kind, Kind::Krw | Kind::Money | Kind::Price) {
        return "금액으로 사는 주문은 아직 지원하지 않습니다. buy(10주)처럼 주 수를 적으세요."
            .into();
    }
    if value.kind == Kind::Number {
        return format!("주문 수량에는 주를 붙이세요. 예: {name}(10주)");
    }
    if side == Side::Buy && value.is_series {
        return "사는 수량은 봉마다 바뀔 수 없습니다. buy(10주)처럼 고정된 주 수를 적으세요."
            .into();
    }
    format!("주문 수량은 1주 이상의 정수로 적으세요. 예: {name}(10주)")
}
