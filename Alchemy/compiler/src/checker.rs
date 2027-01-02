//! 식의 단위와 시계열 여부를 확인하면서 계산 노드를 만든다(명세 3.4~3.6, 4.4).
//!
//! 문장과 출력은 `statements.rs`에 있다. 노드는 소스에 적힌 순서로 만들고, 입력이 되는 노드가 늘 앞에 온다.

use std::collections::{BTreeMap, HashMap, HashSet};

use alchemy_module::fixed::{self, SCALE};
use alchemy_module::limits::{MAX_DEPTH, MAX_INDICATORS, MAX_LOOKBACK_BARS, MIN_STDEV_WINDOW};
use alchemy_module::{BinaryOp, Field, Kind, Module, Node, StrategyKind, WindowOp};

use crate::diagnostic::{Diagnostic, Result};
use crate::lexer::{Token, TokenKind};
use crate::literal::{read_number, read_text};
use crate::names::{find_window, is_function, is_statement, suggest_function, suggest_name};
use crate::parser::{Expr, ExprId, ExprKind, Infix, Program};
use crate::types::{combine, explain_mismatch};

/// 식 하나를 확인한 결과.
#[derive(Debug, Clone, Copy)]
pub struct Value {
    pub node: usize,
    pub kind: Kind,
    /// 봉마다 달라질 수 있는 값인지.
    pub is_series: bool,
    /// 컴파일할 때 알 수 있는 값. 나눗셈의 결과는 따라가지 않는다.
    pub fixed: Option<i64>,
}

pub struct Checker<'p, 'a> {
    pub expressions: &'p [Expr<'a>],
    pub module: Module,
    pub unavailable: Option<Diagnostic>,
    pub leader_previous: bool,
    /// 노드마다의 종류. `module.nodes`와 순서가 같다.
    pub kinds: Vec<Kind>,
    /// 노드를 처음 만든 식. 변수에 담은 조건도 원래 식으로 보여 주려고 둔다.
    pub sources: HashMap<usize, ExprId>,
    pub variables: HashMap<&'p str, (ExprId, Value)>,
    pub signals: HashSet<&'p str>,
}

impl<'p, 'a> Checker<'p, 'a> {
    pub fn new(program: &'p Program<'a>, kind: StrategyKind, minutes: u16) -> Self {
        Self {
            expressions: &program.expressions,
            unavailable: None,
            leader_previous: false,
            module: Module {
                version: 1,
                kind,
                minutes,
                stop_loss: None,
                max_buys: 1,
                leader: program.leader.as_ref().map(|leader| leader.code.clone()),
                nodes: Vec::new(),
                outputs: Vec::new(),
                labels: BTreeMap::new(),
            },
            kinds: Vec::new(),
            sources: HashMap::new(),
            variables: HashMap::new(),
            signals: HashSet::new(),
        }
    }

    /// 식 전체의 자리에 붙이는 진단. 인자가 틀렸을 때 쓴다.
    pub fn error_at(
        &self,
        id: ExprId,
        code: &'static str,
        message: impl Into<String>,
    ) -> Diagnostic {
        Diagnostic::new(code, self.expressions[id].span, message)
    }

    /// 대표 낱말에서 시작해 식의 끝까지 가리키는 진단. 호출은 함수 이름부터, 이력은 `[`부터다.
    pub fn error_from(
        &self,
        id: ExprId,
        code: &'static str,
        message: impl Into<String>,
    ) -> Diagnostic {
        let expression = &self.expressions[id];
        Diagnostic::new(code, expression.token.span.to(expression.span), message)
    }

    pub(super) fn push(
        &mut self,
        node: Node,
        kind: Kind,
        is_series: bool,
        fixed: Option<i64>,
    ) -> Value {
        self.module.nodes.push(node);
        self.kinds.push(kind);
        Value {
            node: self.module.nodes.len() - 1,
            kind,
            is_series,
            fixed,
        }
    }

    pub fn check(&mut self, id: ExprId) -> Result<Value> {
        self.check_nested(id, 0)
    }

    fn check_nested(&mut self, id: ExprId, depth: usize) -> Result<Value> {
        if depth > MAX_DEPTH {
            // `a + a + …`처럼 왼쪽으로 깊어지는 식은 파서의 한도에 걸리지 않는다.
            return Err(self.expressions[id]
                .token
                .error("E_DEPTH", "식이 너무 깁니다. 일부를 변수에 먼저 담으세요."));
        }
        let value = self.build(id, depth + 1)?;
        self.sources.entry(value.node).or_insert(id);
        Ok(value)
    }

    fn build(&mut self, id: ExprId, depth: usize) -> Result<Value> {
        let expression = &self.expressions[id];
        let token = &expression.token;
        match &expression.kind {
            ExprKind::Literal => self.literal(token),
            ExprKind::Name(name) => self.name(token, name),
            ExprKind::Call(arguments) => self.call(id, arguments, depth),
            ExprKind::History(input, bars) => self.history(id, *input, *bars, depth),
            ExprKind::Negate(input) => {
                let value = self.check_nested(*input, depth)?;
                if !value.kind.is_numeric() {
                    return Err(token.error(
                        "E_TYPE",
                        format!("-는 수에만 쓸 수 있습니다. 적힌 것: {}", value.kind.name()),
                    ));
                }
                let fixed = value.fixed.map(fixed::negate).transpose();
                let fixed = fixed.map_err(|_| range_error(token))?;
                let node = Node::Negate(value.node);
                Ok(self.push(node, value.kind, value.is_series, fixed))
            }
            ExprKind::Not(input) => {
                let value = self.check_nested(*input, depth)?;
                if value.kind != Kind::Bool {
                    return Err(token.error(
                        "E_TYPE",
                        format!(
                            "not은 조건에만 쓸 수 있습니다. 적힌 것: {}",
                            value.kind.name()
                        ),
                    ));
                }
                Ok(self.push(Node::Not(value.node), Kind::Bool, value.is_series, None))
            }
            ExprKind::Binary(Infix::Relative, left, right) => {
                self.relative(token, *left, *right, depth)
            }
            ExprKind::Binary(Infix::Binary(op), left, right) => {
                let left = self.check_nested(*left, depth)?;
                let right = self.check_nested(*right, depth)?;
                self.binary(token, *op, left, right)
            }
        }
    }

    fn literal(&mut self, token: &Token<'_>) -> Result<Value> {
        Ok(match token.kind {
            TokenKind::True | TokenKind::False => {
                let node = Node::Flag(token.kind == TokenKind::True);
                self.push(node, Kind::Bool, false, None)
            }
            TokenKind::Text => self.push(Node::Text(read_text(token)), Kind::Text, false, None),
            _ => {
                let (kind, value) = read_number(token)?;
                self.push(Node::Number(value), kind, false, Some(value))
            }
        })
    }

    fn name(&mut self, token: &Token<'_>, name: &str) -> Result<Value> {
        if let Some((_, value)) = self.variables.get(name) {
            return Ok(*value);
        }
        if self.signals.contains(name) {
            return Err(token.error(
                "E_NAME",
                format!("신호는 다른 식에서 읽을 수 없습니다: {name}. 조건을 변수에 먼저 담고 그 변수를 쓰세요."),
            ));
        }
        if name == "leader.last.close" {
            if self.module.leader.is_none() {
                return Err(token.error(
                    "E_LEADER",
                    "leader.last.close를 읽으려면 먼저 기준 종목을 선언하세요.",
                ));
            }
            self.leader_previous = true;
            self.unavailable.get_or_insert_with(|| {
                token.error(
                    "E_UNSUPPORTED",
                    "현재 모듈에서 leader.last.close를 단독으로 읽을 수 없습니다.",
                )
            });
            // 타입 검사와 이력 계산에만 필요한 자리다. 상수로 접지 않으며 compile에서 내보내지 않는다.
            return Ok(self.push(Node::Number(0), Kind::Price, true, None));
        }
        let Some(field) = crate::source_fields::find(name) else {
            let message = if is_function(name) || is_statement(name) {
                format!("함수 이름 뒤에는 괄호가 필요합니다: {name}")
            } else {
                format!("정의되지 않은 이름입니다: {name}. {}", suggest_name(name))
            };
            return Err(token.error("E_NAME", message));
        };
        if field.is_leader() && self.module.leader.is_none() {
            return Err(token.error(
                "E_LEADER",
                format!("기준 종목이 없어 읽을 수 없습니다: {name}. on 앞에 leader = \"990010\"처럼 종목 코드나 정확한 종목명을 한 번 적으세요."),
            ));
        }
        // 종목과 종목 목록은 그 봉에서 판정에만 쓴다. 이력은 판정 결과나 개수에 적용한다.
        let is_series = !matches!(field.kind(), Kind::Stock | Kind::StockSet);
        Ok(self.push(Node::Field(field), field.kind(), is_series, None))
    }

    fn history(&mut self, id: ExprId, input: ExprId, bars: ExprId, depth: usize) -> Result<Value> {
        let value = self.check_nested(input, depth)?;
        let bars = self.check_nested(bars, depth)?;
        let count = read_count(bars, 0).ok_or_else(|| {
            self.error_from(
                id,
                "E_HISTORY",
                format!("[ ] 안에는 0부터 {MAX_LOOKBACK_BARS}까지의 고정된 정수를 적으세요. 현재 봉은 [0], 직전 봉은 [1]입니다."),
            )
        })?;
        if !value.is_series || value.kind == Kind::Event {
            let advice = match value.kind {
                Kind::Event => "지난 사건은 within(stock.vi.started, 10m)으로 확인하세요.",
                Kind::Stock | Kind::StockSet => "has(…)[1]처럼 판정한 결과에 적으세요.",
                _ => "고정된 값은 봉마다 같습니다. [ ]를 지우세요.",
            };
            return Err(self.error_from(
                id,
                "E_HISTORY",
                format!(
                    "과거 값을 읽을 수 없는 값입니다: {}. {advice}",
                    value.kind.name()
                ),
            ));
        }
        Ok(self.push(Node::Lag(value.node, count), value.kind, true, None))
    }

    fn relative(
        &mut self,
        token: &Token<'_>,
        left: ExprId,
        right: ExprId,
        depth: usize,
    ) -> Result<Value> {
        // 전일 대비는 기존 모듈의 전용 계산을 사용한다. 반올림과 결측 처리를 그대로 유지한다.
        let expression = |id: ExprId| &self.expressions[id].kind;
        if let (ExprKind::Name(a), ExprKind::Name(b)) = (expression(left), expression(right)) {
            let field = match (a.as_ref(), b.as_ref()) {
                ("close", "last.close") => Some(Field::ChangePct),
                ("leader.close", "leader.last.close") => Some(Field::LeaderChangePct),
                _ => None,
            };
            if let Some(field) = field {
                if field.is_leader() && self.module.leader.is_none() {
                    return Err(self.error_at(left, "E_LEADER", "기준 종목을 먼저 선언하세요."));
                }
                return Ok(self.push(Node::Field(field), Kind::Ratio, true, None));
            }
        }
        let a = self.check_nested(left, depth)?;
        let b = self.check_nested(right, depth)?;
        let Some(unit @ (Kind::Price | Kind::Money | Kind::Quantity | Kind::Krw)) =
            combine(BinaryOp::Sub, a.kind, b.kind)
        else {
            return Err(token.error("E_UNIT", format!(
                "vs의 왼쪽은 {}, 오른쪽은 {}입니다. close vs open처럼 같은 종류의 가격, 수량 또는 거래대금을 비교하세요.",
                a.kind.name(), b.kind.name()
            )));
        };
        // 일반 나눗셈은 0을 만나면 오류다. 양수로 증명되는 기준값만 기존 뺄셈과 나눗셈으로 내보낸다.
        if !b.fixed.is_some_and(|value| value > 0) {
            self.unavailable.get_or_insert_with(|| {
                token.error(
                    "E_UNSUPPORTED",
                    "이 vs 식은 0 이하의 기준값을 모름으로 처리하는 모듈이 필요합니다.",
                )
            });
        }
        let series = a.is_series || b.is_series;
        let difference = self.push(
            Node::Binary(BinaryOp::Sub, a.node, b.node),
            unit,
            series,
            None,
        );
        Ok(self.push(
            Node::Binary(BinaryOp::Div, difference.node, b.node),
            Kind::Ratio,
            series,
            None,
        ))
    }

    fn binary(
        &mut self,
        token: &Token<'_>,
        op: BinaryOp,
        left: Value,
        right: Value,
    ) -> Result<Value> {
        // 비율 비교에서만 컴파일 시 확인한 무단위 0을 0%와 같이 본다.
        let comparison_kind = |value: Value, other: Kind| {
            if op.is_comparison()
                && other == Kind::Ratio
                && value.kind == Kind::Number
                && value.fixed == Some(0)
            {
                Kind::Ratio
            } else {
                value.kind
            }
        };
        let kind = combine(
            op,
            comparison_kind(left, right.kind),
            comparison_kind(right, left.kind),
        )
        .ok_or_else(|| {
            token.error(
                "E_UNIT",
                explain_mismatch(&token.text, op, left.kind, right.kind),
            )
        })?;
        if op == BinaryOp::Div && right.fixed == Some(0) {
            return Err(token.error("E_ZERO", "0으로 나눌 수 없습니다. 분모를 고치세요."));
        }
        let fixed = match (op, left.fixed.zip(right.fixed)) {
            (BinaryOp::Add, Some((a, b))) => Some(fixed::add(a, b)),
            (BinaryOp::Sub, Some((a, b))) => Some(fixed::subtract(a, b)),
            (BinaryOp::Mul, Some((a, b))) => Some(fixed::multiply(a, b)),
            _ => None,
        };
        let fixed = fixed.transpose().map_err(|_| range_error(token))?;
        let is_series = left.is_series || right.is_series;
        let node = Node::Binary(op, left.node, right.node);
        Ok(self.push(node, kind, is_series, fixed))
    }

    fn call(&mut self, id: ExprId, arguments: &[ExprId], depth: usize) -> Result<Value> {
        let name = self.expressions[id].token.text.as_ref();
        if let Some(op) = find_window(name) {
            return self.window(id, op, arguments, depth);
        }
        match name {
            "cross_up" | "cross_down" => self.cross(id, arguments, depth),
            "within" => self.within(id, arguments, depth),
            "has" => self.has(id, arguments, depth),
            "count" => self.count(id, arguments, depth),
            _ if is_statement(name) => Err(self.error_from(
                id,
                "E_NAME",
                format!(
                    "값을 돌려주지 않는 함수입니다: {name}. 식 안이 아니라 따로 한 줄에 적으세요."
                ),
            )),
            _ => Err(self.expressions[id].token.error(
                "E_NAME",
                format!("모르는 함수입니다: {name}. {}", suggest_function(name)),
            )),
        }
    }

    fn pair(
        &mut self,
        id: ExprId,
        arguments: &[ExprId],
        example: &str,
        depth: usize,
    ) -> Result<(Value, Value)> {
        let [first, second] = arguments else {
            return Err(self.arity_error(id, 2, example));
        };
        let first = self.check_nested(*first, depth)?;
        Ok((first, self.check_nested(*second, depth)?))
    }

    fn arity_error(&self, id: ExprId, count: usize, example: &str) -> Diagnostic {
        let name = &self.expressions[id].token.text;
        self.error_from(
            id,
            "E_ARITY",
            format!("{name}에는 인자가 {count}개 필요합니다. 예: {example}"),
        )
    }

    fn push_indicator(&mut self, id: ExprId, node: Node, kind: Kind) -> Result<Value> {
        let value = self.push(node, kind, true, None);
        if self.module.has_too_many_indicators() {
            return Err(self.error_from(
                id,
                "E_RESOURCE",
                format!(
                    "지표는 {MAX_INDICATORS}개까지 쓸 수 있습니다. 같은 계산은 변수에 담아 한 번만 적으세요."
                ),
            ));
        }
        Ok(value)
    }

    fn window(
        &mut self,
        id: ExprId,
        op: WindowOp,
        arguments: &[ExprId],
        depth: usize,
    ) -> Result<Value> {
        let name = self.expressions[id].token.text.as_ref();
        let (input, bars) = self.pair(id, arguments, &format!("{name}(close, 20)"), depth)?;
        let minimum = if op == WindowOp::Stdev {
            MIN_STDEV_WINDOW
        } else {
            1
        };
        let size = read_count(bars, minimum).ok_or_else(|| {
            if bars.kind == Kind::Number {
                let message = format!(
                    "{name}의 봉 수는 {minimum}부터 {MAX_LOOKBACK_BARS}까지의 고정된 정수여야 합니다. {name}(close, 20)처럼 적으세요."
                );
                return self.error_from(id, "E_WINDOW", message);
            }
            self.error_from(
                id,
                "E_UNIT",
                format!("{name}의 두 번째 인자는 봉 수입니다. 단위 없이 {name}(close, 20)처럼 적으세요."),
            )
        })?;
        let is_price_only = matches!(op, WindowOp::Ema | WindowOp::Rsi);
        let is_accepted = input.is_series
            && (input.kind == Kind::Price || (input.kind == Kind::Quantity && !is_price_only));
        if !is_accepted {
            let expected = if is_price_only {
                "close 같은 가격"
            } else {
                "close 같은 가격이나 volume 같은 수량"
            };
            return Err(self.error_from(
                id,
                "E_TYPE",
                format!("{name}의 첫 인자에는 봉마다 변하는 {expected}이 필요합니다."),
            ));
        }
        let kind = if op == WindowOp::Rsi {
            Kind::Number
        } else {
            input.kind
        };
        self.push_indicator(id, Node::Window(op, input.node, size), kind)
    }

    fn cross(&mut self, id: ExprId, arguments: &[ExprId], depth: usize) -> Result<Value> {
        let name = self.expressions[id].token.text.as_ref();
        let example = format!("{name}(close, sma(close, 20))");
        let (left, right) = self.pair(id, arguments, &example, depth)?;
        let is_accepted =
            left.is_series && right.is_series && left.kind == right.kind && left.kind.is_numeric();
        if !is_accepted {
            let advice = if left.is_series && right.is_series {
                "단위가 같은 두 값을 넣으세요."
            } else {
                "고정된 값을 넘는 순간은 close[1] <= 70000원 and close > 70000원처럼 적으세요."
            };
            return Err(self.error_from(
                id,
                "E_UNIT",
                format!("{name}에는 봉마다 변하고 단위가 같은 값 두 개가 필요합니다. {advice}"),
            ));
        }
        let node = Node::Cross(name == "cross_up", left.node, right.node);
        self.push_indicator(id, node, Kind::Bool)
    }

    fn within(&mut self, id: ExprId, arguments: &[ExprId], depth: usize) -> Result<Value> {
        const EXAMPLE: &str = "within(stock.vi.started, 10m)";
        let (event, lookback) = self.pair(id, arguments, EXAMPLE, depth)?;
        if event.kind != Kind::Event {
            return Err(self.error_from(
                id,
                "E_TYPE",
                format!(
                    "within의 첫 인자에는 stock.vi.started 같은 사건이 필요합니다. 예: {EXAMPLE}"
                ),
            ));
        }
        let Some(minutes) = read_minutes(lookback) else {
            return Err(self.error_from(
                id,
                "E_UNIT",
                format!("돌아볼 시간은 1~65535분을 10m처럼 적으세요. 예: {EXAMPLE}"),
            ));
        };
        self.push_indicator(id, Node::Within(event.node, minutes), Kind::Bool)
    }

    fn stock_set(&mut self, id: ExprId, set: ExprId, depth: usize) -> Result<Value> {
        let value = self.check_nested(set, depth)?;
        if value.kind != Kind::StockSet {
            let name = &self.expressions[id].token.text;
            return Err(self.error_at(
                set,
                "E_TYPE",
                format!("{name}의 첫 인자에는 leader.suppliers나 leader.customers가 필요합니다."),
            ));
        }
        Ok(value)
    }

    fn has(&mut self, id: ExprId, arguments: &[ExprId], depth: usize) -> Result<Value> {
        let [set, member] = arguments else {
            return Err(self.arity_error(id, 2, "has(leader.suppliers, stock)"));
        };
        let set = self.stock_set(id, *set, depth)?;
        let stock = self.check_nested(*member, depth)?;
        if stock.kind != Kind::Stock {
            return Err(self.error_at(
                *member,
                "E_TYPE",
                "has의 두 번째 인자에는 stock을 적으세요. 지금 계산하는 종목이라는 뜻입니다.",
            ));
        }
        let node = Node::ContainsStock(set.node, stock.node);
        Ok(self.push(node, Kind::Bool, true, None))
    }

    fn count(&mut self, id: ExprId, arguments: &[ExprId], depth: usize) -> Result<Value> {
        let [set] = arguments else {
            return Err(self.arity_error(id, 1, "count(leader.suppliers)"));
        };
        let set = self.stock_set(id, *set, depth)?;
        Ok(self.push(Node::StockCount(set.node), Kind::Number, true, None))
    }
}

fn range_error(token: &Token<'_>) -> Diagnostic {
    token.error(
        "E_RANGE",
        "계산한 상수가 표현할 수 있는 범위(약 9.2조)를 넘습니다. 수를 줄이세요.",
    )
}

/// 단위 없는 정수 상수로 적은 봉 수.
fn read_count(value: Value, minimum: u16) -> Option<u16> {
    read_whole(value, Kind::Number).filter(|bars| (minimum..=MAX_LOOKBACK_BARS).contains(bars))
}

/// `5m`처럼 적은 1분 이상의 시간.
pub fn read_minutes(value: Value) -> Option<u16> {
    read_whole(value, Kind::Duration).filter(|minutes| *minutes > 0)
}

fn read_whole(value: Value, kind: Kind) -> Option<u16> {
    value
        .fixed
        .filter(|fixed| value.kind == kind && fixed % SCALE == 0)
        .and_then(|fixed| u16::try_from(fixed / SCALE).ok())
}
