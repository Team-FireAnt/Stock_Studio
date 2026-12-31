//! 브라우저가 부르는 함수들이다. `browser/alchemy.js`만 이것을 부른다.
//!
//! WebAssembly는 숫자만 주고받을 수 있다. 부르는 쪽이 `reserve`로 자리를 받아 글자(UTF-8)를 써 넣고 길이를 넘기면,
//! 답은 `answer`가 가리키는 네 숫자(JSON의 자리와 길이, 선의 값의 자리와 개수)에 있다. 다음에 부를 때까지만 읽을 수 있다.

use std::cell::RefCell;

use crate::browser::{self, Answer, Sessions};

/// 한 번 크게 쓴 자리를 계속 붙들고 있지 않는다. 틱마다 주고받는 것은 이보다 훨씬 작다.
const KEPT_BYTES: usize = 1 << 20;

#[derive(Default)]
struct Desk {
    input: Vec<u8>,
    answer: Answer,
    place: [u32; 4],
    sessions: Sessions,
}

thread_local! {
    static DESK: RefCell<Desk> = RefCell::default();
}

impl Desk {
    fn input(&self, length: u32) -> String {
        let length = (length as usize).min(self.input.len());
        String::from_utf8_lossy(&self.input[..length]).into_owned()
    }

    fn reply(&mut self, answer: Answer) {
        self.answer = answer;
        self.place = [
            self.answer.json.as_ptr() as u32,
            self.answer.json.len() as u32,
            self.answer.values.as_ptr() as u32,
            self.answer.values.len() as u32,
        ];
        if self.input.capacity() > KEPT_BYTES {
            self.input = Vec::new();
        }
    }
}

fn answer_with(length: u32, make: impl FnOnce(&mut Sessions, &str) -> Answer) {
    DESK.with_borrow_mut(|desk| {
        let input = desk.input(length);
        let answer = make(&mut desk.sessions, &input);
        desk.reply(answer);
    });
}

fn plain(json: String) -> Answer {
    Answer {
        json,
        values: Vec::new(),
    }
}

/// 글자를 써 넣을 자리. `length`바이트를 쓸 수 있다.
#[no_mangle]
pub extern "C" fn reserve(length: u32) -> *mut u8 {
    DESK.with_borrow_mut(|desk| {
        desk.input.resize(length as usize, 0);
        desk.input.as_mut_ptr()
    })
}

/// 답의 자리를 적어 둔 네 숫자의 자리.
#[no_mangle]
pub extern "C" fn answer() -> *const u32 {
    DESK.with_borrow(|desk| desk.place.as_ptr())
}

#[no_mangle]
pub extern "C" fn check(length: u32) {
    answer_with(length, |_, source| plain(browser::check(source)));
}

#[no_mangle]
pub extern "C" fn run(length: u32) {
    answer_with(length, |_, request| plain(browser::run(request)));
}

#[no_mangle]
pub extern "C" fn evaluate(length: u32) {
    answer_with(length, |_, request| browser::evaluate(request));
}

/// 이어받는 계산의 번호를 돌려준다. 시작하지 못했으면 0이다.
#[no_mangle]
pub extern "C" fn open(length: u32) -> u32 {
    let mut session = 0;
    answer_with(length, |sessions, request| {
        let (opened, answer) = sessions.open(request);
        session = opened;
        answer
    });
    session
}

#[no_mangle]
pub extern "C" fn push(session: u32, length: u32) {
    answer_with(length, |sessions, bars| sessions.push(session, bars));
}

#[no_mangle]
pub extern "C" fn peek(session: u32, length: u32) {
    answer_with(length, |sessions, bars| sessions.peek(session, bars));
}

#[no_mangle]
pub extern "C" fn close(session: u32) {
    DESK.with_borrow_mut(|desk| desk.sessions.close(session));
}
