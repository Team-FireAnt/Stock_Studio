//! 숫자와 글자를 값으로 바꾼다(명세 3.2). 숫자는 부동소수점을 거치지 않고 백만 배 한 정수가 된다.

use alchemy_module::fixed::SCALE;
use alchemy_module::Kind;

use crate::diagnostic::Result;
use crate::lexer::{Token, TokenKind};

/// 긴 이름이 앞에 있어야 `천만`을 `천`으로 읽지 않는다.
const MULTIPLIERS: [(&str, i64); 4] = [
    ("천만", 10_000_000),
    ("천", 1_000),
    ("만", 10_000),
    ("억", 100_000_000),
];

/// 숫자와 바로 붙은 단위까지의 바이트 수. `source`는 숫자로 시작해야 한다.
pub fn measure_number(source: &str) -> usize {
    let bytes = source.as_bytes();
    let count_digits = |start: usize| {
        bytes[start..]
            .iter()
            .take_while(|byte| byte.is_ascii_digit())
            .count()
    };
    let mut end = if bytes[0] == b'0' { 1 } else { count_digits(0) };
    if bytes.get(end) == Some(&b'.') {
        let fraction = count_digits(end + 1);
        if fraction > 0 {
            end += 1 + fraction;
        }
    }
    end + measure_unit(&source[end..])
}

fn measure_unit(text: &str) -> usize {
    if let Some(unit) = ["KRW", "shares", "%", "m"]
        .into_iter()
        .find(|unit| text.starts_with(unit))
    {
        return unit.len();
    }
    let multiplier = MULTIPLIERS
        .iter()
        .find(|(name, _)| text.starts_with(name))
        .map_or(0, |(name, _)| name.len());
    // 배수만 남으면 렉서가 숫자와 배수 전체를 잘못된 표기로 진단한다.
    text[multiplier..]
        .chars()
        .next()
        .filter(|next| matches!(next, '원' | '주'))
        .map_or(0, |unit| multiplier + unit.len_utf8())
}

/// 소스의 숫자를 수와 단위로 나눈 것.
pub struct NumberParts<'t> {
    pub digits: &'t str,
    pub unit: &'t str,
}

pub fn split_number(text: &str) -> NumberParts<'_> {
    let split = text
        .find(|next: char| !next.is_ascii_digit() && next != '.')
        .unwrap_or(text.len());
    let (digits, unit) = text.split_at(split);
    NumberParts { digits, unit }
}

pub fn multiplier(name: &str) -> Option<i64> {
    MULTIPLIERS
        .iter()
        .find(|(candidate, _)| *candidate == name)
        .map(|(_, multiplier)| *multiplier)
}

impl NumberParts<'_> {
    fn kind(&self) -> Kind {
        match self.unit {
            "" => Kind::Number,
            "%" => Kind::Ratio,
            "m" => Kind::Duration,
            "shares" => Kind::Quantity,
            unit if unit.ends_with('주') => Kind::Quantity,
            _ => Kind::Krw,
        }
    }
}

pub fn read_number(token: &Token<'_>) -> Result<(Kind, i64)> {
    let parts = split_number(&token.text);
    let (kind, digits) = (parts.kind(), parts.digits);
    if matches!(parts.unit, "shares" | "m") && digits.contains('.') {
        return Err(token.error(
            "E_LITERAL",
            "분과 주 수는 소수점 없이 5m, 10주처럼 정수로 적으세요.",
        ));
    }
    let scale = match kind {
        Kind::Ratio => SCALE / 100,
        _ => multiplier(parts.unit.trim_end_matches(['원', '주'])).unwrap_or(1) * SCALE,
    };
    if kind == Kind::Quantity && !fits_scale(digits, scale / SCALE) {
        return Err(token.error(
            "E_LITERAL",
            "주식은 1주보다 잘게 나눌 수 없습니다. 정수로 적으세요.",
        ));
    }
    if !fits_scale(digits, scale) {
        return Err(token.error(
            "E_LITERAL",
            "소수점 아래는 단위를 곱한 뒤 여섯 자리까지 쓸 수 있습니다. 자릿수를 줄이세요.",
        ));
    }
    let value = scale_digits(digits, scale).ok_or_else(|| {
        token.error(
            "E_LITERAL",
            "너무 큰 수입니다. 약 9.2조(9,223,372,036,854)까지 쓸 수 있습니다.",
        )
    })?;
    Ok((kind, value))
}

/// 소수부에 `scale`(10의 거듭제곱)을 곱하면 정수가 되는지 본다. 뒤에 붙은 0은 세지 않는다.
fn fits_scale(digits: &str, scale: i64) -> bool {
    let fraction = digits.split_once('.').map_or("", |(_, fraction)| fraction);
    fraction.trim_end_matches('0').len() <= scale.ilog10() as usize
}

fn scale_digits(digits: &str, scale: i64) -> Option<i64> {
    let (whole, fraction) = digits.split_once('.').unwrap_or((digits, ""));
    let mut value = whole.parse::<i64>().ok()?.checked_mul(scale)?;
    let mut place = scale;
    for digit in fraction.trim_end_matches('0').bytes() {
        place /= 10;
        value = value.checked_add(i64::from(digit - b'0') * place)?;
    }
    Some(value)
}

/// 따옴표를 벗기고 이스케이프를 푼다. 낱말로 나눌 때 이미 모양을 확인했다.
pub fn read_text(token: &Token<'_>) -> String {
    debug_assert_eq!(token.kind, TokenKind::Text);
    let inside = &token.text[1..token.text.len() - 1];
    let mut text = String::with_capacity(inside.len());
    let mut characters = inside.chars();
    while let Some(character) = characters.next() {
        let is_escape = character == '\\';
        text.extend(if is_escape {
            characters.next()
        } else {
            Some(character)
        });
    }
    text
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::diagnostic::{Position, Span};

    fn read(text: &str) -> std::result::Result<(Kind, i64), &'static str> {
        let position = Position { line: 1, column: 1 };
        let token = Token {
            kind: TokenKind::Number,
            text: text.into(),
            span: Span {
                start: position,
                end: position,
            },
        };
        assert_eq!(measure_number(text), text.len(), "{text}");
        read_number(&token).map_err(|error| error.code)
    }

    #[test]
    fn units_scale_exactly() {
        let won = |amount: i64| Ok((Kind::Krw, amount * SCALE));
        for (text, expected) in [
            ("20", Ok((Kind::Number, 20 * SCALE))),
            ("0.03", Ok((Kind::Number, 30_000))),
            ("3%", Ok((Kind::Ratio, 30_000))),
            ("0.0001%", Ok((Kind::Ratio, 1))),
            ("70000원", won(70_000)),
            ("70000KRW", won(70_000)),
            ("5천원", won(5_000)),
            ("3만원", won(30_000)),
            ("5천만원", won(50_000_000)),
            ("1.5억원", won(150_000_000)),
            ("10만원", won(100_000)),
            ("10주", Ok((Kind::Quantity, 10 * SCALE))),
            ("10.0주", Ok((Kind::Quantity, 10 * SCALE))),
            ("10shares", Ok((Kind::Quantity, 10 * SCALE))),
            ("2천주", Ok((Kind::Quantity, 2_000 * SCALE))),
            ("1.5만주", Ok((Kind::Quantity, 15_000 * SCALE))),
            ("5천만주", Ok((Kind::Quantity, 50_000_000 * SCALE))),
            ("1억주", Ok((Kind::Quantity, 100_000_000 * SCALE))),
            ("5m", Ok((Kind::Duration, 5 * SCALE))),
            ("9223372036854.775807원", Ok((Kind::Krw, i64::MAX))),
            ("9223372036854.775808원", Err("E_LITERAL")),
            ("99999999999999999999", Err("E_LITERAL")),
            ("0.00001%", Err("E_LITERAL")),
            ("0.0000001", Err("E_LITERAL")),
            ("1.5주", Err("E_LITERAL")),
            ("1.00001만주", Err("E_LITERAL")),
            ("10.0shares", Err("E_LITERAL")),
            ("1.5m", Err("E_LITERAL")),
        ] {
            assert_eq!(read(text), expected, "{text}");
        }
    }
}
