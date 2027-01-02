//! 소스를 낱말로 나눈다(명세 3.2).
//!
//! 파서가 다음 낱말을 달라고 할 때마다 하나씩 읽는다. 그래서 앞에 있는 문법 오류가 뒤의 글자 오류보다 먼저 나온다.

use std::borrow::Cow;

use crate::diagnostic::{Diagnostic, Position, Result, Span};
use crate::literal::measure_number;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TokenKind {
    Name,
    Number,
    Text,
    NewLine,
    End,
    On,
    Signal,
    And,
    Or,
    Not,
    True,
    False,
    If,
    Guard,
    LeftParen,
    RightParen,
    LeftBracket,
    RightBracket,
    LeftBrace,
    RightBrace,
    Dot,
    Comma,
    Assign,
    Plus,
    Minus,
    Star,
    Slash,
    Less,
    LessEqual,
    Greater,
    GreaterEqual,
    Equal,
    NotEqual,
}

impl TokenKind {
    /// "여기에는 … 와야 합니다"에 들어갈 말. 조사까지 붙여 둔다.
    pub fn describe(self) -> &'static str {
        match self {
            Self::Name => "이름이",
            Self::Number => "숫자가",
            Self::Text => "큰따옴표로 감싼 글자가",
            Self::NewLine => "줄바꿈이",
            Self::End => "파일의 끝이",
            Self::On => "'on'이",
            Self::LeftParen => "'(' 기호가",
            Self::RightParen => "')' 기호가",
            Self::LeftBracket => "'[' 기호가",
            Self::RightBracket => "']' 기호가",
            Self::LeftBrace => "'{' 기호가",
            Self::RightBrace => "'}' 기호가",
            Self::Assign => "'=' 기호가",
            _ => "다른 낱말이",
        }
    }
}

#[derive(Debug, Clone)]
pub struct Token<'a> {
    pub kind: TokenKind,
    /// 이름은 NFC로 고친 글자이고, 나머지는 소스에 적힌 그대로다.
    pub text: Cow<'a, str>,
    pub span: Span,
}

impl Token<'_> {
    pub fn error(&self, code: &'static str, message: impl Into<String>) -> Diagnostic {
        Diagnostic::new(code, self.span, message)
    }
}

pub fn find_keyword(name: &str) -> Option<TokenKind> {
    Some(match name {
        "on" => TokenKind::On,
        "signal" => TokenKind::Signal,
        "and" => TokenKind::And,
        "or" => TokenKind::Or,
        "not" => TokenKind::Not,
        "true" => TokenKind::True,
        "false" => TokenKind::False,
        "if" => TokenKind::If,
        "guard" => TokenKind::Guard,
        _ => return None,
    })
}

fn find_symbol(source: &str) -> Option<(TokenKind, usize)> {
    let pair = match source.get(..2) {
        Some(">=") => Some(TokenKind::GreaterEqual),
        Some("<=") => Some(TokenKind::LessEqual),
        Some("==") => Some(TokenKind::Equal),
        Some("!=") => Some(TokenKind::NotEqual),
        _ => None,
    };
    if let Some(kind) = pair {
        return Some((kind, 2));
    }
    let kind = match source.as_bytes().first()? {
        b'(' => TokenKind::LeftParen,
        b')' => TokenKind::RightParen,
        b'[' => TokenKind::LeftBracket,
        b']' => TokenKind::RightBracket,
        b'{' => TokenKind::LeftBrace,
        b'}' => TokenKind::RightBrace,
        b'.' => TokenKind::Dot,
        b',' => TokenKind::Comma,
        b'=' => TokenKind::Assign,
        b'+' => TokenKind::Plus,
        b'-' => TokenKind::Minus,
        b'*' => TokenKind::Star,
        b'/' => TokenKind::Slash,
        b'<' => TokenKind::Less,
        b'>' => TokenKind::Greater,
        _ => return None,
    };
    Some((kind, 1))
}

/// 열린 괄호와 그것을 닫을 기호.
struct Opened {
    closing: TokenKind,
    symbol: char,
    span: Span,
}

pub struct Lexer<'a> {
    remaining: &'a str,
    position: Position,
    opened: Vec<Opened>,
    /// 지금 열려 있는 `(`와 `[`의 수. 하나라도 있으면 줄바꿈을 건너뛴다.
    wrapped: usize,
}

impl<'a> Lexer<'a> {
    pub fn new(source: &'a str) -> Self {
        Self {
            remaining: source,
            position: Position { line: 1, column: 1 },
            opened: Vec::new(),
            wrapped: 0,
        }
    }

    pub fn next(&mut self) -> Result<Token<'a>> {
        self.skip_blanks()?;
        let source = self.remaining;
        let Some(first) = source.chars().next() else {
            return self.end();
        };
        match first {
            '\n' => {
                let token = self.take(TokenKind::NewLine, 1);
                self.position = Position {
                    line: token.span.start.line + 1,
                    column: 1,
                };
                Ok(token)
            }
            '"' => self.text(),
            '0'..='9' => self.number(),
            _ if first.is_ascii_alphabetic() => Ok(self.name()),
            _ => {
                let Some((kind, width)) = find_symbol(source) else {
                    let token = self.take(TokenKind::End, first.len_utf8());
                    return Err(token.error("E_LEX", explain_unknown(first)));
                };
                let token = self.take(kind, width);
                self.match_brackets(&token)?;
                Ok(token)
            }
        }
    }

    fn skip_blanks(&mut self) -> Result<()> {
        loop {
            let source = self.remaining;
            if source.starts_with([' ', '\t']) {
                self.remaining = &source[1..];
                self.position.column += 1;
            } else if source.starts_with("//") {
                let width = source.find('\n').unwrap_or(source.len());
                self.check_text(&source[..width], TextContext::Comment)?;
                self.advance(width);
            } else if self.wrapped > 0 && source.starts_with('\n') {
                self.remaining = &source[1..];
                self.position.line += 1;
                self.position.column = 1;
            } else {
                return Ok(());
            }
        }
    }

    fn check_text(&self, text: &str, context: TextContext) -> Result<()> {
        // 주석의 한글 뒤에서도 오류 위치는 바이트가 아닌 글자 단위다.
        let allowed = |ch: char| {
            ch.is_ascii_graphic()
                || ch == ' '
                || (matches!(context, TextContext::Comment) && is_hangul(ch))
        };
        if let Some(index) = text.chars().position(|ch| !allowed(ch)) {
            let start = Position {
                line: self.position.line,
                column: self.position.column + index,
            };
            let end = Position {
                column: start.column + 1,
                ..start
            };
            return Err(Diagnostic::new(
                "E_LEX",
                Span { start, end },
                match context {
                    TextContext::Comment => {
                        "주석에는 한글, 영문, 숫자, 공백과 ASCII 기호만 쓰세요."
                    }
                    TextContext::Quoted => "따옴표 안에는 영문, 숫자, 공백과 ASCII 기호만 쓰세요.",
                },
            ));
        }
        Ok(())
    }

    fn end(&mut self) -> Result<Token<'a>> {
        if let Some(opened) = self.opened.last() {
            let symbol = opened.symbol;
            return Err(Diagnostic::new(
                "E_DELIMITER",
                opened.span,
                format!("이 괄호를 닫는 '{symbol}'가 없습니다. 짝이 되는 자리에 적으세요."),
            ));
        }
        Ok(self.take(TokenKind::End, 0))
    }

    fn text(&mut self) -> Result<Token<'a>> {
        let source = self.remaining;
        let mut is_escaped = false;
        for (index, character) in source.char_indices().skip(1) {
            match character {
                '\n' => break,
                '"' | '\\' if is_escaped => is_escaped = false,
                _ if is_escaped => {
                    let token = self.take(TokenKind::Text, index + character.len_utf8());
                    return Err(token.error(
                        "E_LITERAL",
                        "글자 안에서 \\ 뒤에는 \" 또는 \\만 쓸 수 있습니다.",
                    ));
                }
                '\\' => is_escaped = true,
                '"' => {
                    self.check_text(&source[..index], TextContext::Quoted)?;
                    return Ok(self.take(TokenKind::Text, index + 1));
                }
                _ => {}
            }
        }
        let width = source.find('\n').unwrap_or(source.len());
        let token = self.take(TokenKind::Text, width);
        Err(token.error(
            "E_LITERAL",
            "글자를 닫는 큰따옴표가 없습니다. 같은 줄에서 \"로 닫으세요.",
        ))
    }

    fn number(&mut self) -> Result<Token<'a>> {
        let source = self.remaining;
        let width = measure_number(source);
        let is_broken = |next: char| next.is_alphanumeric() || matches!(next, '_' | '.' | '%');
        if !source[width..].starts_with(is_broken) {
            return Ok(self.take(TokenKind::Number, width));
        }
        let end = source.find(|next| !is_broken(next)).unwrap_or(source.len());
        let token = self.take(TokenKind::Number, end);
        let message = explain_broken_number(&token.text);
        Err(token.error("E_LITERAL", message))
    }

    fn name(&mut self) -> Token<'a> {
        let source = self.remaining;
        let first = source.chars().next().map_or(0, char::len_utf8);
        let width = source[first..]
            .find(|next: char| !(next.is_ascii_alphanumeric() || next == '_'))
            .map_or(source.len(), |rest| first + rest);
        let mut token = self.take(TokenKind::Name, width);
        token.kind = find_keyword(&token.text).unwrap_or(TokenKind::Name);
        token
    }

    fn match_brackets(&mut self, token: &Token<'_>) -> Result<()> {
        let (closing, symbol) = match token.kind {
            TokenKind::LeftParen => (TokenKind::RightParen, ')'),
            TokenKind::LeftBracket => (TokenKind::RightBracket, ']'),
            TokenKind::LeftBrace => (TokenKind::RightBrace, '}'),
            TokenKind::RightParen | TokenKind::RightBracket | TokenKind::RightBrace => {
                return self.close_bracket(token);
            }
            _ => return Ok(()),
        };
        self.wrapped += usize::from(closing != TokenKind::RightBrace);
        self.opened.push(Opened {
            closing,
            symbol,
            span: token.span,
        });
        Ok(())
    }

    fn close_bracket(&mut self, token: &Token<'_>) -> Result<()> {
        match self.opened.last() {
            None => Err(token.error(
                "E_DELIMITER",
                "이 괄호에 짝이 되는 여는 괄호가 없습니다. 지우거나 앞에 여는 괄호를 적으세요.",
            )),
            Some(opened) if opened.closing != token.kind => {
                let Position { line, column } = opened.span.start;
                Err(token.error(
                    "E_DELIMITER",
                    format!(
                        "여기서는 '{}'로 닫아야 합니다. {line}줄 {column}칸에서 연 괄호가 아직 닫히지 않았습니다.",
                        opened.symbol
                    ),
                ))
            }
            Some(_) => {
                self.wrapped -= usize::from(token.kind != TokenKind::RightBrace);
                self.opened.pop();
                Ok(())
            }
        }
    }

    fn take(&mut self, kind: TokenKind, width: usize) -> Token<'a> {
        let start = self.position;
        let text = &self.remaining[..width];
        self.advance(width);
        Token {
            kind,
            text: Cow::Borrowed(text),
            span: Span {
                start,
                end: self.position,
            },
        }
    }

    fn advance(&mut self, width: usize) {
        let (taken, rest) = self.remaining.split_at(width);
        self.position.column += taken.chars().count();
        self.remaining = rest;
    }
}

enum TextContext {
    Comment,
    Quoted,
}

// 완성형 음절과 분해된 자모, 호환 자모, 확장 자모를 허용하되 채움 문자는 제외한다.
fn is_hangul(ch: char) -> bool {
    matches!(
        ch,
        '가'..='힣'
            | '\u{1100}'..='\u{115e}'
            | '\u{1161}'..='\u{11ff}'
            | 'ㄱ'..='ㅣ'
            | '\u{3165}'..='\u{318e}'
            | '\u{a960}'..='\u{a97c}'
            | '\u{d7b0}'..='\u{d7c6}'
            | '\u{d7cb}'..='\u{d7fb}'
    )
}

fn explain_unknown(character: char) -> String {
    let advice = match character {
        '_' => return "이름은 영문자로 시작하세요. 밑줄(_)은 두 번째 글자부터 쓸 수 있습니다.".into(),
        '&' => "두 조건을 모두 볼 때는 and를 쓰세요.",
        '|' => "둘 가운데 하나만 볼 때는 or를 쓰세요.",
        '!' => "조건을 뒤집을 때는 not을, 다른지 볼 때는 !=를 쓰세요.",
        ';' => "문장은 줄을 바꿔 나눕니다. ;를 지우세요.",
        '\'' | '‘' | '’' | '“' | '”' => "글자는 큰따옴표(\")로 감싸세요.",
        '%' => "비율은 3%처럼 숫자에 붙여 적으세요. 나머지 연산은 없습니다.",
        ':' => "이름에 값을 담을 때는 =를 쓰세요.",
        '#' => "주석은 //로 시작합니다.",
        '≥' => ">=로 적으세요.",
        '≤' => "<=로 적으세요.",
        '≠' => "!=로 적으세요.",
        '×' => "곱하기는 *로 적으세요.",
        '÷' => "나누기는 /로 적으세요.",
        '₩' | '￦' => "금액은 10000원처럼 뒤에 원을 붙이세요.",
        _ if character.is_alphabetic() => {
            "이름은 영문자로 시작하고 그 뒤에는 영문자, 숫자, 밑줄을 쓰세요. 한글은 주석이나 숫자 뒤의 단위와 배수에 쓸 수 있습니다."
        }
        _ => "지우거나 쓸 수 있는 기호로 바꾸세요.",
    };
    // 보이지 않는 글자는 번호로 적어야 무엇을 지울지 알 수 있다.
    if character.is_control() || character.is_whitespace() || is_invisible(character) {
        return format!(
            "보이지 않는 글자(U+{:04X})가 있습니다. 지우고 띄어쓰기는 공백으로 다시 적으세요.",
            u32::from(character)
        );
    }
    format!("쓸 수 없는 글자입니다: {character}. {advice}")
}

fn is_invisible(character: char) -> bool {
    matches!(
        character,
        '\u{ad}' | '\u{200b}'..='\u{200f}' | '\u{202a}'..='\u{202e}' | '\u{2060}'..='\u{206f}' | '\u{feff}'
    )
}

fn explain_broken_number(text: &str) -> String {
    let digits = text.trim_end_matches(|next: char| !next.is_ascii_digit());
    let advice = if text.starts_with('0')
        && text[1..].starts_with(|next: char| next.is_ascii_digit())
    {
        "숫자는 0으로 시작할 수 없습니다. 종목 코드라면 \"990010\"처럼 큰따옴표로 감싸세요."
    } else if text.contains('_') {
        "숫자 안에 _를 넣지 말고 1000처럼 이어서 적으세요."
    } else if digits.contains(['e', 'E']) {
        "지수 표기 대신 1000처럼 모두 적으세요."
    } else if text.ends_with('.') {
        "소수점 뒤에 숫자를 적으세요."
    } else if text.ends_with(['h', 'd', 's', '분', '시']) {
        "시간은 5m이나 60m처럼 분으로 적으세요."
    } else {
        "숫자에 붙일 수 있는 것은 %, 원, 주, m과 천, 만, 천만, 억입니다. 10만원, 1.5억원, 3%처럼 적으세요."
    };
    format!("숫자나 단위의 모양이 올바르지 않습니다: {text}. {advice}")
}
