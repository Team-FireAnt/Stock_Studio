//! 컴파일러와 VM이 함께 쓰는 것만 둔다. 실행 계획(`Module`), 저장 형식, 필드 사전, 고정소수점 계산, JSON과 시각이다.
//!
//! 컴파일러와 VM은 서로의 안쪽을 보지 않고 이 크레이트로만 만난다. 여기를 바꾸면 양쪽을 모두 시험한다.

pub mod field;
pub mod fixed;
pub mod json;
pub mod limits;
mod plan;
mod text;
pub mod time;

pub use field::Field;
pub use plan::{
    BinaryOp, Class, Kind, Label, Limit, Module, Node, Order, Output, Quantity, Side, Start,
    StrategyKind, Unit, WindowOp,
};
pub use text::is_stock_code;
