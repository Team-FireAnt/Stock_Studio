//! 시각은 어디서나 Unix 초다. 한국 시각의 날짜로 나누는 일과 RFC 3339 글자로 바꾸는 일만 여기서 한다.

pub const KST_OFFSET_SECONDS: i64 = 9 * 60 * 60;
pub const DAY_SECONDS: i64 = 24 * 60 * 60;
/// 0001-01-01부터 9999-12-31까지. 밀리초를 잘못 넣으면 이 밖으로 나간다.
const EARLIEST: i64 = -62_135_596_800 + DAY_SECONDS;
const LATEST: i64 = 253_402_300_799 - DAY_SECONDS;

/// 글자로 적을 수 있는 시각인지 본다.
pub fn is_valid(seconds: i64) -> bool {
    (EARLIEST..=LATEST).contains(&seconds)
}

/// 1970년부터 센 한국 날짜.
#[inline]
pub fn kst_day(seconds: i64) -> i64 {
    (seconds + KST_OFFSET_SECONDS).div_euclid(DAY_SECONDS)
}

/// 한국 시각으로 그날 0시부터 지난 초.
#[inline]
pub fn kst_second_of_day(seconds: i64) -> i64 {
    (seconds + KST_OFFSET_SECONDS).rem_euclid(DAY_SECONDS)
}

/// 한국 날짜 `day`의 0시.
pub fn kst_midnight(day: i64) -> i64 {
    day * DAY_SECONDS - KST_OFFSET_SECONDS
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Date {
    pub year: i64,
    pub month: i64,
    pub day: i64,
}

/// 1970년부터 센 날수를 날짜로 바꾼다(그레고리력).
pub fn to_date(days: i64) -> Date {
    // 3월 1일에 시작하는 400년 주기로 센다. 윤일이 주기의 끝에 와서 셈이 간단해진다.
    let shifted = days + 719_468;
    let era = shifted.div_euclid(146_097);
    let day_of_era = shifted.rem_euclid(146_097);
    let year_of_era =
        (day_of_era - day_of_era / 1_460 + day_of_era / 36_524 - day_of_era / 146_096) / 365;
    let day_of_year = day_of_era - (365 * year_of_era + year_of_era / 4 - year_of_era / 100);
    let shifted_month = (5 * day_of_year + 2) / 153;
    let month = if shifted_month < 10 {
        shifted_month + 3
    } else {
        shifted_month - 9
    };
    Date {
        year: year_of_era + era * 400 + i64::from(month <= 2),
        month,
        day: day_of_year - (153 * shifted_month + 2) / 5 + 1,
    }
}

/// 날짜를 1970년부터 센 날수로 바꾼다.
pub fn to_days(date: Date) -> i64 {
    let year = date.year - i64::from(date.month <= 2);
    let era = year.div_euclid(400);
    let year_of_era = year.rem_euclid(400);
    let shifted_month = if date.month > 2 {
        date.month - 3
    } else {
        date.month + 9
    };
    let day_of_year = (153 * shifted_month + 2) / 5 + date.day - 1;
    let day_of_era = year_of_era * 365 + year_of_era / 4 - year_of_era / 100 + day_of_year;
    era * 146_097 + day_of_era - 719_468
}

const TEXT_LENGTH: usize = 25;

/// 시각을 `2026-12-24T09:01:00+09:00`으로 적는다. 봉은 같은 날이 이어지므로 날짜는 바뀔 때만 다시 만든다.
#[derive(Debug, Clone)]
pub struct TimeText {
    day: Option<i64>,
    text: [u8; TEXT_LENGTH],
}

impl Default for TimeText {
    fn default() -> Self {
        Self {
            day: None,
            text: *b"0000-00-00T00:00:00+09:00",
        }
    }
}

impl TimeText {
    /// `seconds`는 `is_valid`를 지난 시각이어야 한다.
    pub fn format(&mut self, seconds: i64) -> &str {
        let day = kst_day(seconds);
        if self.day != Some(day) {
            let date = to_date(day);
            write_digits(&mut self.text[0..4], date.year);
            write_digits(&mut self.text[5..7], date.month);
            write_digits(&mut self.text[8..10], date.day);
            self.day = Some(day);
        }
        let second = kst_second_of_day(seconds);
        write_digits(&mut self.text[11..13], second / 3_600);
        write_digits(&mut self.text[14..16], second / 60 % 60);
        write_digits(&mut self.text[17..19], second % 60);
        std::str::from_utf8(&self.text).unwrap_or_default()
    }
}

pub fn format_kst(seconds: i64) -> String {
    TimeText::default().format(seconds).to_string()
}

fn write_digits(place: &mut [u8], mut value: i64) {
    for digit in place.iter_mut().rev() {
        *digit = b'0' + value.rem_euclid(10) as u8;
        value /= 10;
    }
}

/// 시간대가 있는 RFC 3339 시각을 Unix 초로 바꾼다. 소수 초는 버린다.
pub fn parse_rfc3339(text: &str) -> Option<i64> {
    let bytes = text.as_bytes();
    if bytes.len() < 20 || !text.is_ascii() {
        return None;
    }
    let is_separated = bytes[4] == b'-'
        && bytes[7] == b'-'
        && matches!(bytes[10], b'T' | b't' | b' ')
        && bytes[13] == b':'
        && bytes[16] == b':';
    if !is_separated {
        return None;
    }
    let date = Date {
        year: read_digits(&bytes[0..4])?,
        month: read_digits(&bytes[5..7])?,
        day: read_digits(&bytes[8..10])?,
    };
    let hour = read_digits(&bytes[11..13])?;
    let minute = read_digits(&bytes[14..16])?;
    let second = read_digits(&bytes[17..19])?;
    let is_in_range = date.year > 0
        && (1..=12).contains(&date.month)
        && (1..=31).contains(&date.day)
        && to_date(to_days(date)) == date
        && hour < 24
        && minute < 60
        && second < 60;
    if !is_in_range {
        return None;
    }
    let mut rest = &bytes[19..];
    if let Some(fraction) = rest.strip_prefix(b".") {
        let length = fraction
            .iter()
            .take_while(|byte| byte.is_ascii_digit())
            .count();
        if length == 0 {
            return None;
        }
        rest = &fraction[length..];
    }
    let local = to_days(date) * DAY_SECONDS + hour * 3_600 + minute * 60 + second;
    Some(local - read_offset(rest)?)
}

fn read_offset(text: &[u8]) -> Option<i64> {
    match text {
        [b'Z' | b'z'] => Some(0),
        [sign @ (b'+' | b'-'), hour @ .., b':', _, _] if hour.len() == 2 => {
            let hour = read_digits(hour)?;
            let minute = read_digits(&text[4..])?;
            if hour > 23 || minute > 59 {
                return None;
            }
            let seconds = hour * 3_600 + minute * 60;
            Some(if *sign == b'-' { -seconds } else { seconds })
        }
        _ => None,
    }
}

fn read_digits(text: &[u8]) -> Option<i64> {
    text.iter().try_fold(0, |value, byte| {
        byte.is_ascii_digit()
            .then(|| value * 10 + i64::from(byte - b'0'))
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dates_survive_a_round_trip() {
        for days in (-719_000..2_900_000).step_by(97) {
            assert_eq!(to_days(to_date(days)), days);
        }
        let leap = Date {
            year: 2024,
            month: 2,
            day: 29,
        };
        assert_eq!(to_date(to_days(leap)), leap);
    }

    #[test]
    fn seoul_time_is_written_and_read_back() {
        assert_eq!(format_kst(60), "1970-01-01T09:01:00+09:00");
        assert_eq!(format_kst(-3_540), "1970-01-01T08:01:00+09:00");
        assert_eq!(
            parse_rfc3339("2026-12-24T09:01:00+09:00"),
            Some(1_798_070_460)
        );
        assert_eq!(format_kst(1_798_070_460), "2026-12-24T09:01:00+09:00");
        assert_eq!(parse_rfc3339("2026-12-24T00:01:00Z"), Some(1_798_070_460));
        assert_eq!(
            parse_rfc3339("2026-12-24T00:01:00.999Z"),
            Some(1_798_070_460)
        );
        assert_eq!(
            parse_rfc3339("2026-12-23T19:31:00-04:30"),
            Some(1_798_070_460)
        );
    }

    #[test]
    fn broken_times_are_rejected() {
        for text in [
            "",
            "2026-12-24",
            "2026-12-24T09:01:00",
            "2026-02-30T09:01:00Z",
            "2026-13-01T09:01:00Z",
            "2026-12-24T24:00:00Z",
            "2026-12-24T09:01:00.Z",
            "2026-12-24T09:01:00+9:00",
            "2026/12/24T09:01:00Z",
            "2026-12-24T09:01:00+09:00x",
            "2026-12-24T09:01:00한",
        ] {
            assert_eq!(parse_rfc3339(text), None, "{text}");
        }
    }

    #[test]
    fn milliseconds_are_not_seconds() {
        assert!(is_valid(1_798_070_460));
        assert!(!is_valid(1_798_070_460_000));
        assert!(!is_valid(i64::MAX));
        assert!(!is_valid(i64::MIN));
    }
}
