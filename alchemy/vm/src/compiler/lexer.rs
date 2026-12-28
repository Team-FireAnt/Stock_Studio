use std::borrow::Cow;

use unicode_ident::{is_xid_continue, is_xid_start};
use unicode_normalization::{is_nfc, UnicodeNormalization};

use super::{Diagnostic, Result};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) struct Location {
    pub line: usize,
    pub column: usize,
}

#[derive(Clone)]
pub(super) struct Token<'a> {
    pub kind: &'static str,
    pub text: Cow<'a, str>,
    pub location: Location,
}

impl Token<'_> {
    pub fn error(&self, code: &'static str, message: impl Into<String>) -> Diagnostic {
        Diagnostic::new(self.location.line, self.location.column, code, message)
    }
}

pub(super) struct Lexer<'a> {
    remaining: &'a str,
    location: Location,
    delimiters: Vec<(&'static str, Location)>,
    newline_depth: usize,
}

pub(super) fn is_keyword(name: &str) -> bool {
    keyword(name) != "name"
}

fn keyword(name: &str) -> &'static str {
    match name {
        "on" => "on",
        "signal" => "signal",
        "and" => "and",
        "or" => "or",
        "not" => "not",
        "true" => "true",
        "false" => "false",
        "if" => "if",
        "guard" => "guard",
        _ => "name",
    }
}

fn symbol(ch: char) -> Option<&'static str> {
    Some(match ch {
        '(' => "(",
        ')' => ")",
        '[' => "[",
        ']' => "]",
        '{' => "{",
        '}' => "}",
        '.' => ".",
        ',' => ",",
        '=' => "=",
        '+' => "+",
        '-' => "-",
        '*' => "*",
        '/' => "/",
        '<' => "<",
        '>' => ">",
        _ => return None,
    })
}

fn string_end(source: &str) -> Option<usize> {
    let mut escaped = false;
    for (i, ch) in source.char_indices().skip(1) {
        if escaped {
            if !matches!(ch, '\\' | '"') {
                return None;
            }
            escaped = false;
        } else {
            match ch {
                '\\' => escaped = true,
                '"' => return Some(i + 1),
                '\r' | '\n' => return None,
                _ => {}
            }
        }
    }
    None
}

const WON_MULTIPLIERS: &[(&str, i64)] = &[
    ("천만", 10_000_000),
    ("천", 1_000),
    ("만", 10_000),
    ("억", 100_000_000),
];

pub(super) fn korean_unit(suffix: &str) -> (bool, i64) {
    let multiplier = suffix.trim_end_matches(['원', '주']);
    let factor = WON_MULTIPLIERS
        .iter()
        .find(|(unit, _)| *unit == multiplier)
        .map_or(1, |(_, factor)| *factor);
    (suffix.ends_with('주'), factor)
}

fn number_end(source: &str) -> usize {
    let bytes = source.as_bytes();
    let mut end = 1;
    if bytes[0] != b'0' {
        while bytes.get(end).is_some_and(u8::is_ascii_digit) {
            end += 1;
        }
    }
    if bytes.get(end) == Some(&b'.') && bytes.get(end + 1).is_some_and(u8::is_ascii_digit) {
        end += 2;
        while bytes.get(end).is_some_and(u8::is_ascii_digit) {
            end += 1;
        }
    }
    let tail = &source[end..];
    for suffix in ["KRW", "shares", "%", "m", "s"] {
        if tail.starts_with(suffix) {
            return end + suffix.len();
        }
    }
    for (multiplier, _) in WON_MULTIPLIERS {
        if let Some(rest) = tail.strip_prefix(multiplier) {
            let unit = rest.chars().next().filter(|ch| matches!(ch, '원' | '주'));
            return end + multiplier.len() + unit.map_or(0, char::len_utf8);
        }
    }
    end + tail
        .chars()
        .next()
        .filter(|ch| matches!(ch, '원' | '주'))
        .map_or(0, char::len_utf8)
}

/// Match the Python CLI's source spelling in diagnostics, including quote choice.
pub(super) fn quoted(text: &str) -> String {
    use std::fmt::Write as _;
    let quote = if text.contains('\'') && !text.contains('"') {
        '"'
    } else {
        '\''
    };
    let mut result = String::from(quote);
    for ch in text.chars() {
        match ch {
            '\n' => result.push_str("\\n"),
            '\r' => result.push_str("\\r"),
            '\t' => result.push_str("\\t"),
            '\\' => result.push_str("\\\\"),
            ch if ch == quote => {
                result.push('\\');
                result.push(ch);
            }
            ch if (ch != ' ' && ch.is_whitespace())
                || ch.is_control()
                || matches!(ch,
                    '\u{ad}' | '\u{200b}'..='\u{200f}' | '\u{202a}'..='\u{202e}' |
                    '\u{2060}'..='\u{206f}' | '\u{feff}') =>
            {
                let n = u32::from(ch);
                if n <= 0xff {
                    write!(result, "\\x{n:02x}").unwrap();
                } else if n <= 0xffff {
                    write!(result, "\\u{n:04x}").unwrap();
                } else {
                    write!(result, "\\U{n:08x}").unwrap();
                }
            }
            ch => result.push(ch),
        }
    }
    result.push(quote);
    result
}

impl<'a> Lexer<'a> {
    pub fn new(source: &'a str) -> Self {
        Self {
            remaining: source,
            location: Location { line: 1, column: 1 },
            delimiters: Vec::new(),
            newline_depth: 0,
        }
    }

    pub fn next(&mut self) -> Result<Token<'a>> {
        loop {
            let source = self.remaining;
            let location = self.location;
            let Some(ch) = source.chars().next() else {
                if let Some(&(expected, opened)) = self.delimiters.last() {
                    return Err(Diagnostic::new(
                        opened.line,
                        opened.column,
                        "E_DELIMITER",
                        format!("{expected}가 필요합니다."),
                    ));
                }
                return Ok(Token {
                    kind: "EOF",
                    text: "".into(),
                    location,
                });
            };
            let error =
                |code, message| Diagnostic::new(location.line, location.column, code, message);
            if matches!(ch, ' ' | '\t') {
                self.remaining = &source[1..];
                self.location.column += 1;
                continue;
            }
            if source.starts_with("//") {
                self.remaining = &source[source.find('\n').unwrap_or(source.len())..];
                continue;
            }
            if ch == '\n' {
                self.remaining = &source[1..];
                self.location.line += 1;
                self.location.column = 1;
                if self.newline_depth == 0 {
                    return Ok(Token {
                        kind: "NL",
                        text: "\n".into(),
                        location,
                    });
                }
                continue;
            }

            let (kind, width) = if ch == '"' {
                (
                    "string",
                    string_end(source).ok_or_else(|| {
                        error(
                            "E_LITERAL",
                            "문자열 또는 이스케이프가 올바르지 않습니다.".into(),
                        )
                    })?,
                )
            } else if ch.is_ascii_digit() {
                let width = number_end(source);
                if source[width..]
                    .chars()
                    .next()
                    .is_some_and(|next| is_xid_continue(next) || matches!(next, '.' | '%'))
                {
                    return Err(error(
                        "E_LITERAL",
                        "숫자 또는 단위 표기가 올바르지 않습니다.".into(),
                    ));
                }
                ("number", width)
            } else if ch == '_' || is_xid_start(ch) {
                let width = source[ch.len_utf8()..]
                    .char_indices()
                    .find(|&(_, next)| !is_xid_continue(next))
                    .map_or(source.len(), |(i, _)| i + ch.len_utf8());
                let name = &source[..width];
                self.remaining = &source[width..];
                self.location.column += name.chars().count();
                let text = if is_nfc(name) {
                    Cow::Borrowed(name)
                } else {
                    Cow::Owned(name.nfc().collect())
                };
                return Ok(Token {
                    kind: keyword(&text),
                    text,
                    location,
                });
            } else if let Some(kind) = [">=", "<=", "==", "!="]
                .into_iter()
                .find(|pair| source.starts_with(pair))
            {
                (kind, 2)
            } else {
                (
                    symbol(ch).ok_or_else(|| {
                        error(
                            "E_LEX",
                            format!("알 수 없는 문자 {}", quoted(&ch.to_string())),
                        )
                    })?,
                    1,
                )
            };

            let closing = match kind {
                "(" => Some(")"),
                "[" => Some("]"),
                "{" => Some("}"),
                _ => None,
            };
            if let Some(closing) = closing {
                self.delimiters.push((closing, location));
                if closing != "}" {
                    self.newline_depth += 1;
                }
            } else if matches!(kind, ")" | "]" | "}") {
                let expected = self
                    .delimiters
                    .last()
                    .map_or("없음", |(expected, _)| *expected);
                if kind != expected {
                    return Err(error(
                        "E_DELIMITER",
                        format!("기대하는 닫는 기호: {expected}"),
                    ));
                }
                self.delimiters.pop();
                if kind != "}" {
                    self.newline_depth -= 1;
                }
            }
            let raw = &source[..width];
            self.remaining = &source[width..];
            self.location.column += raw.chars().count();
            return Ok(Token {
                kind,
                text: raw.into(),
                location,
            });
        }
    }
}
