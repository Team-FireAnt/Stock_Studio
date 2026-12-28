import { describe, expect, it } from 'vitest';
import type { Account, Order, Position, RunEvent, Trade } from '../../api/types';
import { earnedBy, holdingsOf, profitsOf } from './profits';

const event = (seq: number, kind: RunEvent['kind'], order_id: number) =>
  ({ seq, t: 0, kind, symbol: 'B', text: '', level: 'info', order_id }) satisfies RunEvent;

it('여러 전략이 함께 쓰는 계좌에서 이 실행이 산 종목과 번 돈만 고른다', () => {
  const position = (symbol: string, run_id: number | null, pnl: number) => ({ symbol, run_id, pnl }) as Position;
  const positions = [position('A', 4, -1815), position('B', 6, 482), position('A', null, 900), position('C', 4, 300)];
  const run = { id: 4, trades: [{ pnl: 1000 }, { pnl: -2464 }] as Trade[], account: { positions } as Account };
  expect(holdingsOf(run).map((p) => p.symbol)).toEqual(['A', 'C']);
  expect(earnedBy(run)).toBe(-2979); // 1000 - 2464 - 1815 + 300
  expect(earnedBy({ ...run, id: 9, trades: [] })).toBe(0);
});

describe('사건 옆에 적을 손익', () => {
  const fill = (seq: number, order_id: number) => event(seq, 'fill', order_id);
  const order = (id: number, pnl: number | null) => ({ id, pnl }) as Order;

  it('나눠 판 주문은 다 더한 손익이라 마지막 체결에만 붙인다', () => {
    const events = [fill(1, 10), event(2, 'order', 11), fill(3, 11), fill(4, 11)];
    expect([...profitsOf(events, [order(10, null), order(11, -300)])]).toEqual([[4, -300]]);
  });

  it('아직 체결되지 않은 주문과 산 주문에는 붙이지 않는다', () => {
    const events = [event(1, 'order', 5), fill(2, 6)];
    expect(profitsOf(events, [order(5, 100), order(6, null)]).size).toBe(0);
  });
});
