//! 틀린 곳과 고치는 방법을 담는 진단이다. 자리는 화면이 그대로 밑줄을 긋는 데 쓴다.

use std::fmt;

/// 1부터 세는 줄과 칸. 칸은 바이트가 아니라 유니코드 글자 수다.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Position {
    pub line: usize,
    pub column: usize,
}

/// `end`는 마지막 글자의 다음 칸이다.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Span {
    pub start: Position,
    pub end: Position,
}

impl Span {
    /// 두 자리를 모두 덮는 자리. `self`가 앞에 있어야 한다.
    pub fn to(self, last: Self) -> Self {
        Self {
            start: self.start,
            end: last.end,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Diagnostic {
    pub code: &'static str,
    pub span: Span,
    pub message: String,
}

pub(crate) type Result<T> = std::result::Result<T, Diagnostic>;

impl Diagnostic {
    pub(crate) fn new(code: &'static str, span: Span, message: impl Into<String>) -> Self {
        Self {
            code,
            span,
            message: message.into(),
        }
    }
}

impl fmt::Display for Diagnostic {
    fn fmt(&self, output: &mut fmt::Formatter<'_>) -> fmt::Result {
        let Position { line, column } = self.span.start;
        write!(output, "{line}:{column} {} {}", self.code, self.message)
    }
}

impl std::error::Error for Diagnostic {}
