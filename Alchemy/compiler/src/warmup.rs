//! 보려는 첫 봉 앞에 미리 넣을 봉의 수를 센다(결정 R22). 브라우저와 서버가 같은 수를 쓴다.

use alchemy_module::limits::MAX_WARMUP_BARS;
use alchemy_module::{Module, Node, WindowOp};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Warmup {
    pub bars: u32,
    /// 세어 본 수가 상한을 넘어 잘렸는지.
    pub is_capped: bool,
    /// 하루마다 새로 시작하는 값을 읽는지. 읽으면 그날의 첫 봉부터 넣어야 한다.
    pub from_day_start: bool,
}

pub fn count_warmup(module: &Module) -> Warmup {
    let mut needed: Vec<u64> = Vec::with_capacity(module.nodes.len());
    for node in &module.nodes {
        let input = node
            .operands()
            .into_iter()
            .flatten()
            .map(|operand| needed[operand])
            .max()
            .unwrap_or(0);
        needed.push(match *node {
            Node::Lag(_, bars) => input + u64::from(bars),
            Node::Window(op, _, size) => input + count_window(op, u64::from(size)),
            Node::Cross(..) => input + 1,
            Node::Within(_, minutes) => u64::from(minutes.div_ceil(module.minutes)),
            _ => input,
        });
    }
    // 모든 노드는 어느 출력엔가 쓰인다. 그래서 출력을 따로 돌지 않아도 가장 큰 값이 같다.
    let bars = needed.into_iter().max().unwrap_or(0);
    let limit = u64::from(MAX_WARMUP_BARS);
    Warmup {
        bars: bars.min(limit) as u32,
        is_capped: bars > limit,
        from_day_start: module
            .fields()
            .into_iter()
            .any(|field| field.restarts_every_day()),
    }
}

fn count_window(op: WindowOp, size: u64) -> u64 {
    match op {
        // 앞의 값을 이어받는 지표는 처음 평균의 영향이 줄어들 만큼 더 넣는다.
        WindowOp::Ema => 4 * size,
        WindowOp::Rsi => 8 * size,
        WindowOp::Sma | WindowOp::Highest | WindowOp::Lowest | WindowOp::Stdev => size - 1,
    }
}
