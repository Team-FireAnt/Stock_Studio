//! 앞의 봉을 기억해야 하는 계산이다(명세 5.4, 5.5, 6.1).
//!
//! 모두 두 가지로 나눈다. `peek`은 지금 봉을 더하면 얼마가 되는지만 구하고 상태를 바꾸지 않는다.
//! `push`는 지금 봉을 기억에 넣는다. 만들어지는 봉을 틱마다 다시 계산해도 앞의 계산이 흐트러지지 않는다.

use std::collections::VecDeque;
use std::mem::size_of;

use alchemy_module::fixed::{round_div, standard_deviation, MathError, SCALE};
use alchemy_module::WindowOp;

/// 한 식의 지난 값. 필요한 만큼만 기억하고, 봉이 들어온 만큼만 메모리를 쓴다.
#[derive(Debug, Clone)]
pub struct History {
    depth: usize,
    items: VecDeque<Option<i64>>,
}

impl History {
    pub fn new(depth: usize) -> Self {
        Self {
            depth,
            items: VecDeque::new(),
        }
    }

    /// `back`봉 전의 값. 직전 봉이 1이다. 봉이 모자라면 모름이다.
    #[inline]
    pub fn get(&self, back: usize) -> Option<i64> {
        *self.items.get(self.items.len().checked_sub(back)?)?
    }

    /// 메모리를 얼마나 더 차지하게 됐는지 돌려준다.
    pub fn push(&mut self, value: Option<i64>) -> usize {
        if self.items.len() == self.depth {
            self.items.pop_front();
        }
        let room = self.items.capacity();
        if self.items.len() == room {
            // 두 배로 늘리되 기억할 수보다 많이 잡지 않는다.
            self.items
                .reserve_exact(room.max(16).min(self.depth - room));
        }
        self.items.push_back(value);
        (self.items.capacity() - room) * size_of::<Option<i64>>()
    }
}

type Value = Result<Option<i64>, MathError>;

/// 이동창과 이어 가는 지표. 값이 하나라도 빠지면 처음부터 다시 모은다.
#[derive(Debug, Clone)]
pub struct Window {
    length: usize,
    /// 빠짐없이 이어진 값의 수.
    run: usize,
    state: State,
}

#[derive(Debug, Clone)]
enum State {
    /// 지금 봉을 뺀 앞의 `length - 1`개의 합.
    Mean {
        sum: i128,
    },
    Deviation {
        sum: i128,
        squares: i128,
    },
    /// 앞의 `length - 1`개 가운데 앞으로 가장 큰(작은) 값이 될 수 있는 것. 앞에 있을수록 크다(작다).
    Extreme {
        is_highest: bool,
        candidates: VecDeque<(usize, i64)>,
    },
    /// `length`개가 모이기 전에는 합, 모인 뒤에는 직전 평균이다.
    Exponential {
        total: i128,
    },
    /// `length`개의 변화가 모이기 전에는 합, 모인 뒤에는 평균 상승분과 평균 하락분이다.
    Strength {
        previous: i64,
        up: i128,
        down: i128,
    },
}

impl Window {
    pub fn new(op: WindowOp, length: usize) -> Self {
        Self {
            length,
            run: 0,
            state: State::new(op),
        }
    }

    /// 지금 봉의 값이 `input`일 때의 지표. 값이 모자라면 `None`이다.
    #[inline]
    pub fn peek(&self, input: Option<i64>) -> Value {
        let Some(input) = input else {
            return Ok(None);
        };
        let value = i128::from(input);
        let length = self.length as i128;
        let is_full = self.run + 1 >= self.length;
        match &self.state {
            State::Mean { sum } if is_full => round_div(sum + value, length).map(Some),
            State::Deviation { sum, squares } => {
                // 창이 차기 전이라도 넘치면 알린다. 넘친 합을 기억에 넣으면 뒤의 값이 모두 틀린다.
                let squares = add_square(*squares, value)?;
                if !is_full {
                    return Ok(None);
                }
                standard_deviation(self.length as i64, sum + value, squares).map(Some)
            }
            State::Extreme {
                is_highest,
                candidates,
            } if is_full => Ok(Some(match candidates.front() {
                Some(&(_, best)) if *is_highest => best.max(input),
                Some(&(_, best)) => best.min(input),
                None => input,
            })),
            State::Exponential { total } if self.run >= self.length => {
                round_div(total * (length - 1) + value * 2, length + 1).map(Some)
            }
            State::Exponential { total } if is_full => round_div(total + value, length).map(Some),
            State::Strength { .. } => self.peek_strength(value),
            _ => Ok(None),
        }
    }

    /// 지금 봉을 기억한다. `output`은 같은 봉의 `peek` 값이고, `history`는 지금 봉을 넣기 전의 입력 이력이다.
    /// 메모리를 얼마나 더 차지하게 됐는지 돌려준다.
    pub fn push(
        &mut self,
        input: Option<i64>,
        output: Option<i64>,
        history: Option<&History>,
    ) -> usize {
        let Some(input) = input else {
            self.reset();
            return 0;
        };
        let mut grown = 0;
        let value = i128::from(input);
        let kept = self.length - 1;
        // 창에서 나갈 값. 지표에 값이 이어지는 동안의 이력에는 모름이 없다.
        let leaving = || match history {
            Some(history) if self.run >= kept => history.get(kept).map_or(0, i128::from),
            _ => 0,
        };
        match &mut self.state {
            State::Mean { sum } if kept > 0 => *sum += value - leaving(),
            State::Deviation { sum, squares } if kept > 0 => {
                let leaving = leaving();
                *sum += value - leaving;
                *squares += value * value - leaving * leaving;
            }
            State::Mean { .. } | State::Deviation { .. } => {}
            State::Extreme {
                is_highest,
                candidates,
            } => {
                while candidates.back().is_some_and(|&(_, last)| {
                    if *is_highest {
                        last <= input
                    } else {
                        last >= input
                    }
                }) {
                    candidates.pop_back();
                }
                let room = candidates.capacity();
                candidates.push_back((self.run, input));
                grown = (candidates.capacity() - room) * size_of::<(usize, i64)>();
                while candidates
                    .front()
                    .is_some_and(|&(index, _)| index + kept <= self.run)
                {
                    candidates.pop_front();
                }
            }
            State::Exponential { total } => {
                *total = output.map_or(*total + value, i128::from);
            }
            State::Strength { .. } => self.push_strength(input),
        }
        self.run += 1;
        grown
    }

    fn reset(&mut self) {
        self.run = 0;
        match &mut self.state {
            State::Mean { sum } | State::Exponential { total: sum } => *sum = 0,
            State::Deviation { sum, squares } => {
                *sum = 0;
                *squares = 0;
            }
            State::Extreme { candidates, .. } => candidates.clear(),
            State::Strength { up, down, .. } => {
                *up = 0;
                *down = 0;
            }
        }
    }

    fn peek_strength(&self, value: i128) -> Value {
        let Some((up, down)) = self.average_changes(value)? else {
            return Ok(None);
        };
        let total = up + down;
        if total == 0 {
            return Ok(Some(50 * SCALE));
        }
        round_div(100 * i128::from(SCALE) * up, total).map(Some)
    }

    /// 평균 상승분과 평균 하락분. 변화가 `length`개 모이기 전에는 `None`이다.
    fn average_changes(&self, value: i128) -> Result<Option<(i128, i128)>, MathError> {
        let State::Strength { previous, up, down } = self.state else {
            return Ok(None);
        };
        // 첫 값에는 변화가 없으므로 `run`번째 변화다.
        if self.run < self.length {
            return Ok(None);
        }
        let change = value - i128::from(previous);
        let (gain, loss) = (change.max(0), (-change).max(0));
        let length = self.length as i128;
        let average = |total: i128, change: i128| {
            let sum = if self.run == self.length {
                total + change
            } else {
                total * (length - 1) + change
            };
            round_div(sum, length).map(i128::from)
        };
        Ok(Some((average(up, gain)?, average(down, loss)?)))
    }

    fn push_strength(&mut self, input: i64) {
        // 넘치는 값이면 `peek`이 이미 오류로 멈췄으므로 여기까지 오지 않는다.
        let averages = self.average_changes(i128::from(input)).ok().flatten();
        let State::Strength { previous, up, down } = &mut self.state else {
            return;
        };
        if let Some(averages) = averages {
            (*up, *down) = averages;
        } else if self.run > 0 {
            let change = i128::from(input) - i128::from(*previous);
            *up += change.max(0);
            *down += (-change).max(0);
        }
        *previous = input;
    }
}

impl State {
    fn new(op: WindowOp) -> Self {
        match op {
            WindowOp::Sma => Self::Mean { sum: 0 },
            WindowOp::Stdev => Self::Deviation { sum: 0, squares: 0 },
            WindowOp::Highest | WindowOp::Lowest => Self::Extreme {
                is_highest: op == WindowOp::Highest,
                candidates: VecDeque::new(),
            },
            WindowOp::Ema => Self::Exponential { total: 0 },
            WindowOp::Rsi => Self::Strength {
                previous: 0,
                up: 0,
                down: 0,
            },
        }
    }
}

fn add_square(squares: i128, value: i128) -> Result<i128, MathError> {
    value
        .checked_mul(value)
        .and_then(|square| squares.checked_add(square))
        .ok_or(MathError::OutOfRange)
}

/// 최근 사건을 찾는다. 확인하지 못한 시간이 끼면 "없었다"고 단정하지 않는다(명세 5.5).
#[derive(Debug, Clone, Default)]
pub struct Within {
    lookback_seconds: i64,
    last_event: Option<i64>,
    unknown_until: Option<i64>,
}

impl Within {
    pub fn new(minutes: u16) -> Self {
        Self {
            lookback_seconds: i64::from(minutes) * 60,
            ..Self::default()
        }
    }

    /// 봉 안의 사건은 봉이 끝난 시각에 일어난 것으로 본다.
    pub fn peek(&self, event: Option<i64>, open_time: i64, close_time: i64) -> Option<i64> {
        let mut next = self.clone();
        next.push(event, open_time, close_time);
        let window_start = close_time - self.lookback_seconds;
        if next.last_event.is_some_and(|event| event > window_start) {
            return Some(1);
        }
        let has_unknown = next.unknown_until.is_some_and(|until| until > window_start);
        (!has_unknown).then_some(0)
    }

    pub fn push(&mut self, event: Option<i64>, open_time: i64, close_time: i64) {
        // 첫 봉보다 앞은 보지 못한 시간이다.
        self.unknown_until.get_or_insert(open_time);
        match event {
            Some(0) => {}
            Some(_) => self.last_event = Some(close_time),
            None => self.unknown_until = Some(close_time),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// 봉을 차례로 넣으며 지표 값을 모은다. 실행기와 똑같이 `peek` 다음에 `push`를 부른다.
    fn run(op: WindowOp, length: usize, inputs: &[Option<i64>]) -> Vec<Option<i64>> {
        let mut window = Window::new(op, length);
        let mut history = History::new(length.max(2) - 1);
        inputs
            .iter()
            .map(|input| {
                let input = input.map(|value| value * SCALE);
                let output = window.peek(input).unwrap();
                assert_eq!(
                    window.peek(input).unwrap(),
                    output,
                    "두 번 봐도 같아야 한다"
                );
                window.push(input, output, Some(&history));
                history.push(input);
                output
            })
            .collect()
    }

    fn scaled(values: &[Option<i64>]) -> Vec<Option<i64>> {
        values
            .iter()
            .map(|value| value.map(|value| value * SCALE))
            .collect()
    }

    #[test]
    fn a_gap_restarts_every_window() {
        // 명세 5.4: 1·2·결측·4·5·6이면 여섯 번째 봉에서 5가 된다.
        let inputs = [Some(1), Some(2), None, Some(4), Some(5), Some(6)];
        let expected = scaled(&[None, None, None, None, None, Some(5)]);
        assert_eq!(run(WindowOp::Sma, 3, &inputs), expected);
        assert_eq!(run(WindowOp::Ema, 3, &inputs), expected);
        let highest = scaled(&[None, None, None, None, None, Some(6)]);
        assert_eq!(run(WindowOp::Highest, 3, &inputs), highest);
        let lowest = scaled(&[None, None, None, None, None, Some(4)]);
        assert_eq!(run(WindowOp::Lowest, 3, &inputs), lowest);
    }

    #[test]
    fn running_windows_match_a_fresh_count() {
        // 규칙 없이 오르내리는 값으로, 이어 계산한 것과 창마다 새로 계산한 것을 견준다.
        let mut seed = 7_i64;
        let inputs = (0..300)
            .map(|index| {
                seed = (seed * 1_103_515_245 + 12_345) % 2_147_483_648;
                (index % 41 != 40).then_some(seed % 50)
            })
            .collect::<Vec<_>>();
        for length in [1, 2, 3, 7, 20] {
            let means = run(WindowOp::Sma, length, &inputs);
            let highest = run(WindowOp::Highest, length, &inputs);
            let lowest = run(WindowOp::Lowest, length, &inputs);
            for index in 0..inputs.len() {
                let window = (index + 1 >= length)
                    .then(|| &inputs[index + 1 - length..=index])
                    .and_then(|window| window.iter().copied().collect::<Option<Vec<_>>>());
                let expected = window.map(|window| {
                    let sum = window.iter().map(|value| i128::from(*value)).sum::<i128>();
                    (
                        round_div(sum * i128::from(SCALE), length as i128).unwrap(),
                        window.iter().max().unwrap() * SCALE,
                        window.iter().min().unwrap() * SCALE,
                    )
                });
                assert_eq!(means[index], expected.map(|(mean, ..)| mean));
                assert_eq!(highest[index], expected.map(|(_, highest, _)| highest));
                assert_eq!(lowest[index], expected.map(|(.., lowest)| lowest));
            }
        }
    }

    #[test]
    fn deviation_matches_the_table_of_6_2() {
        let inputs = [Some(100), Some(102), Some(101)];
        assert_eq!(
            run(WindowOp::Stdev, 3, &inputs),
            [None, None, Some(816_497)]
        );
        assert_eq!(
            run(WindowOp::Stdev, 3, &[Some(100); 3]),
            [None, None, Some(0)]
        );
        let inputs = [Some(100), None, Some(101), Some(102), Some(103)];
        assert_eq!(
            run(WindowOp::Stdev, 3, &inputs),
            [None, None, None, None, Some(816_497)]
        );
        // 창이 움직인 뒤에도 같다.
        let inputs = [Some(900), Some(100), Some(102), Some(101)];
        assert_eq!(run(WindowOp::Stdev, 3, &inputs)[3], Some(816_497));
    }

    #[test]
    fn squares_that_do_not_fit_are_an_error() {
        let mut window = Window::new(WindowOp::Stdev, 3);
        let huge = Some(i64::MAX);
        for _ in 0..2 {
            let output = window.peek(huge);
            if output.is_err() {
                return;
            }
            window.push(huge, output.unwrap(), None);
        }
        assert_eq!(window.peek(huge), Err(MathError::OutOfRange));
    }

    #[test]
    fn strength_starts_after_n_changes() {
        // V04: 같은 가격이 n + 1개면 50이다.
        let flat = run(WindowOp::Rsi, 3, &[Some(100); 5]);
        assert_eq!(flat, scaled(&[None, None, None, Some(50), Some(50)]));
        let rising = run(WindowOp::Rsi, 2, &[Some(1), Some(2), Some(3)]);
        assert_eq!(rising, scaled(&[None, None, Some(100)]));
        let falling = run(WindowOp::Rsi, 2, &[Some(3), Some(2), Some(1)]);
        assert_eq!(falling, scaled(&[None, None, Some(0)]));
        // 오름 2, 내림 1이면 평균은 1과 0.5다. 다음 봉에서 1이 오르면 (1 + 1) / 2 = 1과 0.25다.
        let mixed = run(WindowOp::Rsi, 2, &[Some(10), Some(12), Some(11), Some(12)]);
        assert_eq!(mixed[2], Some(66_666_667));
        assert_eq!(mixed[3], Some(80 * SCALE));
        // 결측이면 처음부터 다시 모은다.
        let gap = run(
            WindowOp::Rsi,
            2,
            &[Some(1), Some(2), None, Some(3), Some(4)],
        );
        assert_eq!(gap, [None; 5]);
    }

    #[test]
    fn average_moves_by_two_over_n_plus_one() {
        let values = run(WindowOp::Ema, 3, &[Some(1), Some(2), Some(3), Some(6)]);
        assert_eq!(values, scaled(&[None, None, Some(2), Some(4)]));
        let same = run(WindowOp::Ema, 1, &[Some(5), Some(9)]);
        assert_eq!(same, scaled(&[Some(5), Some(9)]));
    }

    #[test]
    fn an_event_exactly_at_the_left_edge_is_outside() {
        // E07: 사건이 정확히 10분 전이면 빠진다.
        let mut within = Within::new(10);
        let mut close_time = 60;
        assert_eq!(
            within.peek(Some(0), 0, close_time),
            None,
            "첫 관측 앞은 모른다"
        );
        within.push(Some(1), 0, close_time);
        for _ in 0..9 {
            close_time += 60;
            assert_eq!(within.peek(Some(0), close_time - 60, close_time), Some(1));
            within.push(Some(0), close_time - 60, close_time);
        }
        close_time += 60;
        assert_eq!(within.peek(Some(0), close_time - 60, close_time), Some(0));
        // 사건 칸이 비면 다시 모름이 된다.
        assert_eq!(within.peek(None, close_time - 60, close_time), None);
    }

    #[test]
    fn history_keeps_only_what_is_needed() {
        let mut history = History::new(2);
        assert_eq!(history.get(1), None);
        for value in [Some(1), None, Some(3)] {
            history.push(value);
        }
        assert_eq!(history.get(1), Some(3));
        assert_eq!(history.get(2), None);
        assert_eq!(history.get(3), None);
        assert_eq!(history.items.len(), 2);
    }
}
