//! 소스와 저장 모듈에 똑같이 적용하는 한도다. 숫자를 바꾸면 명세 13.1과 시험도 함께 바꾼다.

/// 지표 노드(이동창, 교차, WITHIN)의 최대 개수.
pub const MAX_INDICATORS: usize = 100;
/// 한 번에 주문할 수 있는 고정 수량.
pub const MAX_ORDER_SHARES: i64 = 10_000;
/// 손절의 최댓값 30%. 비율은 백만 배 한 정수다.
pub const MAX_STOP_LOSS: i64 = 300_000;
/// 식과 블록의 깊이.
pub const MAX_DEPTH: usize = 256;
/// `stdev`의 가장 작은 창.
pub const MIN_STDEV_WINDOW: u16 = 2;
/// 지표 하나의 기간과 이력 첨자의 최댓값(봉 수). 분 단위 인자에는 적용하지 않는다(R12).
pub const MAX_LOOKBACK_BARS: u16 = 10_000;
/// 중첩 식까지 합산한 준비 봉 수는 개별 지표와 같은 상한을 쓴다(R22).
pub const MAX_WARMUP_BARS: u32 = MAX_LOOKBACK_BARS as u32;
/// 한 종목을 전량 청산할 때까지 허용하는 매수 주문 수. 적지 않으면 1이다(R14).
pub const MAX_BUYS: u32 = 10;
