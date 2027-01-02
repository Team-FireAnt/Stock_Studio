//! Alchemy 실행 계획을 봉에 돌린다. 규칙은 `turn`에 하나만 두고, 파일과 표준입력과 브라우저가 `runner`로 함께 쓴다.

pub mod account;
pub mod assemble;
pub mod bar;
pub mod browser;
pub mod calculator;
pub mod events;
pub mod halts;
pub mod indicators;
pub mod orders;
pub mod outcomes;
pub mod plan;
pub mod report;
pub mod runner;
pub mod turn;
#[cfg(target_arch = "wasm32")]
mod wasm;
