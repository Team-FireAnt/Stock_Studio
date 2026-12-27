import { describe, expect, it } from 'vitest';
import type { Position } from '../../api/types';
import { estimateSale, sharesOf, splitGain } from './holdings';

/** 산 값에 수수료 0.015%, 판 값에서 수수료 0.015%와 세금 0.2%를 뺀 보유 종목. 서버처럼 원 미만은 버린다 */
function bought(symbol: string, quantity: number, paid: number, price: number, rest: Partial<Position> = {}): Position {
  const cost = paid * quantity + Math.floor(paid * quantity * 0.00015);
  const now = price * quantity;
  const value = now - Math.floor(now * 0.00015) - Math.floor(now * 0.002);
  return {
    symbol, name: symbol, quantity, avg_price: paid, price, value, pnl: value - cost, pnl_pct: ((value - cost) / cost) * 100,
    run_id: null, run_name: '직접 주문', opened_at: 0, ...rest,
  };
}

describe('splitGain', () => {
  it('총 손익에서 갖고 있는 주식의 손익을 빼면 이미 판 손익이다', () => {
    const positions = [bought('A', 10, 1_000, 1_100), bought('B', 5, 2_000, 1_900)];
    const held = positions[0]!.pnl + positions[1]!.pnl;
    expect(splitGain({ pnl: 3_000, positions })).toEqual({ held, sold: 3_000 - held });
  });
  it('갖고 있는 것이 없으면 모두 이미 판 손익이다', () => {
    expect(splitGain({ pnl: -500, positions: [] })).toEqual({ held: 0, sold: -500 });
  });
});

describe('sharesOf', () => {
  it('같은 종목은 더하고 큰 것부터 놓는다', () => {
    const at = (symbol: string, value: number, run_id: number | null) => ({ ...bought(symbol, 1, 1, 1), value, run_id });
    const found = sharesOf({ equity: 1_000, positions: [at('A', 100, null), at('B', 250, 3), at('A', 200, 7)] });
    expect(found.map((s) => [s.symbol, s.value, s.pct])).toEqual([['A', 300, 30], ['B', 250, 25]]);
  });
});

describe('estimateSale', () => {
  it('모두 지금 가격에 팔면 계좌의 평가 금액과 손익이 나온다', () => {
    const p = bought('A', 12, 31_000, 30_950);
    expect(estimateSale([p], 'A', 12, 30_950)).toEqual({ received: p.value, costs: 371_400 - p.value, gain: p.pnl });
  });
  it('직접 산 것부터, 그다음 먼저 산 것부터 판다', () => {
    const early = bought('A', 10, 1_000, 2_000, { run_id: 1, opened_at: 10 });
    const late = bought('A', 10, 3_000, 2_000, { run_id: 2, opened_at: 20 });
    const byHand = bought('A', 10, 2_000, 2_000, { opened_at: 30 });
    const mine = [late, early, byHand];
    const gain = (quantity: number) => estimateSale(mine, 'A', quantity, 2_000).gain;
    expect(gain(10)).toBeCloseTo(byHand.pnl, -1);
    expect(gain(20)).toBeCloseTo(byHand.pnl + early.pnl, -1);
    expect(gain(30)).toBeCloseTo(byHand.pnl + early.pnl + late.pnl, -1);
  });
  it('가격을 모르면 0 이다', () => {
    expect(estimateSale([bought('A', 1, 100, 0)], 'A', 1, 0).received).toBe(0);
  });
});
