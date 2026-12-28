import type { Epoch, Trade } from '../api/types';
import { hms, kst, mdhm, won } from '../format';

/** 판 방법. 서버가 쓰는 한 줄 요약과 같은 낱말을 쓴다 */
export const EXIT: Record<Trade['exit'], string> = {
  take_profit: '익절',
  stop_loss: '손절',
  max_hold: '보유 시간 지남',
  sell: '매도 조건',
  open: '보유 중',
};

const tenth = new Intl.NumberFormat('ko-KR', { minimumFractionDigits: 1, maximumFractionDigits: 1 });

/** 여러 호가에 걸쳐 체결되면 평균 가격에 소수가 생긴다. 그때만 한 자리를 더 적는다 */
export const averagePrice = (v: number | null) => (v !== null && !Number.isInteger(v) ? `${tenth.format(v)}원` : won(v));

/** 거래 시각을 적는 법. 모두 같은 날이면 날짜가 도움이 안 되므로 그 자리에 초를 적는다 */
export function clockFor(trades: readonly Trade[]): (t: Epoch) => string {
  const days = new Set(trades.flatMap((t) => [t.buy_t, t.sell_t ?? t.buy_t]).map((t) => kst(t).day));
  return days.size > 1 ? mdhm : hms;
}
