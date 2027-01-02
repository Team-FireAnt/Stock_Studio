//! 낱말을 문장과 식의 나무로 묶는다(명세 3.3, 3.10). 이름의 뜻과 단위는 여기서 보지 않는다.

use std::borrow::Cow;
use std::mem;

use alchemy_module::limits::MAX_DEPTH;
use alchemy_module::{is_stock_code, BinaryOp, StrategyKind};

use crate::diagnostic::{Diagnostic, Result, Span};
use crate::lexer::{Lexer, Token, TokenKind};
use crate::literal::read_text;

pub const STATEMENT_STARTS: &str =
    "문장은 이름 = 식, signal, draw, mark, line, panel, if 가운데 하나로 시작합니다.";

pub type ExprId = usize;

pub struct Expr<'a> {
    /// 식을 대표하는 낱말. 이항 연산은 기호, 호출은 함수 이름, 이력은 `[`이다.
    pub token: Token<'a>,
    /// 식 전체의 자리. 바깥을 감싼 괄호는 넣지 않는다.
    pub span: Span,
    pub kind: ExprKind<'a>,
}

pub enum ExprKind<'a> {
    Literal,
    /// 점으로 이은 이름 전체.
    Name(Cow<'a, str>),
    Call(Vec<ExprId>),
    History(ExprId, ExprId),
    Negate(ExprId),
    Not(ExprId),
    Binary(Infix, ExprId, ExprId),
}

pub enum Statement<'a> {
    Bind(Token<'a>, ExprId),
    Signal(Token<'a>, ExprId),
    Call(ExprId),
    If(Token<'a>, ExprId, Vec<Statement<'a>>),
    Panel(ExprId, Vec<Statement<'a>>),
}

pub struct Guard<'a> {
    pub token: Token<'a>,
    pub stop_loss: ExprId,
    pub max_buys: Option<ExprId>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Leader {
    pub code: String,
    /// 따옴표를 포함한 글자의 자리.
    pub span: Span,
}

pub struct Program<'a> {
    /// 맨 위에 적은 종류. 적지 않았으면 `None`이다.
    pub kind: Option<StrategyKind>,
    pub leader: Option<Leader>,
    pub guard: Option<Guard<'a>>,
    pub period: Token<'a>,
    pub expressions: Vec<Expr<'a>>,
    pub statements: Vec<Statement<'a>>,
}

/// 연산의 우선순위. 클수록 먼저 묶인다.
pub mod priority {
    pub const LOWEST: u8 = 1;
    pub const NOT: u8 = 3;
    pub const COMPARE: u8 = 4;
    pub const RELATIVE: u8 = 5;
    pub const NEGATE: u8 = 8;
    pub const HIGHEST: u8 = 9;
}

/// 소스 연산자와 모듈의 계산 명령은 일대일로 대응하지 않는다.
#[derive(Debug, Clone, Copy)]
pub enum Infix {
    Binary(BinaryOp),
    Relative,
}

pub fn find_operator(token: &Token<'_>) -> Option<(u8, Infix)> {
    Some(match token.kind {
        TokenKind::Name if token.text == "vs" => (priority::RELATIVE, Infix::Relative),
        TokenKind::Or => (1, Infix::Binary(BinaryOp::Or)),
        TokenKind::And => (2, Infix::Binary(BinaryOp::And)),
        TokenKind::Equal => (priority::COMPARE, Infix::Binary(BinaryOp::Eq)),
        TokenKind::NotEqual => (priority::COMPARE, Infix::Binary(BinaryOp::Ne)),
        TokenKind::Less => (priority::COMPARE, Infix::Binary(BinaryOp::Lt)),
        TokenKind::LessEqual => (priority::COMPARE, Infix::Binary(BinaryOp::Le)),
        TokenKind::Greater => (priority::COMPARE, Infix::Binary(BinaryOp::Gt)),
        TokenKind::GreaterEqual => (priority::COMPARE, Infix::Binary(BinaryOp::Ge)),
        TokenKind::Plus => (6, Infix::Binary(BinaryOp::Add)),
        TokenKind::Minus => (6, Infix::Binary(BinaryOp::Sub)),
        TokenKind::Star => (7, Infix::Binary(BinaryOp::Mul)),
        TokenKind::Slash => (7, Infix::Binary(BinaryOp::Div)),
        _ => return None,
    })
}

pub fn parse<'a>(source: &'a str, stocks: &crate::StockCatalog) -> Result<Program<'a>> {
    let mut lexer = Lexer::new(source);
    let lookahead = lexer.next()?;
    let parser = Parser {
        lexer,
        lookahead,
        expressions: Vec::new(),
    };
    parser.program(stocks)
}

struct Parser<'a> {
    lexer: Lexer<'a>,
    lookahead: Token<'a>,
    expressions: Vec<Expr<'a>>,
}

impl<'a> Parser<'a> {
    fn take(&mut self) -> Result<Token<'a>> {
        if self.lookahead.kind == TokenKind::End {
            return Ok(self.lookahead.clone());
        }
        Ok(mem::replace(&mut self.lookahead, self.lexer.next()?))
    }

    fn is_next(&self, kind: TokenKind) -> bool {
        self.lookahead.kind == kind
    }

    fn is_next_name(&self, name: &str) -> bool {
        self.is_next(TokenKind::Name) && self.lookahead.text == name
    }

    fn accept(&mut self, kind: TokenKind) -> Result<Option<Token<'a>>> {
        if !self.is_next(kind) {
            return Ok(None);
        }
        self.take().map(Some)
    }

    fn expect(&mut self, kind: TokenKind) -> Result<Token<'a>> {
        self.expect_with(kind, "")
    }

    /// `advice`는 무엇을 적어야 하는지 알려 주는 한 문장이다.
    fn expect_with(&mut self, kind: TokenKind, advice: &str) -> Result<Token<'a>> {
        match self.accept(kind)? {
            Some(token) => Ok(token),
            None => Err(self.unexpected(
                &format!("여기에는 {} 와야 합니다.", kind.describe()),
                advice,
            )),
        }
    }

    fn unexpected(&self, expected: &str, advice: &str) -> Diagnostic {
        let found = match self.lookahead.kind {
            TokenKind::NewLine => "줄바꿈",
            TokenKind::End => "파일의 끝",
            _ => &self.lookahead.text,
        };
        let advice = match advice {
            "" => String::new(),
            _ => format!(" {advice}"),
        };
        self.lookahead
            .error("E_SYNTAX", format!("{expected}{advice} 적힌 것: {found}"))
    }

    fn skip_lines(&mut self) -> Result<()> {
        while self.accept(TokenKind::NewLine)?.is_some() {}
        Ok(())
    }

    fn push(&mut self, token: Token<'a>, span: Span, kind: ExprKind<'a>) -> ExprId {
        self.expressions.push(Expr { token, span, kind });
        self.expressions.len() - 1
    }

    fn span(&self, id: ExprId) -> Span {
        self.expressions[id].span
    }

    fn program(mut self, stocks: &crate::StockCatalog) -> Result<Program<'a>> {
        self.skip_lines()?;
        let kind = self.kind_line()?;
        let leader = self.leader_line(stocks)?;
        let guard = self.guard_block()?;
        self.reject_misplaced_header(leader.is_some(), guard.is_some())?;
        self.expect_with(
            TokenKind::On,
            "전략은 on candle(1m) { … } 블록 안에 적습니다.",
        )?;
        let period = self.handler()?;
        let statements = self.block(0)?;
        self.skip_lines()?;
        if !self.is_next(TokenKind::End) {
            return Err(self.unexpected(
                "on 블록은 하나만 쓰고, 블록 뒤에는 아무것도 적지 않습니다.",
                "문장은 블록 안으로 옮기세요.",
            ));
        }
        Ok(Program {
            kind,
            leader,
            guard,
            period,
            expressions: self.expressions,
            statements,
        })
    }

    fn kind_line(&mut self) -> Result<Option<StrategyKind>> {
        let kind = if self.is_next_name("chart") {
            StrategyKind::Chart
        } else if self.is_next_name("trade") {
            StrategyKind::Trade
        } else {
            return Ok(None);
        };
        self.take()?;
        self.expect_with(TokenKind::NewLine, "chart와 trade는 첫 줄에 혼자 적습니다.")?;
        self.skip_lines()?;
        Ok(Some(kind))
    }

    fn leader_line(&mut self, stocks: &crate::StockCatalog) -> Result<Option<Leader>> {
        const ADVICE: &str = "큰따옴표 안에 종목 코드나 종목 목록의 정확한 이름을 적으세요.";
        if !self.is_next_name("leader") {
            return Ok(None);
        }
        self.take()?;
        if !self.is_next(TokenKind::Assign) {
            return Err(self.unexpected("leader 뒤에는 '='가 와야 합니다.", ADVICE));
        }
        // 먼저 읽어 둔 '='를 소비하면서 다음 한 낱말에만 종목명 규칙을 적용한다.
        self.lookahead = self.lexer.next_leader_value()?;
        let token = self.expect_with(TokenKind::Text, ADVICE)?;
        let code = read_text(&token);
        let code = if is_stock_code(&code) {
            code
        } else {
            stocks
                .resolve(&code)
                .map_err(|why| token.error("E_LEADER", why))?
        };
        self.expect_with(
            TokenKind::NewLine,
            "leader 줄에는 종목 코드나 이름을 하나만 적습니다.",
        )?;
        self.skip_lines()?;
        Ok(Some(Leader {
            code,
            span: token.span,
        }))
    }

    fn guard_block(&mut self) -> Result<Option<Guard<'a>>> {
        const ADVICE: &str = "손절은 guard { stop_loss = 3% }처럼 적습니다.";
        let Some(token) = self.accept(TokenKind::Guard)? else {
            return Ok(None);
        };
        self.expect_with(TokenKind::LeftBrace, ADVICE)?;
        self.skip_lines()?;
        let (mut stop_loss, mut max_buys) = (None, None);
        while !self.is_next(TokenKind::RightBrace) {
            let name = self.expect_with(TokenKind::Name, ADVICE)?;
            let setting = match name.text.as_ref() {
                "stop_loss" => &mut stop_loss,
                "max_buys" => &mut max_buys,
                other => return Err(name.error("E_GUARD", explain_setting(other))),
            };
            if setting.is_some() {
                let reason = format!("{}는 한 번만 적습니다. 이 줄을 지우세요.", name.text);
                return Err(name.error("E_GUARD", reason));
            }
            self.expect_with(TokenKind::Assign, ADVICE)?;
            *setting = Some(self.expression(priority::LOWEST, 0)?);
            if self.is_next(TokenKind::Name) {
                self.expect_with(
                    TokenKind::NewLine,
                    "guard의 설정은 한 줄에 하나씩 적습니다.",
                )?;
            }
            if !self.is_next(TokenKind::NewLine) {
                break;
            }
            self.skip_lines()?;
        }
        let stop_loss = stop_loss.ok_or_else(|| self.lookahead.error("E_SYNTAX", ADVICE))?;
        self.expect_with(TokenKind::RightBrace, ADVICE)?;
        self.skip_lines()?;
        Ok(Some(Guard {
            token,
            stop_loss,
            max_buys,
        }))
    }

    /// `on` 앞의 줄을 순서대로 읽고도 남았으면 순서가 틀렸거나 두 번 적은 것이다.
    fn reject_misplaced_header(&self, has_leader: bool, has_guard: bool) -> Result<()> {
        let token = &self.lookahead;
        if self.is_next_name("leader") {
            let message = if has_leader {
                "기준 종목은 한 번만 적습니다. 이 줄을 지우세요."
            } else {
                "leader 줄은 guard보다 앞에 적으세요."
            };
            return Err(token.error("E_LEADER", message));
        }
        if self.is_next_name("chart") || self.is_next_name("trade") {
            return Err(token.error("E_SYNTAX", "chart와 trade는 맨 첫 줄에 한 번만 적습니다."));
        }
        if self.is_next(TokenKind::Guard) && has_guard {
            return Err(token.error("E_SYNTAX", "guard는 한 번만 적습니다. 이 블록을 지우세요."));
        }
        Ok(())
    }

    fn handler(&mut self) -> Result<Token<'a>> {
        const ADVICE: &str = "봉 길이는 on candle(1m)처럼 분으로 적습니다.";
        let handler = self.expect_with(TokenKind::Name, ADVICE)?;
        match handler.text.as_ref() {
            "candle" | "bar_close" => {}
            "tick" => {
                return Err(handler.error(
                    "E_SYNTAX",
                    "체결마다 계산하는 on tick은 아직 지원하지 않습니다. on candle(1m)으로 바꾸세요.",
                ));
            }
            _ => {
                return Err(handler.error(
                    "E_SYNTAX",
                    format!(
                        "on 뒤에는 candle만 쓸 수 있습니다: {}. {ADVICE}",
                        handler.text
                    ),
                ));
            }
        }
        self.expect_with(TokenKind::LeftParen, ADVICE)?;
        let period = self.expect_with(TokenKind::Number, ADVICE)?;
        self.expect_with(TokenKind::RightParen, ADVICE)?;
        Ok(period)
    }

    fn block(&mut self, depth: usize) -> Result<Vec<Statement<'a>>> {
        if depth > MAX_DEPTH {
            return Err(self.lookahead.error(
                "E_DEPTH",
                "블록을 너무 깊게 겹쳤습니다. 겹친 블록을 줄이세요.",
            ));
        }
        self.expect(TokenKind::LeftBrace)?;
        self.skip_lines()?;
        let mut statements = Vec::new();
        while !self.is_next(TokenKind::RightBrace) {
            statements.push(self.statement(depth)?);
            if !self.is_next(TokenKind::RightBrace) {
                self.reject_else()?;
                self.expect_with(TokenKind::NewLine, "한 줄에는 문장 하나만 적습니다.")?;
                self.skip_lines()?;
            }
        }
        self.expect(TokenKind::RightBrace)?;
        Ok(statements)
    }

    fn statement(&mut self, depth: usize) -> Result<Statement<'a>> {
        if let Some(token) = self.accept(TokenKind::If)? {
            let test = self.expression(priority::LOWEST, 0)?;
            return Ok(Statement::If(token, test, self.block(depth + 1)?));
        }
        self.reject_else()?;
        let is_signal = self.accept(TokenKind::Signal)?.is_some();
        let name = self.expect_with(TokenKind::Name, STATEMENT_STARTS)?;
        if !is_signal && self.is_next(TokenKind::LeftParen) {
            let is_panel = name.text == "panel";
            let call = self.call(name, 0)?;
            if is_panel && self.is_next(TokenKind::LeftBrace) {
                return Ok(Statement::Panel(call, self.block(depth + 1)?));
            }
            return Ok(Statement::Call(call));
        }
        self.expect_with(TokenKind::Assign, "이름 뒤에는 = 과 식을 적습니다.")?;
        let value = self.expression(priority::LOWEST, 0)?;
        Ok(if is_signal {
            Statement::Signal(name, value)
        } else {
            Statement::Bind(name, value)
        })
    }

    fn reject_else(&self) -> Result<()> {
        if !self.is_next_name("else") {
            return Ok(());
        }
        Err(self.lookahead.error(
            "E_SYNTAX",
            "else는 없습니다. 반대 조건을 적은 if를 하나 더 쓰세요.",
        ))
    }

    fn call(&mut self, token: Token<'a>, depth: usize) -> Result<ExprId> {
        self.expect(TokenKind::LeftParen)?;
        let mut arguments = Vec::new();
        if !self.is_next(TokenKind::RightParen) {
            arguments.push(self.expression(priority::LOWEST, depth + 1)?);
            while self.accept(TokenKind::Comma)?.is_some() {
                arguments.push(self.expression(priority::LOWEST, depth + 1)?);
            }
        }
        let end = self.expect_with(TokenKind::RightParen, "인자는 쉼표로 나눕니다.")?;
        let span = token.span.to(end.span);
        Ok(self.push(token, span, ExprKind::Call(arguments)))
    }

    fn expression(&mut self, minimum: u8, depth: usize) -> Result<ExprId> {
        if depth > MAX_DEPTH {
            return Err(self.lookahead.error(
                "E_DEPTH",
                "식을 너무 깊게 겹쳤습니다. 일부를 변수에 먼저 담으세요.",
            ));
        }
        let mut left = self.operand(minimum, depth)?;
        let mut previous = None;
        while let Some((priority, op)) =
            find_operator(&self.lookahead).filter(|(priority, _)| *priority >= minimum)
        {
            let token = self.take()?;
            if priority == priority::RELATIVE && previous == Some(priority) {
                return Err(token.error(
                    "E_SYNTAX",
                    "vs는 연달아 쓸 수 없습니다. 비교 기준을 하나만 적으세요.",
                ));
            }
            if priority == priority::COMPARE && previous == Some(priority) {
                return Err(token.error(
                    "E_SYNTAX",
                    "비교는 잇달아 쓸 수 없습니다. a < b and b < c처럼 and로 나누세요.",
                ));
            }
            let right = self.expression(priority + 1, depth + 1)?;
            let span = self.span(left).to(self.span(right));
            left = self.push(token, span, ExprKind::Binary(op, left, right));
            previous = Some(priority);
        }
        Ok(left)
    }

    fn operand(&mut self, minimum: u8, depth: usize) -> Result<ExprId> {
        if let Some(token) = self.accept(TokenKind::Minus)? {
            let input = self.expression(priority::NEGATE, depth + 1)?;
            let span = token.span.to(self.span(input));
            return Ok(self.push(token, span, ExprKind::Negate(input)));
        }
        let Some(token) = self.accept(TokenKind::Not)? else {
            return self.primary(depth);
        };
        if minimum > priority::NOT {
            return Err(token.error(
                "E_SYNTAX",
                "이 자리의 not은 (not 조건)처럼 괄호로 묶으세요.",
            ));
        }
        let input = self.expression(priority::NOT, depth + 1)?;
        let span = token.span.to(self.span(input));
        Ok(self.push(token, span, ExprKind::Not(input)))
    }

    fn primary(&mut self, depth: usize) -> Result<ExprId> {
        let mut value = match self.lookahead.kind {
            TokenKind::LeftParen => {
                self.take()?;
                let value = self.expression(priority::LOWEST, depth + 1)?;
                self.expect(TokenKind::RightParen)?;
                value
            }
            TokenKind::Number | TokenKind::Text | TokenKind::True | TokenKind::False => {
                let token = self.take()?;
                let span = token.span;
                self.push(token, span, ExprKind::Literal)
            }
            TokenKind::Name => {
                let token = self.take()?;
                if self.is_next(TokenKind::LeftParen) {
                    self.call(token, depth)?
                } else {
                    self.name(token)?
                }
            }
            _ => return Err(self.unexpected("여기에는 값이나 식이 와야 합니다.", "")),
        };
        while let Some(bracket) = self.accept(TokenKind::LeftBracket)? {
            let bars = self.expression(priority::LOWEST, depth + 1)?;
            let end = self.expect(TokenKind::RightBracket)?;
            let span = self.span(value).to(end.span);
            value = self.push(bracket, span, ExprKind::History(value, bars));
        }
        Ok(value)
    }

    fn name(&mut self, mut token: Token<'a>) -> Result<ExprId> {
        let mut path = token.text.clone();
        while self.accept(TokenKind::Dot)?.is_some() {
            let member = self.expect_with(TokenKind::Name, "점 뒤에는 이름을 이어서 적습니다.")?;
            let path = path.to_mut();
            path.push('.');
            path.push_str(&member.text);
            token.span = token.span.to(member.span);
        }
        let span = token.span;
        Ok(self.push(token, span, ExprKind::Name(path)))
    }
}

fn explain_setting(name: &str) -> String {
    format!(
        "guard에는 stop_loss와 max_buys만 적을 수 있습니다: {name}. guard {{ stop_loss = 3% }}처럼 적으세요."
    )
}
