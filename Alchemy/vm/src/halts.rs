//! 거래정지 기록이다. 봉이 비어 있던 까닭이 거래정지인지 알려 준다(명세 5.6).

use std::collections::HashMap;

const COLUMNS: [&str; 3] = ["stock.ticker", "ts", "state"];
/// 수집기는 5분마다 정지 목록을 확인하므로, 실제로 정지된 때보다 그만큼 늦게 적힐 수 있다.
const RECORD_DELAY_SECONDS: i64 = 5 * 60;

/// 종목마다 거래가 정지되고 풀린 기록. 기록이 없는 종목은 정지된 적이 없는 것으로 본다.
#[derive(Debug, Default)]
pub struct Halts {
    records: HashMap<Box<str>, Records>,
}

/// 정지되고 풀린 것이 기록된 시각(Unix 초).
#[derive(Debug, Default)]
struct Records {
    started_at: Vec<i64>,
    lifted_at: Vec<i64>,
}

impl Halts {
    pub fn parse(text: &str) -> Result<Self, String> {
        let mut lines = text.lines();
        let header = lines.next().unwrap_or_default();
        if !header
            .trim_start_matches('\u{feff}')
            .split('\t')
            .eq(COLUMNS)
        {
            return Err(format!(
                "거래정지 파일의 첫 줄은 {} 순서로 탭을 넣어 적어야 합니다.",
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

    fn add(&mut self, line: &str) -> Result<(), String> {
        let cells = line.split('\t').collect::<Vec<_>>();
        let [stock, time, state] = cells[..] else {
            return Err("열이 세 개여야 합니다.".into());
        };
        if stock.trim().is_empty() {
            return Err("stock.ticker가 비어 있습니다.".into());
        }
        let time = time
            .parse()
            .map_err(|_| format!("ts는 Unix 초로 적어야 합니다: {time}"))?;
        let records = self.records.entry(stock.into()).or_default();
        match state {
            "on" => records.started_at.push(time),
            "off" => records.lifted_at.push(time),
            _ => return Err(format!("state는 on 또는 off여야 합니다: {state}")),
        }
        Ok(())
    }

    /// 마지막 봉(`last_open`~`last_close`) 뒤로 기다리던 주문이 거래정지 때문에 체결되지 못했는지 본다.
    /// 다음 봉이 없으면 `next_open`은 `None`이다.
    pub fn blocks_order(
        &self,
        stock: &str,
        last_open: i64,
        last_close: i64,
        next_open: Option<i64>,
    ) -> bool {
        // 봉이 바로 이어졌으면 거래가 멈추지 않았다.
        if next_open.is_some_and(|open| open <= last_close) {
            return false;
        }
        let until = next_open.unwrap_or(last_close + RECORD_DELAY_SECONDS);
        // 봉의 중간에 정지됐을 수도 있어 마지막 봉이 시작한 뒤부터 본다.
        self.records.get(stock).is_some_and(|records| {
            records.started_at.iter().any(|&start| {
                last_open < start && start <= until && !records.is_lifted(start, last_close)
            })
        })
    }
}

impl Records {
    /// `start`에 시작한 정지가 `time`까지 풀렸는지 본다.
    fn is_lifted(&self, start: i64, time: i64) -> bool {
        self.lifted_at
            .iter()
            .any(|&lifted| (start..=time).contains(&lifted))
    }
}
