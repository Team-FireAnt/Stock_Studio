//! 실행 계획(`Module`)의 모양이다. 컴파일러가 만들고 VM이 읽는다. 실행 상태는 담지 않는다.

use std::collections::{BTreeMap, BTreeSet, HashSet};

use crate::field::Field;
use crate::limits::MAX_INDICATORS;

/// 값의 종류 열세 가지(명세 3.4).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    Number,
    Ratio,
    Price,
    Money,
    /// 가격인지 총액인지 아직 정해지지 않은 원. 상대에 맞춰 정해진다.
    Krw,
    Quantity,
    Duration,
    Bool,
    Text,
    Timestamp,
    Event,
    Stock,
    StockSet,
}

impl Kind {
    pub fn is_numeric(self) -> bool {
        matches!(
            self,
            Self::Number | Self::Ratio | Self::Price | Self::Money | Self::Krw | Self::Quantity
        )
    }

    pub fn unit(self) -> Unit {
        match self {
            Self::Price | Self::Money | Self::Krw => Unit::Won,
            Self::Ratio => Unit::Percent,
            Self::Quantity => Unit::Shares,
            Self::Timestamp => Unit::Time,
            _ => Unit::Plain,
        }
    }

    pub fn class(self) -> Class {
        match self {
            Self::Bool => Class::Bool,
            Self::Text => Class::Text,
            Self::Timestamp => Class::Time,
            Self::Event => Class::Event,
            Self::Stock => Class::Stock,
            Self::StockSet => Class::StockSet,
            _ => Class::Number,
        }
    }

    /// 진단에 적는 한국어 이름.
    pub fn name(self) -> &'static str {
        match self {
            Self::Number => "단위 없는 수",
            Self::Ratio => "비율(%)",
            Self::Price => "가격(원)",
            Self::Money => "총액(원)",
            Self::Krw => "금액(원)",
            Self::Quantity => "수량(주)",
            Self::Duration => "시간(분)",
            Self::Bool => "조건(참·거짓)",
            Self::Text => "글자",
            Self::Timestamp => "시각",
            Self::Event => "사건",
            Self::Stock => "종목",
            Self::StockSet => "종목 목록",
        }
    }
}

/// VM이 값을 다루는 방법의 구분. 수의 단위는 컴파일러가 이미 확인했으므로 저장 모듈에는 남지 않는다.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Class {
    Number,
    Bool,
    Text,
    Time,
    Event,
    Stock,
    StockSet,
}

/// 화면에 보여 줄 단위.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Unit {
    #[default]
    Plain,
    Won,
    Percent,
    Shares,
    Time,
}

impl Unit {
    pub fn text(self) -> &'static str {
        match self {
            Self::Won => "원",
            Self::Percent => "%",
            Self::Shares => "주",
            Self::Plain | Self::Time => "",
        }
    }
}

/// 전략의 종류(명세 4.10). VM은 실행 중에 바꾸지 않는다.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StrategyKind {
    Chart,
    Trade,
}

impl StrategyKind {
    pub fn name(self) -> &'static str {
        match self {
            Self::Chart => "chart",
            Self::Trade => "trade",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Side {
    Buy,
    Sell,
}

impl Side {
    pub fn name(self) -> &'static str {
        match self {
            Self::Buy => "buy",
            Self::Sell => "sell",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum BinaryOp {
    Add,
    Sub,
    Mul,
    Div,
    Eq,
    Ne,
    Lt,
    Le,
    Gt,
    Ge,
    And,
    Or,
}

impl BinaryOp {
    pub fn is_comparison(self) -> bool {
        matches!(
            self,
            Self::Eq | Self::Ne | Self::Lt | Self::Le | Self::Gt | Self::Ge
        )
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum WindowOp {
    Sma,
    Highest,
    Lowest,
    Ema,
    Rsi,
    Stdev,
}

/// 기억하는 값의 처음. 이 봉까지 아무것도 적지 않았으면 이것을 읽는다.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Start {
    Number(i64),
    Flag(bool),
}

impl Start {
    pub fn class(self) -> Class {
        match self {
            Self::Number(_) => Class::Number,
            Self::Flag(_) => Class::Bool,
        }
    }
}

/// 계산 명령. `usize`는 앞선 노드의 번호이고, `u16`은 봉 수나 분 수다.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub enum Node {
    Number(i64),
    Flag(bool),
    Text(String),
    Field(Field),
    ContainsStock(usize, usize),
    StockCount(usize),
    Negate(usize),
    Not(usize),
    Binary(BinaryOp, usize, usize),
    Lag(usize, u16),
    Window(WindowOp, usize, u16),
    Within(usize, u16),
    /// 참이면 위로, 거짓이면 아래로 뚫는지 본다.
    Cross(bool, usize, usize),
    /// 앞의 봉까지 기억한 값. 이 봉에서 새로 적을 값은 `Output::Remember`가 정한다.
    Memory {
        /// 0부터 나온 차례로 매긴 번호. 처음 값이 같아도 서로 다른 기억이다.
        slot: usize,
        start: Start,
        /// 참이면 날이 바뀔 때 처음 값으로 돌아간다.
        is_daily: bool,
    },
    /// 조건이 참이면 새 값, 거짓이거나 모르면 앞의 값.
    Assign {
        test: usize,
        value: usize,
        before: usize,
    },
}

impl Node {
    /// 지표 한도에 세는 노드인지 본다.
    pub fn is_indicator(&self) -> bool {
        matches!(self, Self::Window(..) | Self::Within(..) | Self::Cross(..))
    }

    /// 견주는 두 값. 조건을 설명할 때 왼쪽과 오른쪽 값으로 보여 준다.
    pub fn compared(&self) -> Option<(usize, usize)> {
        match self {
            Self::Binary(op, left, right) if op.is_comparison() => Some((*left, *right)),
            Self::Cross(_, left, right) => Some((*left, *right)),
            _ => None,
        }
    }

    /// 가리키는 노드의 번호를 모두 바꾼 같은 명령.
    pub fn map_operands(&self, map: impl Fn(usize) -> usize) -> Self {
        match self {
            Self::Number(_)
            | Self::Flag(_)
            | Self::Text(_)
            | Self::Field(_)
            | Self::Memory { .. } => self.clone(),
            Self::Assign {
                test,
                value,
                before,
            } => Self::Assign {
                test: map(*test),
                value: map(*value),
                before: map(*before),
            },
            Self::ContainsStock(set, stock) => Self::ContainsStock(map(*set), map(*stock)),
            Self::StockCount(set) => Self::StockCount(map(*set)),
            Self::Negate(input) => Self::Negate(map(*input)),
            Self::Not(input) => Self::Not(map(*input)),
            Self::Binary(op, left, right) => Self::Binary(*op, map(*left), map(*right)),
            Self::Lag(input, back) => Self::Lag(map(*input), *back),
            Self::Window(op, input, length) => Self::Window(*op, map(*input), *length),
            Self::Within(event, minutes) => Self::Within(map(*event), *minutes),
            Self::Cross(is_up, left, right) => Self::Cross(*is_up, map(*left), map(*right)),
        }
    }

    pub fn operands(&self) -> [Option<usize>; 3] {
        match *self {
            Self::Number(_)
            | Self::Flag(_)
            | Self::Text(_)
            | Self::Field(_)
            | Self::Memory { .. } => [None, None, None],
            Self::Assign {
                test,
                value,
                before,
            } => [Some(test), Some(value), Some(before)],
            Self::StockCount(a)
            | Self::Negate(a)
            | Self::Not(a)
            | Self::Lag(a, _)
            | Self::Window(_, a, _)
            | Self::Within(a, _) => [Some(a), None, None],
            Self::ContainsStock(a, b) | Self::Binary(_, a, b) | Self::Cross(_, a, b) => {
                [Some(a), Some(b), None]
            }
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Quantity {
    /// 고정한 주 수. 백만 배 하지 않은 정수다.
    Fixed(i64),
    /// 주문을 판단한 봉에서 이 노드의 값으로 정한다. 매도에만 쓴다.
    Node(usize),
}

/// 지정가(결정 R19). 가격은 주문을 판단한 봉에서 고정한다.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Limit {
    pub price: usize,
    /// 유효한 분. 없으면 그날 장 종료까지다.
    pub minutes: Option<u16>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Order {
    pub side: Side,
    pub test: usize,
    pub quantity: Quantity,
    /// 없으면 시장가다.
    pub limit: Option<Limit>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Output {
    Eval(usize),
    Signal {
        name: String,
        test: usize,
    },
    Plot {
        name: String,
        node: usize,
        color: String,
        panel: String,
    },
    Marker {
        test: usize,
        label: String,
        color: String,
        shape: String,
        /// 표식을 그릴 가격. 없으면 화면이 자리를 정한다.
        price: Option<usize>,
    },
    /// 봉마다 바뀌지 않으므로 첫 봉에서 한 번만 낸다.
    Hline {
        node: usize,
        color: String,
        panel: String,
    },
    Order(Order),
    /// 봉이 끝나면 `memory`에 `value`를 적어 다음 봉에 넘긴다.
    Remember {
        memory: usize,
        value: usize,
    },
}

/// 노드를 화면에 보여 줄 단위와 원래 식.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct Label {
    pub unit: Unit,
    pub text: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Module {
    /// 저장 형식의 버전. 첫 줄에 종류를 적지 않고 새 기능도 쓰지 않은 코드가 1이다.
    /// 버전 1은 예전 결과를 그대로 낸다. 차트 전략도 넣은 현금을 평가금액으로 알린다.
    pub version: u8,
    pub kind: StrategyKind,
    pub minutes: u16,
    /// 손절 비율. 3%는 30,000이다.
    pub stop_loss: Option<i64>,
    /// 한 종목을 처음 사서 모두 팔 때까지 살 수 있는 횟수(R14). 1이면 가진 종목을 다시 사지 않는다.
    pub max_buys: u32,
    /// 기준 종목의 코드(결정 R20).
    pub leader: Option<String>,
    pub nodes: Vec<Node>,
    pub outputs: Vec<Output>,
    pub labels: BTreeMap<usize, Label>,
}

impl Module {
    pub fn unit(&self, node: usize) -> Unit {
        self.labels
            .get(&node)
            .map_or(Unit::Plain, |label| label.unit)
    }

    /// 노드 값의 구분.
    pub fn class(&self, mut node: usize) -> Class {
        loop {
            return match &self.nodes[node] {
                Node::Lag(input, _) | Node::Assign { value: input, .. } => {
                    node = *input;
                    continue;
                }
                Node::Field(field) => field.kind().class(),
                Node::Text(_) => Class::Text,
                Node::Memory { start, .. } => start.class(),
                Node::Number(_) | Node::Negate(_) | Node::StockCount(_) | Node::Window(..) => {
                    Class::Number
                }
                Node::Binary(BinaryOp::Add | BinaryOp::Sub | BinaryOp::Mul | BinaryOp::Div, ..) => {
                    Class::Number
                }
                Node::Flag(_)
                | Node::Not(_)
                | Node::Binary(..)
                | Node::ContainsStock(..)
                | Node::Within(..)
                | Node::Cross(..) => Class::Bool,
            };
        }
    }

    pub fn fields(&self) -> BTreeSet<Field> {
        self.nodes
            .iter()
            .filter_map(|node| match node {
                Node::Field(field) => Some(*field),
                _ => None,
            })
            .collect()
    }

    pub fn orders(&self) -> impl Iterator<Item = &Order> {
        self.outputs.iter().filter_map(|output| match output {
            Output::Order(order) => Some(order),
            _ => None,
        })
    }

    pub fn has_too_many_indicators(&self) -> bool {
        self.nodes.iter().filter(|node| node.is_indicator()).count() > MAX_INDICATORS
    }

    /// 버전 1로 적으면 잃는 것이 있는지(명세 4.9).
    pub fn needs_version_2(&self) -> bool {
        self.leader.is_some()
            || self.max_buys > 1
            || self.orders().any(|order| order.limit.is_some())
            || self.nodes.iter().any(|node| match node {
                Node::Window(WindowOp::Stdev, ..) | Node::Memory { .. } | Node::Assign { .. } => {
                    true
                }
                Node::Field(field) => field.is_fill() || field.is_leader(),
                _ => false,
            })
    }

    /// 종류를 적지 않은 코드와 버전 1 모듈의 종류(명세 4.10).
    /// `fill`을 쓴다고 매매 전략이 되지는 않는다(결정 R21).
    pub fn detect_kind(&self) -> StrategyKind {
        let is_trade = self.stop_loss.is_some()
            || self.orders().next().is_some()
            || self.fields().into_iter().any(Field::is_position);
        if is_trade {
            StrategyKind::Trade
        } else {
            StrategyKind::Chart
        }
    }

    /// 전략이 읽는 입력 열. 영문 이름 순서다.
    pub fn required_columns(&self) -> BTreeSet<&'static str> {
        let mut columns = BTreeSet::from(["bar_close_time"]);
        for field in self.fields() {
            columns.extend(field.columns());
        }
        for order in self.orders() {
            columns.extend(["open", "close"]);
            if order.limit.is_some() {
                columns.extend(["high", "low"]);
            }
        }
        columns
    }

    /// `and`와 `or`로 묶인 조건을 코드에 적힌 순서대로 하나씩 나눈다. 같은 노드는 한 번만 준다.
    pub fn split_conditions(&self, test: usize) -> Vec<usize> {
        let mut conditions = Vec::new();
        let mut visited = HashSet::new();
        let mut remaining = vec![test];
        while let Some(index) = remaining.pop() {
            if !visited.insert(index) {
                continue;
            }
            match self.nodes[index] {
                Node::Binary(BinaryOp::And | BinaryOp::Or, left, right) => {
                    remaining.extend([right, left]);
                }
                _ => conditions.push(index),
            }
        }
        conditions
    }

    /// `if`와 `signal`에 적힌 조건의 노드 번호. 적힌 순서대로이고 같은 조건은 한 번만 준다.
    pub fn find_conditions(&self) -> Vec<usize> {
        let mut visited = HashSet::new();
        self.outputs
            .iter()
            .filter_map(|output| match output {
                Output::Signal { test, .. } => Some(*test),
                Output::Order(order) => Some(order.test),
                _ => None,
            })
            .flat_map(|test| self.split_conditions(test))
            .filter(|node| visited.insert(*node))
            .collect()
    }
}
