//! 관계 한 줄의 모양. 한번 만든 줄은 고치지 않는다.

/// `seller`가 `buyer`에게 판다. 둘 다 종목코드다.
///
/// 시각은 모두 Unix 초다. `known_at`부터 `hidden_at` 직전까지 보인다.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Relation {
    pub seller: String,
    pub buyer: String,
    pub contract_id: String,
    /// 해지되거나 정정으로 빠졌으면 `false`다.
    pub is_active: bool,
    pub known_at: i64,
    pub hidden_at: i64,
    /// 공시에 적힌 계약 종료일. `2026-04-01`처럼 쓴다.
    pub valid_until: String,
    pub evidence: String,
    pub source_url: String,
}

impl Relation {
    pub fn is_visible(&self, at: i64) -> bool {
        self.is_active && self.known_at <= at && at < self.hidden_at
    }
}
