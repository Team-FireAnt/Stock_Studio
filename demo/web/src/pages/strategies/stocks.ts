import type { Card, StrategySymbol } from '../../api/types';

/** 전략이 쓰는 종목과 봉의 길이 */
export interface Stocks {
  symbols: readonly StrategySymbol[];
  /** 분 */
  interval: number;
}

/** 코드가 종목을 정하지 않아서 차트에 띄운 종목을 따라가는지. 정한 코드에는 고칠 수 있는 종목 이름이 있다 */
export function followsChart(cards: readonly Card[]): boolean {
  const stocks = cards.filter((c) => c.section === 'stocks');
  return stocks.length > 0 && stocks.every((c) => c.parts.every((p) => typeof p === 'string'));
}

/**
 * 차트 자리마다 돌려 볼 종목들. 자리가 둘이면 조건을 보는 종목과 사고파는 종목을 나란히 놓고,
 * 한쪽만 있으면 첫 종목과 나머지로 나눈다.
 */
export function slotsOf(symbols: readonly StrategySymbol[], room: number): StrategySymbol[][] {
  if (symbols.length === 0) return [];
  if (room < 2 || symbols.length === 1) return [[...symbols]];
  const watch = symbols.filter((s) => s.role === 'watch');
  const trade = symbols.filter((s) => s.role === 'trade');
  return watch.length && trade.length ? [watch, trade] : [symbols.slice(0, 1), symbols.slice(1)];
}
