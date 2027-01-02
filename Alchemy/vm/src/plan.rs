//! 실행 계획(`Module`)을 봉마다 빠르게 계산하도록 고쳐 놓은 것이다. 모듈 하나에 한 번만 만들고 종목이 여럿이면 함께 쓴다.
//!
//! 똑같은 계산은 한 번만 하도록 합치고, 어느 값의 지난 봉을 몇 개나 기억해야 하는지 미리 정한다.

use std::collections::{BTreeSet, HashMap};

use alchemy_module::{BinaryOp, Field, Module, Node, Output, Start, WindowOp};

use crate::bar::{Column, Texts};

/// 지표와 `[n]`이 돌아볼 수 있는 봉 수(결정 #181). 켜 둔 전략은 이만큼을 끌 때까지 메모리에 둔다.
const MAX_LOOKBACK_BARS: u16 = 10_000;

/// 계산 한 가지. `usize`는 앞선 계산의 자리이거나 이력, 이동창의 번호다.
#[derive(Debug, Clone, Copy)]
pub enum Step {
    Constant(i64),
    CloseTime,
    Input(Column),
    /// (값 − 기준) ÷ 기준.
    Change {
        value: Column,
        base: Column,
    },
    PositionShares,
    PositionEntryPrice,
    PositionReturn,
    ContainsStock(usize, usize),
    StockCount(usize),
    Negate(usize),
    Not(usize),
    Binary(BinaryOp, usize, usize),
    Past {
        history: usize,
        back: usize,
    },
    Window {
        window: usize,
        input: usize,
    },
    Within {
        within: usize,
        event: usize,
    },
    Cross {
        is_up: bool,
        now: [usize; 2],
        before: [usize; 2],
    },
    /// 앞의 봉까지 기억한 값. 번호는 `Plan::memories`의 자리다.
    Memory(usize),
    Assign {
        test: usize,
        value: usize,
        before: usize,
    },
}

#[derive(Debug, Clone, Copy)]
pub struct HistorySpec {
    pub input: usize,
    pub depth: usize,
}

#[derive(Debug, Clone, Copy)]
pub struct WindowSpec {
    pub op: WindowOp,
    pub length: usize,
    pub input: usize,
    pub output: usize,
    /// 창에서 나가는 값을 찾을 이력. 합을 이어 가는 지표에만 있다.
    pub history: Option<usize>,
}

#[derive(Debug, Clone, Copy)]
pub struct WithinSpec {
    pub event: usize,
    pub minutes: u16,
}

#[derive(Debug, Clone, Copy)]
pub struct MemorySpec {
    /// 처음 값. 참과 거짓은 1과 0이다.
    pub start: i64,
    pub is_daily: bool,
    /// 봉이 끝나면 적을 값의 자리. 없으면 처음 값이 그대로 남는다.
    pub next: Option<usize>,
}

#[derive(Debug)]
pub struct Plan {
    pub module: Module,
    /// `if`와 `signal`에 적힌 조건의 노드 번호. 적힌 순서대로다.
    pub conditions: Vec<usize>,
    pub(crate) steps: Vec<Step>,
    pub(crate) histories: Vec<HistorySpec>,
    pub(crate) windows: Vec<WindowSpec>,
    pub(crate) withins: Vec<WithinSpec>,
    pub(crate) memories: Vec<MemorySpec>,
    /// 조건에 가려지지 않고 봉마다 계산하는 자리. 여기서 난 오류는 숨길 수 없다(명세 5.3).
    pub(crate) always: Vec<usize>,
    /// 코드에 적힌 글자의 번호. 실행할 때마다 이것을 복사해 이어 쓴다.
    pub(crate) texts: Texts,
    step_of: Vec<usize>,
}

impl Plan {
    pub fn new(module: Module) -> Result<Self, String> {
        refuse_long_lookback(&module)?;
        let mut builder = Builder::default();
        let mut step_of = Vec::with_capacity(module.nodes.len());
        let mut known: HashMap<Node, usize> = HashMap::new();
        for node in &module.nodes {
            let node = node.map_operands(|operand| step_of[operand]);
            let step = match known.get(&node) {
                Some(step) => *step,
                None => {
                    let step = builder.add(&node, module.leader.as_deref());
                    known.insert(node, step);
                    step
                }
            };
            step_of.push(step);
        }
        let mut always = builder.always;
        let mut memories = builder.memories;
        for output in &module.outputs {
            if let Output::Remember { memory, value } = output {
                if let Step::Memory(slot) = builder.steps[step_of[*memory]] {
                    memories[slot].next = Some(step_of[*value]);
                }
            }
            always.extend(match output {
                Output::Eval(node)
                | Output::Plot { node, .. }
                | Output::Hline { node, .. }
                | Output::Signal { test: node, .. }
                | Output::Marker { test: node, .. }
                | Output::Remember { value: node, .. } => Some(step_of[*node]),
                // 주문의 조건은 주문할 수 있는 봉에서만 본다.
                Output::Order(_) => None,
            });
        }
        Ok(Self {
            conditions: module.find_conditions(),
            module,
            steps: builder.steps,
            histories: builder.histories,
            windows: builder.windows,
            withins: builder.withins,
            memories,
            always: always.into_iter().collect(),
            texts: builder.texts,
            step_of,
        })
    }

    /// 노드의 값이 놓이는 자리.
    #[inline]
    pub fn step(&self, node: usize) -> usize {
        self.step_of[node]
    }

    /// 이 자리의 값을 코드에 적힌 식으로. 화면에 보여 주지 않는 중간 계산에는 없다.
    pub fn find_text(&self, step: usize) -> Option<&str> {
        self.module
            .labels
            .iter()
            .find(|(node, label)| self.step_of[**node] == step && !label.text.is_empty())
            .map(|(_, label)| label.text.as_str())
    }

    pub fn bar_seconds(&self) -> i64 {
        i64::from(self.module.minutes) * 60
    }
}

#[derive(Default)]
struct Builder {
    steps: Vec<Step>,
    histories: Vec<HistorySpec>,
    history_of: HashMap<usize, usize>,
    windows: Vec<WindowSpec>,
    withins: Vec<WithinSpec>,
    memories: Vec<MemorySpec>,
    always: BTreeSet<usize>,
    texts: Texts,
}

impl Builder {
    /// `node`의 피연산자는 이미 계산의 자리로 바뀌어 있다.
    fn add(&mut self, node: &Node, leader: Option<&str>) -> usize {
        let step = match *node {
            // 0봉 전은 지금 값이다.
            Node::Lag(input, 0) => return input,
            Node::Number(value) => Step::Constant(value),
            Node::Flag(value) => Step::Constant(i64::from(value)),
            Node::Text(ref text) => Step::Constant(self.texts.id(text)),
            Node::Field(field) => self.read_field(field, leader),
            Node::ContainsStock(set, stock) => Step::ContainsStock(set, stock),
            Node::StockCount(set) => Step::StockCount(set),
            Node::Negate(input) => Step::Negate(input),
            Node::Not(input) => Step::Not(input),
            Node::Binary(op, left, right) => Step::Binary(op, left, right),
            Node::Lag(input, back) => Step::Past {
                history: self.remember(input, usize::from(back)),
                back: usize::from(back),
            },
            Node::Window(op, input, length) => self.add_window(op, input, usize::from(length)),
            Node::Within(event, minutes) => {
                self.always.insert(event);
                self.withins.push(WithinSpec { event, minutes });
                Step::Within {
                    within: self.withins.len() - 1,
                    event,
                }
            }
            Node::Cross(is_up, left, right) => {
                self.always.extend([left, right]);
                Step::Cross {
                    is_up,
                    now: [left, right],
                    before: [self.remember(left, 1), self.remember(right, 1)],
                }
            }
            Node::Memory {
                start, is_daily, ..
            } => {
                self.memories.push(MemorySpec {
                    start: match start {
                        Start::Number(value) => value,
                        Start::Flag(value) => i64::from(value),
                    },
                    is_daily,
                    next: None,
                });
                Step::Memory(self.memories.len() - 1)
            }
            Node::Assign {
                test,
                value,
                before,
            } => Step::Assign {
                test,
                value,
                before,
            },
        };
        self.steps.push(step);
        self.steps.len() - 1
    }

    fn add_window(&mut self, op: WindowOp, input: usize, length: usize) -> Step {
        let sums_values = matches!(op, WindowOp::Sma | WindowOp::Stdev);
        let history = (sums_values && length > 1).then(|| self.remember(input, length - 1));
        let output = self.steps.len();
        self.always.extend([input, output]);
        self.windows.push(WindowSpec {
            op,
            length,
            input,
            output,
            history,
        });
        Step::Window {
            window: self.windows.len() - 1,
            input,
        }
    }

    /// `input`의 값을 `depth`봉 전까지 기억하게 한다. 같은 값을 기억하는 곳은 하나만 둔다.
    fn remember(&mut self, input: usize, depth: usize) -> usize {
        self.always.insert(input);
        let histories = &mut self.histories;
        let index = *self.history_of.entry(input).or_insert_with(|| {
            histories.push(HistorySpec { input, depth });
            histories.len() - 1
        });
        let known = &mut self.histories[index];
        known.depth = known.depth.max(depth);
        index
    }

    fn read_field(&mut self, field: Field, leader: Option<&str>) -> Step {
        let column = match field {
            Field::BarCloseTime => return Step::CloseTime,
            Field::ChangePct => {
                return Step::Change {
                    value: Column::Close,
                    base: Column::PrevDayClose,
                }
            }
            Field::LeaderChangePct => {
                return Step::Change {
                    value: Column::LeaderClose,
                    base: Column::LeaderPrevDayClose,
                }
            }
            Field::PositionShares => return Step::PositionShares,
            Field::PositionEntryPrice => return Step::PositionEntryPrice,
            Field::PositionReturnPct => return Step::PositionReturn,
            // 기준 종목의 코드는 코드에 적혀 있다(결정 R20).
            Field::LeaderTicker => {
                return Step::Constant(self.texts.id(leader.unwrap_or_default()));
            }
            Field::Stock | Field::StockTicker => Column::StockTicker,
            Field::Open => Column::Open,
            Field::High => Column::High,
            Field::Low => Column::Low,
            Field::Close => Column::Close,
            Field::Volume => Column::Volume,
            Field::TradedValue => Column::TradedValue,
            Field::PrevDayClose => Column::PrevDayClose,
            Field::ReferencePrice => Column::ReferencePrice,
            Field::DayOpen => Column::DayOpen,
            Field::DayHigh => Column::DayHigh,
            Field::DayLow => Column::DayLow,
            Field::DayVolume => Column::DayVolume,
            Field::DayTradedValue => Column::DayTradedValue,
            Field::BarOpenTime => Column::BarOpenTime,
            Field::StockExchange => Column::StockExchange,
            Field::MarketName => Column::MarketName,
            Field::SidecarDirection => Column::SidecarDirection,
            Field::ViActive => Column::ViActive,
            Field::ViStarted => Column::ViStarted,
            Field::ViEnded => Column::ViEnded,
            Field::SidecarStarted => Column::SidecarStarted,
            Field::SidecarEnded => Column::SidecarEnded,
            Field::LeaderClose => Column::LeaderClose,
            Field::LeaderSuppliers => Column::LeaderSuppliers,
            Field::LeaderCustomers => Column::LeaderCustomers,
            Field::FillBuyShares => Column::FillBuyShares,
            Field::FillSellShares => Column::FillSellShares,
            Field::FillBuyPrice => Column::FillBuyPrice,
            Field::FillSellPrice => Column::FillSellPrice,
        };
        Step::Input(column)
    }
}

fn refuse_long_lookback(module: &Module) -> Result<(), String> {
    for node in &module.nodes {
        let (Node::Window(_, _, bars) | Node::Lag(_, bars)) = node else {
            continue;
        };
        if *bars > MAX_LOOKBACK_BARS {
            return Err(format!(
                "지표와 [ ]는 {MAX_LOOKBACK_BARS}봉까지만 돌아볼 수 있습니다. {bars}을 줄이거나 더 큰 봉을 쓰세요."
            ));
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn plan(source: &str) -> Plan {
        Plan::new(alchemy_compiler::compile(source).unwrap().module).unwrap()
    }

    #[test]
    fn repeated_expressions_are_calculated_once() {
        let plan = plan(
            "on candle(1m) {\nplot(sma(close, 20))\nplot(sma(close, 20) + 1원)\nsignal up = close > sma(close, 20)\n}",
        );
        assert_eq!(plan.windows.len(), 1);
        assert_eq!(plan.histories.len(), 1);
        assert_eq!(plan.histories[0].depth, 19);
    }

    #[test]
    fn looking_back_stops_at_the_limit() {
        let load = |expression: &str| {
            let source = format!("on candle(1m) {{\nplot({expression})\n}}");
            Plan::new(alchemy_compiler::compile(&source).unwrap().module)
        };
        for fits in ["sma(close, 10000)", "close[10000]"] {
            assert!(load(fits).is_ok(), "{fits}");
        }
        for too_long in ["sma(close, 10001)", "close[10001]"] {
            let error = load(too_long).err().unwrap();
            assert!(error.contains("10000봉까지만"), "{error}");
        }
    }

    #[test]
    fn one_history_serves_every_reader() {
        let plan = plan("on candle(1m) {\nplot(close[7])\nplot(close[2])\nplot(sma(close, 5))\n}");
        assert_eq!(plan.histories.len(), 1);
        assert_eq!(plan.histories[0].depth, 7);
    }
}
