//! 화면, 서버와 주고받는 JSON을 읽고 쓴다.
//!
//! 수를 부동소수점으로 바꾸지 않고 글자 그대로 들고 있다가, 쓰는 곳에서 백만 배 정수로 바꾼다.

use std::borrow::Cow;
use std::io;

use crate::fixed::{parse_json_number, write_decimal, write_unsigned};

/// 우리가 받는 모양은 다섯 겹을 넘지 않는다. 깊은 입력으로 스택을 넘치게 할 수 없다.
const MAX_DEPTH: usize = 32;

#[derive(Debug, Clone, PartialEq)]
pub enum Json<'a> {
    Null,
    Bool(bool),
    /// 수의 글자 그대로.
    Number(&'a str),
    String(Cow<'a, str>),
    Array(Vec<Json<'a>>),
    Object(Vec<(Cow<'a, str>, Json<'a>)>),
}

impl<'a> Json<'a> {
    pub fn parse(text: &'a str) -> Result<Self, String> {
        let mut parser = Parser { text, position: 0 };
        let value = parser.value(0)?;
        parser.skip_spaces();
        if parser.position < text.len() {
            return Err(parser.error("JSON 뒤에 다른 글자가 있습니다."));
        }
        Ok(value)
    }

    /// 객체의 칸. 없거나 객체가 아니면 `None`이다. 같은 이름이 여러 번이면 마지막 것이다.
    pub fn get(&self, name: &str) -> Option<&Json<'a>> {
        match self {
            Self::Object(fields) => fields
                .iter()
                .rev()
                .find(|(key, _)| key == name)
                .map(|(_, value)| value),
            _ => None,
        }
    }

    /// 칸이 없거나 `null`이면 `None`이다.
    pub fn get_known(&self, name: &str) -> Option<&Json<'a>> {
        self.get(name).filter(|value| !matches!(value, Self::Null))
    }

    pub fn as_str(&self) -> Option<&str> {
        match self {
            Self::String(text) => Some(text),
            _ => None,
        }
    }

    pub fn as_bool(&self) -> Option<bool> {
        match self {
            Self::Bool(value) => Some(*value),
            _ => None,
        }
    }

    pub fn as_array(&self) -> Option<&[Json<'a>]> {
        match self {
            Self::Array(items) => Some(items),
            _ => None,
        }
    }

    /// 백만 배 한 정수. 범위를 넘으면 `None`이다.
    pub fn as_scaled(&self) -> Option<i64> {
        match self {
            Self::Number(text) => parse_json_number(text),
            _ => None,
        }
    }

    /// 소수부가 없는 정수. `1798592400.0`도 받는다.
    pub fn as_integer(&self) -> Option<i64> {
        let Self::Number(text) = self else {
            return None;
        };
        if let Ok(value) = text.parse() {
            return Some(value);
        }
        let scaled = parse_json_number(text)?;
        (scaled % crate::fixed::SCALE == 0).then_some(scaled / crate::fixed::SCALE)
    }
}

struct Parser<'a> {
    text: &'a str,
    position: usize,
}

impl<'a> Parser<'a> {
    fn value(&mut self, depth: usize) -> Result<Json<'a>, String> {
        if depth > MAX_DEPTH {
            return Err(self.error("JSON이 너무 깊습니다."));
        }
        self.skip_spaces();
        match self.peek() {
            Some(b'{') => self.object(depth),
            Some(b'[') => self.array(depth),
            Some(b'"') => Ok(Json::String(self.string()?)),
            Some(b'-' | b'0'..=b'9') => self.number(),
            Some(b't') => self.word("true", Json::Bool(true)),
            Some(b'f') => self.word("false", Json::Bool(false)),
            Some(b'n') => self.word("null", Json::Null),
            _ => Err(self.error("JSON 값이 필요합니다.")),
        }
    }

    fn object(&mut self, depth: usize) -> Result<Json<'a>, String> {
        self.position += 1;
        let mut fields = Vec::new();
        self.skip_spaces();
        if self.accept(b'}') {
            return Ok(Json::Object(fields));
        }
        loop {
            self.skip_spaces();
            if self.peek() != Some(b'"') {
                return Err(self.error("객체의 이름은 큰따옴표로 적어야 합니다."));
            }
            let name = self.string()?;
            self.skip_spaces();
            if !self.accept(b':') {
                return Err(self.error("이름 뒤에 :가 필요합니다."));
            }
            fields.push((name, self.value(depth + 1)?));
            self.skip_spaces();
            if self.accept(b'}') {
                return Ok(Json::Object(fields));
            }
            if !self.accept(b',') {
                return Err(self.error("객체에 , 또는 }가 필요합니다."));
            }
        }
    }

    fn array(&mut self, depth: usize) -> Result<Json<'a>, String> {
        self.position += 1;
        let mut items = Vec::new();
        self.skip_spaces();
        if self.accept(b']') {
            return Ok(Json::Array(items));
        }
        loop {
            items.push(self.value(depth + 1)?);
            self.skip_spaces();
            if self.accept(b']') {
                return Ok(Json::Array(items));
            }
            if !self.accept(b',') {
                return Err(self.error("배열에 , 또는 ]가 필요합니다."));
            }
        }
    }

    fn number(&mut self) -> Result<Json<'a>, String> {
        let start = self.position;
        self.accept(b'-');
        if !self.accept(b'0') && self.skip_digits() == 0 {
            return Err(self.error("수의 모양이 올바르지 않습니다."));
        }
        if self.accept(b'.') && self.skip_digits() == 0 {
            return Err(self.error("소수점 뒤에 숫자가 필요합니다."));
        }
        if self.accept(b'e') || self.accept(b'E') {
            let _ = self.accept(b'+') || self.accept(b'-');
            if self.skip_digits() == 0 {
                return Err(self.error("지수에 숫자가 필요합니다."));
            }
        }
        Ok(Json::Number(&self.text[start..self.position]))
    }

    fn string(&mut self) -> Result<Cow<'a, str>, String> {
        self.position += 1;
        let start = self.position;
        let mut decoded: Option<String> = None;
        let mut copied = start;
        loop {
            match self.peek() {
                Some(b'"') => {
                    let rest = &self.text[copied..self.position];
                    self.position += 1;
                    return Ok(match decoded {
                        Some(text) => Cow::Owned(text + rest),
                        None => Cow::Borrowed(rest),
                    });
                }
                Some(b'\\') => {
                    let text = decoded.get_or_insert_with(String::new);
                    text.push_str(&self.text[copied..self.position]);
                    self.position += 1;
                    let character = self.escape()?;
                    decoded.get_or_insert_with(String::new).push(character);
                    copied = self.position;
                }
                Some(0..=31) => return Err(self.error("글자 안에 제어 문자가 있습니다.")),
                Some(_) => self.position += 1,
                None => return Err(self.error("닫는 큰따옴표가 필요합니다.")),
            }
        }
    }

    fn escape(&mut self) -> Result<char, String> {
        let kind = self.peek();
        self.position += 1;
        Ok(match kind {
            Some(b'"') => '"',
            Some(b'\\') => '\\',
            Some(b'/') => '/',
            Some(b'b') => '\u{8}',
            Some(b'f') => '\u{c}',
            Some(b'n') => '\n',
            Some(b'r') => '\r',
            Some(b't') => '\t',
            Some(b'u') => return self.unicode_escape(),
            _ => {
                self.position -= 1;
                return Err(self.error("지원하지 않는 이스케이프입니다."));
            }
        })
    }

    fn unicode_escape(&mut self) -> Result<char, String> {
        let first = self.hex()?;
        let code = if (0xD800..0xDC00).contains(&first) {
            // 자바스크립트는 짝이 맞지 않는 대리 코드를 보낼 수 있다. 바꿈 문자로 둔다.
            if self.text[self.position..].starts_with("\\u") {
                self.position += 2;
                let second = self.hex()?;
                if (0xDC00..0xE000).contains(&second) {
                    0x10000 + ((first - 0xD800) << 10) + (second - 0xDC00)
                } else {
                    0xFFFD
                }
            } else {
                0xFFFD
            }
        } else {
            first
        };
        Ok(char::from_u32(code).unwrap_or('\u{FFFD}'))
    }

    fn hex(&mut self) -> Result<u32, String> {
        let end = self.position + 4;
        let digits = self.text.as_bytes().get(self.position..end);
        let code = digits
            .filter(|digits| digits.iter().all(u8::is_ascii_hexdigit))
            .and_then(|digits| std::str::from_utf8(digits).ok())
            .and_then(|digits| u32::from_str_radix(digits, 16).ok());
        let Some(code) = code else {
            return Err(self.error("\\u 뒤에는 16진수 네 자리가 필요합니다."));
        };
        self.position = end;
        Ok(code)
    }

    fn word(&mut self, word: &str, value: Json<'a>) -> Result<Json<'a>, String> {
        if !self.text[self.position..].starts_with(word) {
            return Err(self.error("JSON 값이 필요합니다."));
        }
        self.position += word.len();
        Ok(value)
    }

    fn peek(&self) -> Option<u8> {
        self.text.as_bytes().get(self.position).copied()
    }

    fn accept(&mut self, byte: u8) -> bool {
        let is_next = self.peek() == Some(byte);
        self.position += usize::from(is_next);
        is_next
    }

    fn skip_digits(&mut self) -> usize {
        let start = self.position;
        while matches!(self.peek(), Some(b'0'..=b'9')) {
            self.position += 1;
        }
        self.position - start
    }

    fn skip_spaces(&mut self) {
        while matches!(self.peek(), Some(b' ' | b'\t' | b'\n' | b'\r')) {
            self.position += 1;
        }
    }

    fn error(&self, message: &str) -> String {
        format!("{message} (글자 {}번째)", self.position + 1)
    }
}

/// 쉼표를 스스로 넣으면서 JSON을 적는다. 큰 결과는 받는 곳에 나눠 내보낸다.
pub struct JsonWriter<'w> {
    buffer: Vec<u8>,
    needs_comma: bool,
    sink: Option<&'w mut dyn io::Write>,
    failure: Option<io::Error>,
}

const FLUSH_SIZE: usize = 1 << 16;

impl Default for JsonWriter<'_> {
    fn default() -> Self {
        Self::new()
    }
}

impl<'w> JsonWriter<'w> {
    /// 메모리에 모두 적는다.
    pub fn new() -> Self {
        Self {
            buffer: Vec::new(),
            needs_comma: false,
            sink: None,
            failure: None,
        }
    }

    /// 모이는 대로 `sink`에 내보낸다.
    pub fn with_sink(sink: &'w mut dyn io::Write) -> Self {
        Self {
            sink: Some(sink),
            ..Self::new()
        }
    }

    pub fn begin_object(&mut self) {
        self.open(b'{');
    }

    pub fn end_object(&mut self) {
        self.close(b'}');
    }

    pub fn begin_array(&mut self) {
        self.open(b'[');
    }

    pub fn end_array(&mut self) {
        self.close(b']');
    }

    /// 객체의 이름. `name`은 우리가 정한 영문 이름이라 이스케이프하지 않는다.
    pub fn key(&mut self, name: &str) {
        self.separate();
        self.buffer.push(b'"');
        self.buffer.extend_from_slice(name.as_bytes());
        self.buffer.extend_from_slice(b"\":");
        self.needs_comma = false;
    }

    pub fn null(&mut self) {
        self.raw("null");
    }

    pub fn bool(&mut self, value: bool) {
        self.raw(if value { "true" } else { "false" });
    }

    pub fn integer(&mut self, value: i64) {
        self.separate();
        if value < 0 {
            self.buffer.push(b'-');
        }
        write_unsigned(&mut self.buffer, value.unsigned_abs());
        self.needs_comma = true;
    }

    /// 백만 배 한 정수를 원래 수로 적는다.
    pub fn scaled(&mut self, value: i64) {
        self.separate();
        write_decimal(&mut self.buffer, value);
        self.needs_comma = true;
    }

    pub fn optional_scaled(&mut self, value: Option<i64>) {
        match value {
            Some(value) => self.scaled(value),
            None => self.null(),
        }
    }

    pub fn optional_integer(&mut self, value: Option<i64>) {
        match value {
            Some(value) => self.integer(value),
            None => self.null(),
        }
    }

    pub fn string(&mut self, text: &str) {
        self.separate();
        write_escaped(&mut self.buffer, text);
        self.needs_comma = true;
    }

    pub fn optional_string(&mut self, text: Option<&str>) {
        match text {
            Some(text) => self.string(text),
            None => self.null(),
        }
    }

    /// 이미 JSON인 글자를 그대로 넣는다.
    pub fn raw(&mut self, json: &str) {
        self.separate();
        self.buffer.extend_from_slice(json.as_bytes());
        self.needs_comma = true;
    }

    /// 줄을 끝낸다. 다음 값은 새 JSON으로 시작한다.
    pub fn end_line(&mut self) {
        self.buffer.push(b'\n');
        self.needs_comma = false;
    }

    pub fn into_string(self) -> String {
        String::from_utf8(self.buffer).unwrap_or_default()
    }

    /// 남은 것을 모두 내보낸다. 앞에서 실패했으면 그 이유를 돌려준다.
    pub fn finish(mut self) -> io::Result<()> {
        self.drain();
        if let Some(failure) = self.failure {
            return Err(failure);
        }
        match self.sink {
            Some(sink) => sink.flush(),
            None => Ok(()),
        }
    }

    fn open(&mut self, bracket: u8) {
        self.separate();
        self.buffer.push(bracket);
        self.needs_comma = false;
    }

    fn close(&mut self, bracket: u8) {
        self.buffer.push(bracket);
        self.needs_comma = true;
        if self.buffer.len() > FLUSH_SIZE && self.sink.is_some() {
            self.drain();
        }
    }

    fn separate(&mut self) {
        if self.needs_comma {
            self.buffer.push(b',');
        }
    }

    fn drain(&mut self) {
        let Some(sink) = &mut self.sink else {
            return;
        };
        if self.failure.is_none() {
            self.failure = sink.write_all(&self.buffer).err();
        }
        self.buffer.clear();
    }
}

fn write_escaped(output: &mut Vec<u8>, text: &str) {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    output.push(b'"');
    let bytes = text.as_bytes();
    let mut copied = 0;
    for (index, &byte) in bytes.iter().enumerate() {
        if byte >= 0x20 && byte != b'"' && byte != b'\\' {
            continue;
        }
        output.extend_from_slice(&bytes[copied..index]);
        copied = index + 1;
        match byte {
            b'"' => output.extend_from_slice(b"\\\""),
            b'\\' => output.extend_from_slice(b"\\\\"),
            b'\n' => output.extend_from_slice(b"\\n"),
            b'\r' => output.extend_from_slice(b"\\r"),
            b'\t' => output.extend_from_slice(b"\\t"),
            _ => {
                output.extend_from_slice(b"\\u00");
                output.push(HEX[usize::from(byte >> 4)]);
                output.push(HEX[usize::from(byte & 15)]);
            }
        }
    }
    output.extend_from_slice(&bytes[copied..]);
    output.push(b'"');
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_every_kind_of_value() {
        let text = r#" {"a": [1, -2.5e3, true, false, null], "글": "한\n\"\u00e9\ud83d\ude00", "a": {"b": []}} "#;
        let json = Json::parse(text).unwrap();
        assert_eq!(json.get("글").unwrap().as_str(), Some("한\n\"é😀"));
        // 같은 이름은 마지막 것을 쓴다.
        assert_eq!(json.get("a").unwrap().get("b"), Some(&Json::Array(vec![])));
        assert_eq!(json.get("c"), None);
        let items = Json::parse("[1, -2.5e3, 9007199254740993, 1.5, 2.0, null]").unwrap();
        let items = items.as_array().unwrap();
        assert_eq!(items[0].as_scaled(), Some(1_000_000));
        assert_eq!(items[1].as_scaled(), Some(-2_500_000_000));
        assert_eq!(items[2].as_integer(), Some(9_007_199_254_740_993));
        assert_eq!(items[3].as_integer(), None);
        assert_eq!(items[4].as_integer(), Some(2));
        assert_eq!(items[5].as_scaled(), None);
    }

    #[test]
    fn broken_json_is_an_error_not_a_crash() {
        for text in [
            "",
            "{",
            "[1,]",
            "{\"a\":}",
            "{a:1}",
            "[1 2]",
            "01",
            "1.",
            ".5",
            "+1",
            "1e",
            "\"abc",
            "\"\\x\"",
            "\"\\u12\"",
            "\"\\u12한\"",
            "\"\u{1}\"",
            "nul",
            "true false",
            "{\"a\":1,}",
            "\\",
        ] {
            assert!(Json::parse(text).is_err(), "{text}");
        }
        assert!(Json::parse(&"[".repeat(100_000)).is_err());
        // 짝이 맞지 않는 대리 코드도 멈추지 않는다.
        assert_eq!(
            Json::parse(r#""\ud800x""#).unwrap().as_str(),
            Some("\u{FFFD}x")
        );
    }

    #[test]
    fn writer_places_commas_and_escapes() {
        let mut writer = JsonWriter::new();
        writer.begin_object();
        writer.key("items");
        writer.begin_array();
        writer.scaled(1_500_000);
        writer.integer(-3);
        writer.null();
        writer.begin_object();
        writer.end_object();
        writer.end_array();
        writer.key("text");
        writer.string("탭\t\"따옴표\"\\\u{1}");
        writer.end_object();
        let text = writer.into_string();
        assert_eq!(
            text,
            "{\"items\":[1.5,-3,null,{}],\"text\":\"탭\\t\\\"따옴표\\\"\\\\\\u0001\"}"
        );
        let json = Json::parse(&text).unwrap();
        assert_eq!(
            json.get("text").unwrap().as_str(),
            Some("탭\t\"따옴표\"\\\u{1}")
        );
    }

    #[test]
    fn large_output_goes_to_the_sink_in_pieces() {
        let mut output = Vec::new();
        let mut writer = JsonWriter::with_sink(&mut output);
        writer.begin_array();
        for number in 0..50_000 {
            writer.begin_object();
            writer.key("n");
            writer.integer(number);
            writer.end_object();
        }
        writer.end_array();
        writer.finish().unwrap();
        let text = String::from_utf8(output).unwrap();
        assert_eq!(
            Json::parse(&text).unwrap().as_array().unwrap().len(),
            50_000
        );
    }
}
