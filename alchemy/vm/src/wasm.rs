//! 자바스크립트가 부르는 함수. 웹어셈블리는 숫자만 주고받을 수 있어서, 글자는 메모리에 적고 자리를 알려 준다.
//! `alchemy/browser/alchemy.js`가 이 약속을 감추므로 다른 곳에서 바로 부르지 않는다.

use crate::browser;

/// 글자를 적을 자리를 만든다. 자바스크립트가 `length` 바이트를 모두 채운 뒤 `check`나 `run`에 넘긴다.
#[no_mangle]
pub extern "C" fn allocate(length: usize) -> *mut u8 {
    Box::into_raw(vec![0_u8; length].into_boxed_slice()).cast()
}

/// # Safety
/// `input`과 `length`는 `allocate`로 만든 자리 그대로여야 하고, 한 번만 넘길 수 있다.
#[no_mangle]
pub unsafe extern "C" fn check(input: *mut u8, length: usize) -> u64 {
    give(browser::check(&take(input, length)))
}

/// # Safety
/// `check`와 같다.
#[no_mangle]
pub unsafe extern "C" fn run(input: *mut u8, length: usize) -> u64 {
    give(browser::run(&take(input, length)))
}

unsafe fn take(input: *mut u8, length: usize) -> String {
    let bytes = Box::from_raw(std::ptr::slice_from_raw_parts_mut(input, length));
    String::from_utf8_lossy(&bytes).into_owned()
}

/// 앞 32비트는 답이 있는 자리, 뒤 32비트는 길이다. 부를 때마다 새로 켜므로 답은 지우지 않는다.
fn give(text: String) -> u64 {
    let bytes = Box::leak(text.into_bytes().into_boxed_slice());
    (bytes.as_ptr() as u64) << 32 | bytes.len() as u64
}
