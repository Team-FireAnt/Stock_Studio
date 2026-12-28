//! 거래정지 기록을 읽어, 봉이 비어 있던 이유가 거래정지인지 알려 준다.

use std::collections::HashMap;

use crate::module::Result;

const COLUMNS: [&str; 3] = ["stock.ticker", "ts", "state"];
/// 수집기는 5분마다 정지 목록을 확인해서, 실제로 정지된 때보다 그만큼 늦게 적을 수 있다.
const RECORD_DELAY_SECONDS: i64 = 5 * 60;

// ---------------------------------------------------------------------------
// 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
// ---------------------------------------------------------------------------

/// 종목마다 거래가 정지되고 풀린 기록. 기록이 없는 종목은 정지된 적이 없는 것으로 본다.
#[derive(Default)]
pub struct Halts {
    records: HashMap<String, Records>,
}

/// 정지되고 풀린 것이 기록된 시각(Unix 초).
#[derive(Default)]
struct Records {
    started_at: Vec<i64>,
    lifted_at: Vec<i64>,
}

impl Halts {
    pub fn parse(text: &str) -> Result<Self> {
        let mut lines = text.lines();
        let header = lines.next().unwrap_or_default();
        let columns = header.trim_start_matches('\u{feff}').split('\t');
        if !columns.eq(COLUMNS) {
            return Err(format!(
                "거래정지 파일의 열은 {} 순서여야 합니다.",
                COLUMNS.join(", ")
            ));
        }
        let mut halts = Self::default();
        for (index, line) in lines.enumerate() {
            halts
                .add(line)
                .map_err(|error| format!("거래정지 파일 {}행: {error}", index + 2))?;
        }
        Ok(halts)
    }

    /// `ordered_at`에 끝난 봉에서 낸 주문이 거래정지 때문에 체결되지 못했는지 본다.
    /// 다음 봉이 없으면 `next_open`은 `None`이다.
    pub fn has_blocked_order(
        &self,
        stock_code: &str,
        ordered_at: i64,
        bar_seconds: i64,
        next_open: Option<i64>,
    ) -> bool {
        // 봉이 바로 이어졌으면 거래가 멈추지 않았다.
        if next_open.is_some_and(|open| open <= ordered_at) {
            return false;
        }
        // 주문을 낸 봉의 중간에 정지됐을 수도 있어 그 봉이 시작한 때부터 본다.
        let from = ordered_at - bar_seconds;
        let until = next_open.unwrap_or(ordered_at + RECORD_DELAY_SECONDS);
        self.records.get(stock_code).is_some_and(|records| {
            records.started_at.iter().any(|&start| {
                from < start && start <= until && !records.is_lifted(start, ordered_at)
            })
        })
    }

    fn add(&mut self, line: &str) -> Result<()> {
        let cells = line.split('\t').collect::<Vec<_>>();
        let [stock_code, time, state] = cells[..] else {
            return Err("열 개수가 다릅니다.".into());
        };
        if stock_code.trim().is_empty() {
            return Err("stock.ticker가 비어 있습니다.".into());
        }
        let time = time
            .parse()
            .map_err(|_| format!("잘못된 Unix 초: {time}"))?;
        let records = self.records.entry(stock_code.into()).or_default();
        match state {
            "on" => records.started_at.push(time),
            "off" => records.lifted_at.push(time),
            _ => return Err(format!("state에는 on 또는 off가 필요합니다: {state}")),
        }
        Ok(())
    }
}

impl Records {
    /// `start`에 시작한 정지가 `time`까지 풀렸는지 본다.
    fn is_lifted(&self, start: i64, time: i64) -> bool {
        self.lifted_at
            .iter()
            .any(|&lifted| start <= lifted && lifted <= time)
    }
}
