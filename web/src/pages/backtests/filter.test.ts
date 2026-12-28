import { describe, expect, it } from 'vitest';
import type { Trade } from '../../api/types';
import { pickTrades, worstOf } from './filter';

const trade = (no: number, exit: Trade['exit'], pnl: number, pnl_pct: number) => ({ no, exit, pnl, pnl_pct }) as Trade;
const trades = [
  trade(1, 'take_profit', 43_209, 2.69),
  trade(2, 'stop_loss', -9_166, -1.86), // 금액은 작아도 비율로는 가장 크게 잃었다
  trade(3, 'stop_loss', -27_931, -1.61),
  trade(4, 'max_hold', 0, 0),
  trade(5, 'open', -50_000, -5),
];
const numbers = (outcome: 'all' | 'won' | 'lost', exit: Trade['exit'] | '' = '') =>
  pickTrades(trades, { outcome, exit }).map((t) => t.no);

describe('거래 고르기', () => {
  it('본전과 아직 팔지 않은 거래는 번 거래도 잃은 거래도 아니다', () => {
    expect(numbers('all')).toEqual([1, 2, 3, 4, 5]);
    expect(numbers('won')).toEqual([1]);
    expect(numbers('lost')).toEqual([2, 3]);
  });
  it('판 방법을 함께 고른다', () => {
    expect(numbers('all', 'stop_loss')).toEqual([2, 3]);
    expect(numbers('won', 'stop_loss')).toEqual([]);
    expect(numbers('all', 'open')).toEqual([5]);
  });
  it('가장 크게 잃은 거래는 끝난 거래 가운데 비율로 고른다', () => {
    expect(worstOf(trades)?.no).toBe(2);
    expect(worstOf([trades[0]!])).toBeUndefined();
  });
});
