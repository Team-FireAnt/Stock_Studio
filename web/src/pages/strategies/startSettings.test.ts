import { describe, expect, it } from 'vitest';
import { startRequestOf, startTroubleOf, USUAL } from './startSettings';

const FILLED = { ...USUAL, symbols: ['095610', '042700'], leader: '000660' };

describe('켤 때 적는 것', () => {
  it('종목을 고르지 않았거나 10개가 넘으면 켤 수 없다', () => {
    expect(startTroubleOf(USUAL, false)).toEqual({ symbols: '종목을 골라 주세요.' });
    expect(startTroubleOf({ ...USUAL, symbols: Array.from({ length: 11 }, (_, i) => String(i)) }, false).symbols).toContain('10개까지');
    expect(startTroubleOf(FILLED, true)).toEqual({});
  });

  it('기준 종목은 코드가 leader 를 쓸 때만 있어야 한다', () => {
    expect(startTroubleOf({ ...FILLED, leader: null }, true).leader).toBe('기준 종목을 골라 주세요.');
    expect(startTroubleOf({ ...FILLED, leader: null }, false)).toEqual({});
  });

  it('돈과 수수료, 세금은 서버가 받는 범위여야 한다', () => {
    expect(Object.keys(startTroubleOf({ ...FILLED, cash: null, fee: 2, tax: -1 }, false))).toEqual(['cash', 'fee', 'tax']);
    expect(startTroubleOf({ ...FILLED, cash: 99_999 }, false).cash).toBeDefined();
  });

  it('서버에는 기간 없이 보내고, 기준 종목을 쓰지 않는 코드면 leader 를 null 로 보낸다', () => {
    expect(startRequestOf(FILLED, 'buy(1주)', true)).toEqual({
      source: 'buy(1주)', codes: ['095610', '042700'], leader: '000660', cash: 10_000_000, fee_pct: 0.015, tax_pct: 0.2,
    });
    expect(startRequestOf({ ...FILLED, cash: 1_000_000.9 }, 's', false)).toMatchObject({ leader: null, cash: 1_000_000 });
  });
});
