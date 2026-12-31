//! 주고받는 글자가 Redis의 모양과 똑같은지 본다.

use graph_server::resp::{read_command, write_reply, ReadError, Reply};

fn write(reply: Reply) -> String {
    let mut bytes = Vec::new();
    write_reply(&mut bytes, &reply).unwrap();
    String::from_utf8(bytes).unwrap()
}

#[test]
fn question_is_split_into_words() {
    let mut text = &b"*3\r\n$9\r\nSUPPLIERS\r\n$6\r\n000660\r\n$10\r\n1768402800\r\n"[..];
    let words = read_command(&mut text).unwrap().unwrap();
    assert_eq!(words, ["SUPPLIERS", "000660", "1768402800"]);
    assert!(read_command(&mut text).unwrap().is_none());
}

#[test]
fn unknown_and_none_look_different() {
    assert_eq!(write(Reply::List(None)), "*-1\r\n");
    assert_eq!(write(Reply::List(Some(vec![]))), "*0\r\n");
    let one = Reply::List(Some(vec!["042700".into()]));
    assert_eq!(write(one), "*1\r\n$6\r\n042700\r\n");
}

#[test]
fn length_is_counted_in_bytes() {
    let korean = Reply::List(Some(vec!["근거".into()]));
    assert_eq!(write(korean), "*1\r\n$6\r\n근거\r\n");
}

#[test]
fn broken_question_is_a_protocol_error() {
    let broken = [
        "SUPPLIERS\r\n",
        "*-1\r\n",
        "*999999999\r\n",
        "*1\r\n$999999999\r\n",
        "*1\r\n:5\r\n",
        "*1\r\n$2\r\nPING\r\n",
    ];
    for text in broken {
        let error = read_command(&mut text.as_bytes()).unwrap_err();
        assert!(matches!(error, ReadError::Protocol(_)), "{text:?}");
    }
}

#[test]
fn question_cut_in_the_middle_is_not_answered() {
    let error = read_command(&mut &b"*1\r\n$4\r\nPI"[..]).unwrap_err();
    assert!(matches!(error, ReadError::Io(_)));
}
