import type { Trade } from '../../api/types';

export type Outcome = 'all' | 'won' | 'lost';
export interface TradeFilter {
  outcome: Outcome;
  /** 판 방법. 비우면 모두 */
  exit: Trade['exit'] | '';
}
export const EVERY_TRADE: TradeFilter = { outcome: 'all', exit: '' };

/** 번 거래와 잃은 거래. 서버의 "이긴 비율"과 같게 아직 팔지 않은 거래는 어느 쪽도 아니다 */
export const isWon = (t: Trade) => t.exit !== 'open' && t.pnl > 0;
export const isLost = (t: Trade) => t.exit !== 'open' && t.pnl < 0;

const inOutcome = (t: Trade, outcome: Outcome) => outcome === 'all' || (outcome === 'won' ? isWon(t) : isLost(t));

export const pickTrades = (trades: readonly Trade[], { outcome, exit }: TradeFilter) =>
  trades.filter((t) => inOutcome(t, outcome) && (exit === '' || t.exit === exit));

/** 가장 크게 잃은 거래. 잃은 거래가 없으면 undefined */
export const worstOf = (trades: readonly Trade[]): Trade | undefined =>
  trades.filter(isLost).sort((a, b) => a.pnl_pct - b.pnl_pct)[0];
