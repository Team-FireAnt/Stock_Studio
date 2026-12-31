import type { Trade } from '../../api/types';

export type Outcome = 'all' | 'won' | 'lost';
export interface TradeFilter {
  outcome: Outcome;
  /** 판 방법. 비우면 모두 */
  exit: Trade['exit'] | '';
  /** 종목 코드. 비우면 모두 */
  symbol: string;
}
export const EVERY_TRADE: TradeFilter = { outcome: 'all', exit: '', symbol: '' };

/** 번 거래와 잃은 거래. 서버의 "이긴 비율"과 같게 아직 팔지 않은 거래는 어느 쪽도 아니다 */
export const isWon = (t: Trade) => t.exit !== 'open' && t.pnl > 0;
export const isLost = (t: Trade) => t.exit !== 'open' && t.pnl < 0;

const inOutcome = (t: Trade, outcome: Outcome) => outcome === 'all' || (outcome === 'won' ? isWon(t) : isLost(t));

export const pickTrades = (trades: readonly Trade[], { outcome, exit, symbol }: TradeFilter) =>
  trades.filter((t) => inOutcome(t, outcome) && (exit === '' || t.exit === exit) && (symbol === '' || t.symbol === symbol));

/** 거래한 종목들. 처음 산 순서이고, count 는 그 종목을 거래한 횟수다 */
export function stocksIn(trades: readonly Trade[]): { symbol: string; name: string; count: number }[] {
  const found = new Map<string, { symbol: string; name: string; count: number }>();
  for (const { symbol, name } of [...trades].sort((a, b) => a.buy_t - b.buy_t)) {
    const stock = found.get(symbol) ?? { symbol, name, count: 0 };
    stock.count += 1;
    found.set(symbol, stock);
  }
  return [...found.values()];
}

/** 가장 크게 잃은 거래. 잃은 거래가 없으면 undefined */
export const worstOf = (trades: readonly Trade[]): Trade | undefined =>
  trades.filter(isLost).sort((a, b) => a.pnl_pct - b.pnl_pct)[0];
