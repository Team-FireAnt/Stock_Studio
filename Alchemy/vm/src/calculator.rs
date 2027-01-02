//! 봉 하나의 값을 모두 계산한다(명세 5.2의 4번, 5.3).
//!
//! 계산(`evaluate`)과 기억(`advance`)을 나눈다. 계산만 하면 상태가 바뀌지 않으므로, 만들어지는 봉을 몇 번이고 다시 볼 수 있다.

use alchemy_module::fixed::{self, change_ratio, MathError, MathResult, SCALE};
use alchemy_module::time::kst_day;
use alchemy_module::BinaryOp;

use crate::account::Holding;
use crate::bar::{relation_has_stock, relation_size, Bar, Column};
use crate::indicators::{History, Window, Within};
use crate::plan::{Plan, Step};

/// 계산한 값 하나. 참과 거짓은 1과 0이다.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Cell {
    /// 모름. 0이나 거짓과 다르다.
    Missing,
    Known(i64),
    /// 계산할 수 없었다. 조건에 가려져 쓰이지 않으면 실행을 멈추지 않는다.
    Failed(MathError),
}

impl Cell {
    #[inline]
    pub fn known(self) -> Option<i64> {
        match self {
            Self::Known(value) => Some(value),
            _ => None,
        }
    }

    #[inline]
    pub fn is_true(self) -> bool {
        self == Self::Known(1)
    }
}

impl From<Option<i64>> for Cell {
    #[inline]
    fn from(value: Option<i64>) -> Self {
        value.map_or(Self::Missing, Self::Known)
    }
}

impl From<MathResult> for Cell {
    #[inline]
    fn from(value: MathResult) -> Self {
        value.map_or_else(Self::Failed, Self::Known)
    }
}

/// 종목 하나가 앞의 봉에서 이어받는 계산.
#[derive(Debug, Clone)]
pub struct Calculator {
    histories: Vec<History>,
    windows: Vec<Window>,
    withins: Vec<Within>,
    memories: Vec<Option<i64>>,
    /// 마지막으로 기억한 봉의 날.
    day: Option<i64>,
}

impl Calculator {
    pub fn new(plan: &Plan) -> Self {
        Self {
            histories: plan
                .histories
                .iter()
                .map(|history| History::new(history.depth))
                .collect(),
            windows: plan
                .windows
                .iter()
                .map(|window| Window::new(window.op, window.length))
                .collect(),
            withins: plan
                .withins
                .iter()
                .map(|within| Within::new(within.minutes))
                .collect(),
            memories: plan
                .memories
                .iter()
                .map(|memory| Some(memory.start))
                .collect(),
            day: None,
        }
    }

    /// 봉 하나의 값을 `cells`에 차례로 넣는다. 가릴 수 없는 자리에서 오류가 나면 그 자리와 까닭을 돌려준다.
    pub fn evaluate(
        &self,
        plan: &Plan,
        bar: &Bar,
        holding: &Holding,
        cells: &mut Vec<Cell>,
    ) -> Result<(), (usize, MathError)> {
        cells.clear();
        let mut has_failed = false;
        for step in &plan.steps {
            let cell = self.calculate(plan, step, bar, holding, cells);
            has_failed |= matches!(cell, Cell::Failed(_));
            cells.push(cell);
        }
        if has_failed {
            for &index in &plan.always {
                if let Cell::Failed(error) = cells[index] {
                    return Err((index, error));
                }
            }
        }
        Ok(())
    }

    /// `evaluate`로 구한 값을 기억한다. 이력은 모두 계산한 뒤 한꺼번에 넣는다.
    /// 하나씩 넣으면 뒤에 넣는 지표가 이 봉을 앞의 봉으로 본다. 메모리를 얼마나 더 차지하게 됐는지 돌려준다.
    pub fn advance(&mut self, plan: &Plan, bar: &Bar, cells: &[Cell]) -> usize {
        let mut grown = 0;
        for (window, spec) in self.windows.iter_mut().zip(&plan.windows) {
            let history = spec.history.map(|index| &self.histories[index]);
            grown += window.push(
                cells[spec.input].known(),
                cells[spec.output].known(),
                history,
            );
        }
        for (within, spec) in self.withins.iter_mut().zip(&plan.withins) {
            within.push(cells[spec.event].known(), bar.open_time, bar.close_time);
        }
        for (history, spec) in self.histories.iter_mut().zip(&plan.histories) {
            grown += history.push(cells[spec.input].known());
        }
        for (memory, spec) in self.memories.iter_mut().zip(&plan.memories) {
            *memory = match spec.next {
                Some(next) => cells[next].known(),
                None => Some(spec.start),
            };
        }
        self.day = Some(kst_day(bar.open_time));
        grown
    }

    #[inline]
    fn calculate(
        &self,
        plan: &Plan,
        step: &Step,
        bar: &Bar,
        holding: &Holding,
        cells: &[Cell],
    ) -> Cell {
        match *step {
            Step::Constant(value) => Cell::Known(value),
            Step::Input(column) => bar.get(column).into(),
            Step::Binary(op, left, right) => calculate_binary(op, cells[left], cells[right]),
            Step::Window { window, input } => match cells[input] {
                Cell::Failed(error) => Cell::Failed(error),
                input => match self.windows[window].peek(input.known()) {
                    Ok(value) => value.into(),
                    Err(error) => Cell::Failed(error),
                },
            },
            Step::Past { history, back } => self.histories[history].get(back).into(),
            Step::Cross { is_up, now, before } => self.find_cross(is_up, now, before, cells),
            Step::Within { within, event } => match cells[event] {
                Cell::Failed(error) => Cell::Failed(error),
                event => self.withins[within]
                    .peek(event.known(), bar.open_time, bar.close_time)
                    .into(),
            },
            Step::Memory(slot) => {
                let memory = &plan.memories[slot];
                if memory.is_daily && self.day != Some(kst_day(bar.open_time)) {
                    return Cell::Known(memory.start);
                }
                self.memories[slot].into()
            }
            // 조건을 모르는 봉에서는 `if`처럼 아무것도 하지 않는다.
            Step::Assign {
                test,
                value,
                before,
            } => match cells[test] {
                Cell::Failed(error) => Cell::Failed(error),
                test if test.is_true() => cells[value],
                _ => cells[before],
            },
            Step::CloseTime => Cell::Known(bar.close_time),
            Step::Change { value, base } => match (bar.get(value), bar.get(base)) {
                (Some(value), Some(base)) if base > 0 => change_ratio(value, base).into(),
                _ => Cell::Missing,
            },
            Step::PositionShares => holding
                .shares
                .checked_mul(SCALE)
                .ok_or(MathError::OutOfRange)
                .into(),
            Step::PositionEntryPrice => holding.entry_price.into(),
            Step::PositionReturn => holding.return_ratio(bar.get(Column::Close)),
            Step::ContainsStock(set, stock) => match (cells[set].known(), cells[stock].known()) {
                (Some(set), Some(_)) => Cell::Known(i64::from(relation_has_stock(set))),
                _ => Cell::Missing,
            },
            Step::StockCount(set) => match cells[set].known() {
                Some(set) => Cell::Known(relation_size(set) * SCALE),
                None => Cell::Missing,
            },
            Step::Negate(input) => match cells[input] {
                Cell::Known(value) => fixed::negate(value).into(),
                other => other,
            },
            Step::Not(input) => match cells[input] {
                Cell::Known(value) => Cell::Known(1 - value),
                other => other,
            },
        }
    }

    fn find_cross(&self, is_up: bool, now: [usize; 2], before: [usize; 2], cells: &[Cell]) -> Cell {
        let [left, right] = now.map(|index| cells[index]);
        if let Cell::Failed(error) = left {
            return Cell::Failed(error);
        }
        if let Cell::Failed(error) = right {
            return Cell::Failed(error);
        }
        let [old_left, old_right] = before.map(|index| self.histories[index].get(1));
        let (Some(left), Some(right), Some(old_left), Some(old_right)) =
            (left.known(), right.known(), old_left, old_right)
        else {
            return Cell::Missing;
        };
        // 직전에 같았던 것은 교차의 시작이 될 수 있다. 지금 같으면 교차가 아니다.
        Cell::Known(i64::from(if is_up {
            old_left <= old_right && left > right
        } else {
            old_left >= old_right && left < right
        }))
    }
}

/// 두 값의 계산. `and`와 `or`는 왼쪽에서 정해지면 오른쪽의 모름과 오류를 보지 않는다.
#[inline]
fn calculate_binary(op: BinaryOp, left: Cell, right: Cell) -> Cell {
    let (a, b) = match (left, right) {
        (Cell::Known(a), Cell::Known(b)) => (a, b),
        _ => return combine_unknown(op, left, right),
    };
    match op {
        BinaryOp::Add => fixed::add(a, b).into(),
        BinaryOp::Sub => fixed::subtract(a, b).into(),
        BinaryOp::Mul => fixed::multiply(a, b).into(),
        // 0으로 나눈 값은 모름이다(R18). 멈추면 가진 주식의 손절까지 함께 멈춘다.
        BinaryOp::Div if b == 0 => Cell::Missing,
        BinaryOp::Div => fixed::divide(a, b).into(),
        BinaryOp::Eq => Cell::Known(i64::from(a == b)),
        BinaryOp::Ne => Cell::Known(i64::from(a != b)),
        BinaryOp::Lt => Cell::Known(i64::from(a < b)),
        BinaryOp::Le => Cell::Known(i64::from(a <= b)),
        BinaryOp::Gt => Cell::Known(i64::from(a > b)),
        BinaryOp::Ge => Cell::Known(i64::from(a >= b)),
        BinaryOp::And => Cell::Known(a & b),
        BinaryOp::Or => Cell::Known(a | b),
    }
}

/// 한쪽이라도 모르거나 계산하지 못했을 때(명세 5.3의 표).
#[cold]
fn combine_unknown(op: BinaryOp, left: Cell, right: Cell) -> Cell {
    if let Cell::Failed(_) = left {
        return left;
    }
    let deciding = match op {
        BinaryOp::And => Some(Cell::Known(0)),
        BinaryOp::Or => Some(Cell::Known(1)),
        _ => None,
    };
    if deciding == Some(left) {
        return left;
    }
    match right {
        Cell::Failed(_) => right,
        _ if deciding == Some(right) => right,
        _ => Cell::Missing,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn three_valued_logic_follows_the_table_of_5_3() {
        let (yes, no, unknown) = (Cell::Known(1), Cell::Known(0), Cell::Missing);
        for (left, right, and, or) in [
            (yes, yes, yes, yes),
            (yes, no, no, yes),
            (yes, unknown, unknown, yes),
            (no, yes, no, yes),
            (no, no, no, no),
            (no, unknown, no, unknown),
            (unknown, yes, unknown, yes),
            (unknown, no, no, unknown),
            (unknown, unknown, unknown, unknown),
        ] {
            assert_eq!(calculate_binary(BinaryOp::And, left, right), and);
            assert_eq!(calculate_binary(BinaryOp::Or, left, right), or);
        }
    }

    #[test]
    fn dividing_by_zero_is_unknown_and_overflow_is_a_failure() {
        let divide = |a, b| calculate_binary(BinaryOp::Div, Cell::Known(a), Cell::Known(b));
        assert_eq!(divide(SCALE, 0), Cell::Missing);
        assert_eq!(divide(0, 0), Cell::Missing);
        assert_eq!(divide(SCALE, 2 * SCALE), Cell::Known(SCALE / 2));
        assert_eq!(divide(i64::MAX, 1), Cell::Failed(MathError::OutOfRange));
    }

    #[test]
    fn a_decided_left_side_hides_the_failure_on_the_right() {
        let failed = Cell::Failed(MathError::OutOfRange);
        let and = |left| calculate_binary(BinaryOp::And, left, failed);
        let or = |left| calculate_binary(BinaryOp::Or, left, failed);
        assert_eq!(and(Cell::Known(0)), Cell::Known(0));
        assert_eq!(or(Cell::Known(1)), Cell::Known(1));
        for visible in [and(Cell::Known(1)), and(Cell::Missing), or(Cell::Known(0))] {
            assert_eq!(visible, failed);
        }
        // 왼쪽은 언제나 계산하므로 오른쪽으로 가릴 수 없다.
        assert_eq!(
            calculate_binary(BinaryOp::And, failed, Cell::Known(0)),
            failed
        );
        assert_eq!(
            calculate_binary(BinaryOp::Add, Cell::Missing, failed),
            failed
        );
        assert_eq!(
            calculate_binary(BinaryOp::Gt, Cell::Missing, Cell::Known(1)),
            Cell::Missing
        );
    }
}
