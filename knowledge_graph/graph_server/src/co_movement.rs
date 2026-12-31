//! 공급 관계가 있는 두 회사가 함께 움직인 정도. 화면에 줄 답에서만 쓴다.
//!
//! 표는 `knowledge_graph/co_movement/`가 한 달에 한 번 더한다.

use std::collections::{BTreeMap, HashMap};

/// 한 짝의 한 달. `started_on`은 `2026-12-01`처럼 쓰고 시각은 Unix 초다.
pub struct CoMovementLine {
    pub started_on: String,
    pub window_days: i32,
    pub threshold: f64,
    pub known_at: i64,
    pub seller: String,
    pub buyer: String,
    /// `None`이면 안 비슷한 것이 아니라 모르는 것이다.
    pub score: Option<f64>,
    pub when_buyer_rose: RiseDays,
    pub when_seller_rose: RiseDays,
}

/// 한쪽이 3% 이상 오른 날. `hits`는 상대도 시장 평균보다 더 오른 날이고
/// `misses`는 그러지 못한 날이다. 날짜는 `20261201`처럼 숫자로 둔다. 글자로
/// 두면 하루에 메모리를 여덟 배쯤 쓴다.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct RiseDays {
    pub hits: Vec<i32>,
    pub misses: Vec<i32>,
}

/// 한 달 동안 쓰는 점수 전부.
pub struct Month {
    pub started_on: String,
    pub window_days: i32,
    pub threshold: f64,
    known_at: i64,
    pairs: HashMap<(String, String), PairScore>,
}

pub struct PairScore {
    pub score: Option<f64>,
    pub when_buyer_rose: RiseDays,
    pub when_seller_rose: RiseDays,
}

impl Month {
    /// 그달에 점수를 매기지 않은 짝이면 `None`이다.
    pub fn find_pair(&self, seller: &str, buyer: &str) -> Option<&PairScore> {
        self.pairs.get(&(seller.to_string(), buyer.to_string()))
    }
}

/// 날짜 순서다.
#[derive(Default)]
pub struct CoMovements {
    months: Vec<Month>,
}

impl CoMovements {
    pub fn new(lines: impl IntoIterator<Item = CoMovementLine>) -> Self {
        let mut months: BTreeMap<String, Month> = BTreeMap::new();
        for line in lines {
            let month = months
                .entry(line.started_on.clone())
                .or_insert_with(|| Month {
                    started_on: line.started_on,
                    window_days: line.window_days,
                    threshold: line.threshold,
                    known_at: line.known_at,
                    pairs: HashMap::new(),
                });
            month.pairs.insert(
                (line.seller, line.buyer),
                PairScore {
                    score: line.score,
                    when_buyer_rose: line.when_buyer_rose,
                    when_seller_rose: line.when_seller_rose,
                },
            );
        }
        Self {
            months: months.into_values().collect(),
        }
    }

    /// `at`까지 알려진 달 중 가장 나중 달. 없으면 `None`이다.
    pub fn find_month(&self, at: i64) -> Option<&Month> {
        self.months.iter().rev().find(|month| month.known_at <= at)
    }
}
