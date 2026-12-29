pub mod account;
pub mod bars;
pub mod browser;
pub mod compiler;
pub mod engine;
pub mod event;
// 브라우저에서는 그래프 서버에 바로 연결할 수 없다.
#[cfg(not(target_arch = "wasm32"))]
pub mod graph;
pub mod halts;
pub mod module;
pub mod replay;
pub mod report;
#[cfg(target_arch = "wasm32")]
mod wasm;
