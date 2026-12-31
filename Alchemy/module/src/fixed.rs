//! 백만 배 한 정수로 하는 계산이다. 부동소수점을 쓰지 않아 어디서 돌려도 같은 값이 나온다.
//!
//! 나눗셈은 모두 가장 가까운 수로 반올림하고, 정확히 중간이면 짝수를 고른다(명세 4.6).

use std::fmt;

/// 1원, 1주, 1은 모두 1,000,000이다. 3%는 30,000이다.
pub const SCALE: i64 = 1_000_000;
const SCALE_WIDE: i128 = SCALE as i128;
const FRACTION_DIGITS: usize = 6;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MathError {
    DivideByZero,
    OutOfRange,
}

impl fmt::Display for MathError {
    fn fmt(&self, output: &mut fmt::Formatter<'_>) -> fmt::Result {
        output.write_str(match self {
            Self::DivideByZero => "0으로 나눌 수 없습니다. 분모가 0이 아닌지 먼저 확인하세요.",
            Self::OutOfRange => {
                "계산한 값이 표현할 수 있는 범위(약 9.2조)를 넘었습니다. 곱하는 수를 줄이세요."
            }
        })
    }
}

pub type MathResult = Result<i64, MathError>;

#[inline]
pub fn add(a: i64, b: i64) -> MathResult {
    a.checked_add(b).ok_or(MathError::OutOfRange)
}

#[inline]
pub fn subtract(a: i64, b: i64) -> MathResult {
    a.checked_sub(b).ok_or(MathError::OutOfRange)
}

#[inline]
pub fn negate(a: i64) -> MathResult {
    a.checked_neg().ok_or(MathError::OutOfRange)
}

#[inline]
pub fn multiply(a: i64, b: i64) -> MathResult {
    match a.checked_mul(b) {
        // 대부분은 64비트에 들어가고, 이쪽이 몇 배 빠르다.
        Some(product) => Ok(round_narrow(product, SCALE as u64, false)),
        None => round_div(i128::from(a) * i128::from(b), SCALE_WIDE),
    }
}

#[inline]
pub fn divide(a: i64, b: i64) -> MathResult {
    if b == 0 {
        return Err(MathError::DivideByZero);
    }
    match a.checked_mul(SCALE) {
        Some(numerator) => Ok(round_narrow(numerator, b.unsigned_abs(), b < 0)),
        None => round_div(i128::from(a) * SCALE_WIDE, i128::from(b)),
    }
}

/// 비율 (value - base) / base. `base`는 0보다 커야 한다.
#[inline]
pub fn change_ratio(value: i64, base: i64) -> MathResult {
    let change = subtract(value, base)?;
    divide(change, base)
}

/// 가장 가까운 정수로 나눈다. 정확히 중간이면 짝수다.
#[inline]
pub fn round_div(numerator: i128, denominator: i128) -> MathResult {
    if denominator == 0 {
        return Err(MathError::DivideByZero);
    }
    // 대부분은 64비트에 들어간다. 가장 작은 수는 부호를 바꾸면 넘칠 수 있어 넓은 쪽에 맡긴다.
    if let (Ok(n), Ok(d)) = (i64::try_from(numerator), i64::try_from(denominator)) {
        if n != i64::MIN {
            return Ok(round_narrow(n, d.unsigned_abs(), d < 0));
        }
    }
    round_wide(numerator, denominator)
}

fn round_wide(numerator: i128, denominator: i128) -> MathResult {
    let (n, d) = (numerator.unsigned_abs(), denominator.unsigned_abs());
    let (quotient, remainder) = (n / d, n % d);
    let rest = d - remainder;
    let is_up = remainder > rest || (remainder == rest && quotient % 2 == 1);
    let magnitude =
        i128::try_from(quotient + u128::from(is_up)).map_err(|_| MathError::OutOfRange)?;
    let signed = if (numerator < 0) != (denominator < 0) {
        -magnitude
    } else {
        magnitude
    };
    i64::try_from(signed).map_err(|_| MathError::OutOfRange)
}

/// 64비트 안에서 끝나는 나눗셈. 결과가 분자보다 커지지 않으므로 넘치지 않는다.
#[inline]
fn round_narrow(numerator: i64, denominator: u64, is_denominator_negative: bool) -> i64 {
    let n = numerator.unsigned_abs();
    let (quotient, remainder) = (n / denominator, n % denominator);
    let rest = denominator - remainder;
    let is_up = remainder > rest || (remainder == rest && quotient % 2 == 1);
    let magnitude = (quotient + u64::from(is_up)) as i64;
    if (numerator < 0) != is_denominator_negative {
        magnitude.wrapping_neg()
    } else {
        magnitude
    }
}

/// 모집단 표준편차(명세 6.1). `sum`은 합, `squares`는 제곱합이고 값은 백만 배 한 정수다.
pub fn standard_deviation(count: i64, sum: i128, squares: i128) -> MathResult {
    let n = i128::from(count);
    let spread = squares
        .checked_mul(n)
        .zip(sum.checked_mul(sum))
        .and_then(|(left, right)| left.checked_sub(right))
        .and_then(|spread| u128::try_from(spread).ok())
        .ok_or(MathError::OutOfRange)?;
    let n = n.unsigned_abs();
    let floor = spread.isqrt() / n;
    // 4D와 ((2r + 1) × N)²을 견주어 r과 r + 1 가운데 가까운 쪽을 고른다.
    let doubled = spread.checked_mul(4).ok_or(MathError::OutOfRange)?;
    let middle = (2 * floor + 1)
        .checked_mul(n)
        .and_then(|value| value.checked_mul(value))
        .ok_or(MathError::OutOfRange)?;
    let is_up = doubled > middle || (doubled == middle && floor % 2 == 1);
    i64::try_from(floor + u128::from(is_up)).map_err(|_| MathError::OutOfRange)
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DecimalError {
    /// 숫자가 아니거나 `1.`, `.5`처럼 한쪽이 비었다.
    Malformed,
    /// 소수가 여섯 자리를 넘는다.
    TooPrecise,
    OutOfRange,
}

/// 시세 표의 십진수를 백만 배 한 정수로 바꾼다. 부호와 지수는 받지 않는다.
pub fn parse_decimal(text: &[u8]) -> Result<i64, DecimalError> {
    let mut whole: i64 = 0;
    let mut index = 0;
    while let Some(digit) = read_digit(text, index) {
        whole = whole
            .checked_mul(10)
            .and_then(|value| value.checked_add(digit))
            .ok_or(DecimalError::OutOfRange)?;
        index += 1;
    }
    if index == 0 {
        return Err(DecimalError::Malformed);
    }
    let scaled = whole.checked_mul(SCALE).ok_or(DecimalError::OutOfRange)?;
    if index == text.len() {
        return Ok(scaled);
    }
    if text[index] != b'.' {
        return Err(DecimalError::Malformed);
    }
    let digits = &text[index + 1..];
    if digits.is_empty() || !digits.iter().all(u8::is_ascii_digit) {
        return Err(DecimalError::Malformed);
    }
    if digits.len() > FRACTION_DIGITS {
        return Err(DecimalError::TooPrecise);
    }
    let mut fraction = 0;
    for position in 0..FRACTION_DIGITS {
        fraction = fraction * 10 + read_digit(digits, position).unwrap_or(0);
    }
    scaled.checked_add(fraction).ok_or(DecimalError::OutOfRange)
}

#[inline]
fn read_digit(text: &[u8], index: usize) -> Option<i64> {
    text.get(index)
        .filter(|byte| byte.is_ascii_digit())
        .map(|byte| i64::from(byte - b'0'))
}

/// JSON의 수를 백만 배 한 정수로 바꾼다. 자바스크립트가 만든 긴 소수는 여섯 자리로 반올림한다.
/// `text`는 이미 JSON 수의 모양이어야 한다.
pub fn parse_json_number(text: &str) -> Option<i64> {
    let (is_negative, unsigned) = match text.strip_prefix('-') {
        Some(rest) => (true, rest),
        None => (false, text),
    };
    let (mantissa, exponent) = match unsigned.split_once(['e', 'E']) {
        Some((mantissa, exponent)) => (mantissa, exponent.parse::<i32>().ok()?),
        None => (unsigned, 0),
    };
    let (whole, fraction) = mantissa.split_once('.').unwrap_or((mantissa, ""));
    // 자릿수를 이어 붙인 정수에 10을 몇 번 곱하거나 나눌지로 바꾼다.
    let digits = whole.bytes().chain(fraction.bytes());
    let mut shift = exponent
        .checked_sub(i32::try_from(fraction.len()).ok()?)?
        .checked_add(FRACTION_DIGITS as i32)?;
    let mut value: i128 = 0;
    let mut has_lost_digits = false;
    for byte in digits {
        if value >= i128::MAX / 100 {
            // 이미 담을 수 있는 값보다 훨씬 크다. 남은 자릿수는 크기만 센다.
            shift = shift.checked_add(1)?;
            has_lost_digits |= byte != b'0';
            continue;
        }
        value = value * 10 + i128::from(byte - b'0');
    }
    while shift > 0 && value != 0 {
        value = value.checked_mul(10)?;
        shift -= 1;
    }
    let rounded = if shift < 0 && value != 0 {
        // 분모가 이만큼 크면 0.000001에 훨씬 못 미친다.
        let divisor = 10_i128.checked_pow(shift.unsigned_abs());
        let Some(doubled_divisor) = divisor.and_then(|divisor| divisor.checked_mul(2)) else {
            return Some(0);
        };
        // 두 배로 키운 뒤 1을 더해, 버린 자릿수가 있으면 정확한 중간으로 보지 않는다.
        round_div(value * 2 + i128::from(has_lost_digits), doubled_divisor).ok()?
    } else {
        i64::try_from(value).ok()?
    };
    Some(if is_negative { -rounded } else { rounded })
}

/// 사람이 읽는 십진수로 적는다. 정수는 소수점 없이, 소수는 뒤의 0을 빼고 적는다.
pub fn write_decimal(output: &mut Vec<u8>, value: i64) {
    let magnitude = value.unsigned_abs();
    if value < 0 {
        output.push(b'-');
    }
    write_unsigned(output, magnitude / SCALE as u64);
    let mut fraction = magnitude % SCALE as u64;
    if fraction == 0 {
        return;
    }
    let mut digits = [0; FRACTION_DIGITS];
    for digit in digits.iter_mut().rev() {
        *digit = b'0' + (fraction % 10) as u8;
        fraction /= 10;
    }
    let length = FRACTION_DIGITS
        - digits
            .iter()
            .rev()
            .take_while(|digit| **digit == b'0')
            .count();
    output.push(b'.');
    output.extend_from_slice(&digits[..length]);
}

pub fn write_unsigned(output: &mut Vec<u8>, mut value: u64) {
    let mut digits = [0; 20];
    let mut start = digits.len();
    loop {
        start -= 1;
        digits[start] = b'0' + (value % 10) as u8;
        value /= 10;
        if value == 0 {
            break;
        }
    }
    output.extend_from_slice(&digits[start..]);
}

pub fn format_decimal(value: i64) -> String {
    let mut output = Vec::new();
    write_decimal(&mut output, value);
    String::from_utf8(output).expect("십진수는 ASCII다")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn halves_round_to_even() {
        for (numerator, expected) in [(25, 2), (35, 4), (-25, -2), (-35, -4), (26, 3), (24, 2)] {
            assert_eq!(round_div(numerator, 10), Ok(expected), "{numerator}");
            assert_eq!(round_div(-numerator, -10), Ok(expected), "{numerator}");
        }
        // V06: 0.000001 × 0.5 = 0, 0.000003 × 0.5 = 0.000002
        assert_eq!(multiply(1, 500_000), Ok(0));
        assert_eq!(multiply(3, 500_000), Ok(2));
        // 1 / 128 = 0.0078125, 3 / 128 = 0.0234375
        assert_eq!(divide(SCALE, 128 * SCALE), Ok(7_812));
        assert_eq!(divide(3 * SCALE, 128 * SCALE), Ok(23_438));
    }

    #[test]
    fn narrow_and_wide_paths_agree() {
        let values = [
            0,
            1,
            -1,
            2,
            -3,
            999_999,
            1_000_001,
            -SCALE,
            71_000 * SCALE,
            -9_223_372 * SCALE,
            i64::MAX,
            i64::MIN,
            i64::MAX / SCALE,
            i64::MIN / SCALE,
        ];
        for a in values {
            for b in values {
                let product = round_wide(i128::from(a) * i128::from(b), i128::from(SCALE));
                assert_eq!(multiply(a, b), product, "{a} * {b}");
                if b == 0 {
                    assert_eq!(divide(a, b), Err(MathError::DivideByZero));
                    continue;
                }
                let quotient = round_wide(i128::from(a) * i128::from(SCALE), i128::from(b));
                assert_eq!(divide(a, b), quotient, "{a} / {b}");
                let plain = round_wide(i128::from(a), i128::from(b));
                assert_eq!(round_div(i128::from(a), i128::from(b)), plain, "{a} / {b}");
            }
        }
    }

    #[test]
    fn overflow_and_zero_are_errors() {
        assert_eq!(add(i64::MAX, 1), Err(MathError::OutOfRange));
        assert_eq!(subtract(i64::MIN, 1), Err(MathError::OutOfRange));
        assert_eq!(negate(i64::MIN), Err(MathError::OutOfRange));
        assert_eq!(multiply(i64::MAX, 2 * SCALE), Err(MathError::OutOfRange));
        assert_eq!(divide(SCALE, 0), Err(MathError::DivideByZero));
        assert_eq!(round_div(1, 0), Err(MathError::DivideByZero));
    }

    #[test]
    fn deviation_matches_the_golden_values() {
        let deviation = |values: &[i64]| {
            let values = values.iter().map(|value| i128::from(value * SCALE));
            let sum = values.clone().sum();
            let squares = values.clone().map(|value| value * value).sum();
            standard_deviation(values.count() as i64, sum, squares)
        };
        assert_eq!(deviation(&[100, 102, 101]), Ok(816_497));
        assert_eq!(deviation(&[100, 100, 100]), Ok(0));
        assert_eq!(deviation(&[1, 3]), Ok(SCALE));
        // 가장 큰 가격 둘이면 제곱합이 넘친다. 음수나 0으로 숨기지 않는다.
        assert_eq!(
            standard_deviation(65_535, i128::MAX / 2, i128::MAX / 2),
            Err(MathError::OutOfRange)
        );
    }

    #[test]
    fn decimals_are_exact() {
        assert_eq!(parse_decimal(b"0"), Ok(0));
        assert_eq!(parse_decimal(b"70100"), Ok(70_100 * SCALE));
        assert_eq!(parse_decimal(b"0.000001"), Ok(1));
        assert_eq!(parse_decimal(b"1.5"), Ok(1_500_000));
        assert_eq!(parse_decimal(b"9223372036854.775807"), Ok(i64::MAX));
        assert_eq!(
            parse_decimal(b"9223372036854.775808"),
            Err(DecimalError::OutOfRange)
        );
        assert_eq!(parse_decimal(b"1.0000001"), Err(DecimalError::TooPrecise));
        for text in ["", ".5", "1.", "-1", "1e3", "1,000", " 1", "1 ", "1.2.3"] {
            assert_eq!(
                parse_decimal(text.as_bytes()),
                Err(DecimalError::Malformed),
                "{text}"
            );
        }
    }

    #[test]
    fn json_numbers_keep_six_digits() {
        for (text, expected) in [
            ("0", Some(0)),
            ("-0", Some(0)),
            ("71000", Some(71_000 * SCALE)),
            ("-1.5", Some(-1_500_000)),
            ("0.30000000000000004", Some(300_000)),
            ("0.0000005", Some(0)),
            ("0.0000015", Some(2)),
            ("1e3", Some(1_000 * SCALE)),
            ("1.5E+2", Some(150 * SCALE)),
            ("1e-7", Some(0)),
            ("25e-7", Some(2)),
            ("1e-300", Some(0)),
            ("0e999999999", Some(0)),
            ("1e21", None),
            ("9223372036854.775807", Some(i64::MAX)),
            ("9223372036855", None),
        ] {
            assert_eq!(parse_json_number(text), expected, "{text}");
        }
        let long = format!("1{}", "0".repeat(60));
        assert_eq!(parse_json_number(&long), None);
        let long = format!("0.5{}1", "0".repeat(60));
        assert_eq!(parse_json_number(&long), Some(500_000));
    }

    #[test]
    fn written_decimals_have_no_trailing_zeros() {
        for (value, expected) in [
            (0, "0"),
            (103 * SCALE, "103"),
            (102_666_667, "102.666667"),
            (-4_854_369, "-4.854369"),
            (1_500_000, "1.5"),
            (1, "0.000001"),
            (i64::MIN, "-9223372036854.775808"),
        ] {
            assert_eq!(format_decimal(value), expected);
        }
    }
}
