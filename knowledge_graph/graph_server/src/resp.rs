//! Redis와 주고받는 글자 모양(RESP2)을 읽고 쓴다.
//!
//! 질문은 `*개수` 다음에 `$길이`와 글자가 번갈아 온다. 줄은 `\r\n`으로 끝난다.

use std::io::{self, BufRead, Read, Write};

// ---------------------------------------------------------------------------
// 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
// ---------------------------------------------------------------------------

#[derive(Debug, PartialEq, Eq)]
pub enum Reply {
    Ok,
    Pong,
    /// `None`은 모름, 빈 목록은 없음이다.
    List(Option<Vec<String>>),
    Text(String),
    Error(String),
}

#[derive(Debug)]
pub enum ReadError {
    Io(io::Error),
    /// 어디까지가 한 질문인지 알 수 없어서 연결을 끊어야 한다.
    Protocol(String),
}

impl From<io::Error> for ReadError {
    fn from(error: io::Error) -> Self {
        Self::Io(error)
    }
}

/// 질문 하나를 단어로 나눠 돌려준다. 상대가 연결을 끊었으면 `None`이다.
pub fn read_command(reader: &mut impl BufRead) -> Result<Option<Vec<String>>, ReadError> {
    if reader.fill_buf()?.is_empty() {
        return Ok(None);
    }
    let count = read_size(reader, '*', MAX_WORDS)?;
    let words = (0..count).map(|_| read_word(reader));
    words.collect::<Result<_, _>>().map(Some)
}

pub fn write_reply(writer: &mut impl Write, reply: &Reply) -> io::Result<()> {
    match reply {
        Reply::Ok => write!(writer, "+OK\r\n"),
        Reply::Pong => write!(writer, "+PONG\r\n"),
        Reply::Error(message) => write!(writer, "-ERR {message}\r\n"),
        Reply::Text(text) => write_text(writer, text),
        Reply::List(None) => write!(writer, "*-1\r\n"),
        Reply::List(Some(items)) => {
            write!(writer, "*{}\r\n", items.len())?;
            for item in items {
                write_text(writer, item)?;
            }
            Ok(())
        }
    }
}

// ---------------------------------------------------------------------------
// 도우미: 이 파일 안에서만 쓴다.
// ---------------------------------------------------------------------------

/// 우리 질문은 길어야 단어 4개다. 잘못된 길이를 믿고 메모리를 잡지 않게 막는다.
const MAX_WORDS: usize = 32;
const MAX_WORD_BYTES: usize = 4096;
const MAX_SIZE_LINE_BYTES: u64 = 32;

/// 길이는 글자 수가 아니라 바이트 수다. 한글은 한 글자가 3바이트다.
fn write_text(writer: &mut impl Write, text: &str) -> io::Result<()> {
    write!(writer, "${}\r\n{text}\r\n", text.len())
}

fn read_size(reader: &mut impl BufRead, mark: char, limit: usize) -> Result<usize, ReadError> {
    let mut line = Vec::new();
    reader
        .by_ref()
        .take(MAX_SIZE_LINE_BYTES)
        .read_until(b'\n', &mut line)?;
    let line = String::from_utf8_lossy(&line);
    line.strip_suffix("\r\n")
        .and_then(|text| text.strip_prefix(mark))
        .and_then(|text| text.parse().ok())
        .filter(|&size| size <= limit)
        .ok_or_else(|| ReadError::Protocol(format!("Protocol error: expected {mark}size")))
}

fn read_word(reader: &mut impl BufRead) -> Result<String, ReadError> {
    let size = read_size(reader, '$', MAX_WORD_BYTES)?;
    let mut bytes = vec![0; size + 2];
    reader.read_exact(&mut bytes)?;
    if !bytes.ends_with(b"\r\n") {
        let message = "Protocol error: expected a line end after the word";
        return Err(ReadError::Protocol(message.into()));
    }
    bytes.truncate(size);
    Ok(String::from_utf8_lossy(&bytes).into_owned())
}
