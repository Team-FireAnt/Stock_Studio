//! 봉이나 체결 하나를 처리하며 생긴 일이다. 결과를 적는 곳(`report`, `browser`, `text`)이 이것을 읽는다.

use std::mem::{size_of, size_of_val};

use crate::orders::{Condition, Order, Unfilled};

#[derive(Debug, Clone)]
pub enum Event {
    /// `output`은 모듈의 몇 번째 출력인지다. 이름과 색은 모듈에서 찾는다.
    Signal {
        output: usize,
    },
    Plot {
        output: usize,
        value: Option<i64>,
    },
    /// 가격을 적지 않은 표식은 `price`도 `None`이다.
    Marker {
        output: usize,
        price: Option<i64>,
    },
    Hline {
        output: usize,
        value: Option<i64>,
    },
    /// 주문을 내기로 했다. 아직 체결된 것이 아니다.
    Intent(Box<Order>),
    Fill(Box<Fill>),
    Unfilled(Box<UnfilledOrder>),
    /// 장중 실행에서 이 주문을 거둬 달라고 부탁한다. 거둬졌는지는 계좌 쪽이 알려 준다.
    CancelRequest(Box<Order>),
    Trace(Box<Trace>),
}

impl Event {
    /// 결과에 모아 두면 차지하는 메모리.
    pub fn bytes(&self) -> usize {
        let (boxed, conditions): (usize, &[Condition]) = match self {
            Self::Signal { .. } | Self::Plot { .. } | Self::Marker { .. } | Self::Hline { .. } => {
                (0, &[])
            }
            Self::Intent(order) | Self::CancelRequest(order) => {
                (size_of::<Order>(), &order.conditions)
            }
            Self::Fill(fill) => (size_of::<Fill>(), &fill.order.conditions),
            Self::Unfilled(unfilled) => (size_of::<UnfilledOrder>(), &unfilled.order.conditions),
            Self::Trace(trace) => (size_of::<Trace>(), &trace.conditions),
        };
        size_of::<Self>() + boxed + size_of_val(conditions)
    }
}

#[derive(Debug, Clone)]
pub struct Fill {
    /// 체결된 뒤의 주문.
    pub order: Order,
    pub shares: i64,
    pub price: i64,
    pub fee: i128,
    pub tax: i128,
    /// 판 것의 실현손익. 산 것에는 없다.
    pub profit: Option<i128>,
    pub when: When,
    /// 고른 방법으로는 알 수 없어 봉의 시가나 저가로 어림했다. 실제로 그 가격에 체결된다는 뜻이 아니다.
    pub is_estimated: bool,
}

/// 언제 일어났는지. 체결가로 생긴 일에는 봉 마감 시각이 없다.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum When {
    Bar(i64),
    Moment(i64),
}

impl When {
    pub fn time(self) -> i64 {
        match self {
            Self::Bar(time) | Self::Moment(time) => time,
        }
    }
}

#[derive(Debug, Clone)]
pub struct UnfilledOrder {
    pub order: Order,
    pub cause: Cause,
    pub when: When,
    /// 호가 단위에 맞지 않은 지정가의 바로 아래와 위의 유효한 가격.
    pub near: Option<[Option<i64>; 2]>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Cause {
    Known(Unfilled),
    /// 계좌 쪽이 알려 준 까닭.
    Told(String),
}

impl Cause {
    pub fn text(&self) -> &str {
        match self {
            Self::Known(unfilled) => unfilled.name(),
            Self::Told(reason) => reason,
        }
    }
}

/// 봉 하나에서의 조건과 보유(명세 5.8).
#[derive(Debug, Clone)]
pub struct Trace {
    pub conditions: Vec<Condition>,
    pub shares: i64,
    pub entry_price: Option<i64>,
    pub return_ratio: Option<i64>,
}
