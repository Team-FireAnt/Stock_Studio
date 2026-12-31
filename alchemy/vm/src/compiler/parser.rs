use std::borrow::Cow;
use std::mem;

use crate::module::{Binary, Unary};

use super::lexer::{quoted, Lexer, Token};
use super::Result;

pub(super) type ExprId = usize;

pub(super) struct Expr<'a> {
    pub token: Token<'a>,
    pub kind: ExprKind<'a>,
}

pub(super) enum ExprKind<'a> {
    Literal,
    Name(Cow<'a, str>),
    Call(Vec<ExprId>),
    History(ExprId, ExprId),
    Unary(Unary, ExprId),
    Binary(Binary, ExprId, ExprId),
}

pub(super) enum Statement<'a> {
    Bind(Token<'a>, ExprId),
    Signal(Token<'a>, ExprId),
    Call(ExprId),
    If(Token<'a>, ExprId, Vec<Statement<'a>>),
    Panel(ExprId, Vec<Statement<'a>>),
}

pub(super) struct Program<'a> {
    pub period: Token<'a>,
    pub guard: Option<ExprId>,
    pub expressions: Vec<Expr<'a>>,
    pub statements: Vec<Statement<'a>>,
}

struct Parser<'a> {
    lexer: Lexer<'a>,
    lookahead: Token<'a>,
    expressions: Vec<Expr<'a>>,
}

const DEPTH_LIMIT: usize = 256;

pub(super) fn operator(kind: &str) -> Option<(u8, Binary)> {
    use Binary::*;
    Some(match kind {
        "or" => (1, Or),
        "and" => (2, And),
        "==" => (4, Eq),
        "!=" => (4, Ne),
        "<" => (4, Lt),
        "<=" => (4, Le),
        ">" => (4, Gt),
        ">=" => (4, Ge),
        "+" => (5, Add),
        "-" => (5, Sub),
        "*" => (6, Mul),
        "/" => (6, Div),
        _ => return None,
    })
}

pub(super) fn parse(source: &str) -> Result<Program<'_>> {
    let mut lexer = Lexer::new(source);
    let lookahead = lexer.next()?;
    Parser {
        lexer,
        lookahead,
        expressions: Vec::new(),
    }
    .program()
}

impl<'a> Parser<'a> {
    fn take(&mut self) -> Result<Token<'a>> {
        if self.lookahead.kind == "EOF" {
            return Ok(self.lookahead.clone());
        }
        Ok(mem::replace(&mut self.lookahead, self.lexer.next()?))
    }

    fn expect(&mut self, kind: &'static str) -> Result<Token<'a>> {
        self.accept(kind)?.ok_or_else(|| {
            self.lookahead.error(
                "E_SYNTAX",
                format!(
                    "{} 필요. 입력: {}",
                    quoted(kind),
                    quoted(&self.lookahead.text)
                ),
            )
        })
    }

    fn accept(&mut self, kind: &str) -> Result<Option<Token<'a>>> {
        if self.lookahead.kind == kind {
            Ok(Some(self.take()?))
        } else {
            Ok(None)
        }
    }

    fn lines(&mut self) -> Result<()> {
        while self.accept("NL")?.is_some() {}
        Ok(())
    }

    fn push(&mut self, token: Token<'a>, kind: ExprKind<'a>) -> ExprId {
        let id = self.expressions.len();
        self.expressions.push(Expr { token, kind });
        id
    }

    fn program(mut self) -> Result<Program<'a>> {
        self.lines()?;
        let guard = if self.accept("guard")?.is_some() {
            self.expect("{")?;
            self.lines()?;
            let name = self.expect("name")?;
            if name.text != "stop_loss" {
                return Err(name.error("E_GUARD", "stop_loss 설정이 필요합니다."));
            }
            self.expect("=")?;
            let value = self.expression(1, 0)?;
            self.lines()?;
            self.expect("}")?;
            self.lines()?;
            Some(value)
        } else {
            None
        };
        self.expect("on")?;
        let handler = self.expect("name")?;
        if !matches!(handler.text.as_ref(), "bar_close" | "candle") {
            return Err(handler.error("E_SYNTAX", "bar_close 또는 candle 핸들러가 필요합니다."));
        }
        self.expect("(")?;
        let period = self.expect("number")?;
        self.expect(")")?;
        let statements = self.block(0)?;
        self.lines()?;
        self.expect("EOF")?;
        Ok(Program {
            period,
            guard,
            expressions: self.expressions,
            statements,
        })
    }

    fn block(&mut self, depth: usize) -> Result<Vec<Statement<'a>>> {
        if depth > DEPTH_LIMIT {
            return Err(self
                .lookahead
                .error("E_DEPTH", "블록 깊이 제한을 초과했습니다."));
        }
        self.expect("{")?;
        self.lines()?;
        let mut statements = Vec::new();
        while self.lookahead.kind != "}" {
            statements.push(self.statement(depth)?);
            if self.lookahead.kind != "}" {
                self.expect("NL")?;
                self.lines()?;
            }
        }
        self.expect("}")?;
        Ok(statements)
    }

    fn statement(&mut self, depth: usize) -> Result<Statement<'a>> {
        if let Some(token) = self.accept("if")? {
            let condition = self.expression(1, 0)?;
            return Ok(Statement::If(token, condition, self.block(depth + 1)?));
        }
        let signal = self.accept("signal")?.is_some();
        let name = self.expect("name")?;
        if !signal && self.lookahead.kind == "(" {
            let is_panel = name.text == "panel";
            let call = self.call(name, 0)?;
            if is_panel && self.lookahead.kind == "{" {
                return Ok(Statement::Panel(call, self.block(depth + 1)?));
            }
            return Ok(Statement::Call(call));
        }
        self.expect("=")?;
        let value = self.expression(1, 0)?;
        Ok(if signal {
            Statement::Signal(name, value)
        } else {
            Statement::Bind(name, value)
        })
    }

    fn call(&mut self, token: Token<'a>, depth: usize) -> Result<ExprId> {
        self.expect("(")?;
        let mut args = Vec::new();
        if self.lookahead.kind != ")" {
            args.push(self.expression(1, depth + 1)?);
            while self.accept(",")?.is_some() {
                args.push(self.expression(1, depth + 1)?);
            }
        }
        self.expect(")")?;
        Ok(self.push(token, ExprKind::Call(args)))
    }

    fn expression(&mut self, minimum: u8, depth: usize) -> Result<ExprId> {
        if depth > DEPTH_LIMIT {
            return Err(self
                .lookahead
                .error("E_DEPTH", "수식 깊이 제한을 초과했습니다."));
        }
        let token = self.take()?;
        let mut left = match token.kind {
            "-" | "not" => {
                if token.kind == "not" && minimum > 3 {
                    return Err(token.error("E_SYNTAX", "not 표현식을 괄호로 묶으세요."));
                }
                let (op, priority) = if token.kind == "-" {
                    (Unary::Neg, 7)
                } else {
                    (Unary::Not, 3)
                };
                let operand = self.expression(priority, depth + 1)?;
                self.push(token, ExprKind::Unary(op, operand))
            }
            _ => self.primary(token, depth)?,
        };
        let mut compared = false;
        while let Some((priority, op)) =
            operator(self.lookahead.kind).filter(|(p, _)| *p >= minimum)
        {
            let token = self.take()?;
            if priority == 4 && compared {
                return Err(token.error("E_SYNTAX", "비교를 and로 연결하세요."));
            }
            let right = self.expression(priority + 1, depth + 1)?;
            left = self.push(token, ExprKind::Binary(op, left, right));
            compared = priority == 4;
        }
        Ok(left)
    }

    fn primary(&mut self, token: Token<'a>, depth: usize) -> Result<ExprId> {
        let mut node = match token.kind {
            "(" => {
                let node = self.expression(1, depth + 1)?;
                self.expect(")")?;
                node
            }
            "number" | "string" | "true" | "false" => self.push(token, ExprKind::Literal),
            "name" if self.lookahead.kind == "(" => self.call(token, depth)?,
            "name" => {
                let mut path = token.text.clone();
                while self.accept(".")?.is_some() {
                    let member = self.expect("name")?;
                    let path = path.to_mut();
                    path.push('.');
                    path.push_str(&member.text);
                }
                self.push(token, ExprKind::Name(path))
            }
            _ => return Err(token.error("E_SYNTAX", "수식이 필요합니다.")),
        };
        while let Some(bracket) = self.accept("[")? {
            let offset = self.expression(1, depth + 1)?;
            self.expect("]")?;
            node = self.push(bracket, ExprKind::History(node, offset));
        }
        Ok(node)
    }
}
