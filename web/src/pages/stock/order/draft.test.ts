import { describe, expect, it } from 'vitest';
import { pickPrice, startAt, type Draft } from './draft';

const NEW: Draft = {
  mode: 'normal', action: 'sell', kind: 'market', price: 165_100, quantity: 3, trigger: null, when: null, change: null,
};

describe('처음에 적혀 있는 지정가', () => {
  it('중간가로 체결된 가격이면 가까운 호가다', () => {
    expect([1_180_500, 1_180_000, 165_150, null].map(startAt)).toEqual([1_181_000, 1_180_000, 165_200, null]);
  });
});

describe('호가창에서 누른 가격', () => {
  it('새 주문의 지정가가 된다', () => {
    expect(pickPrice(NEW, 165_500)).toEqual({ price: 165_500, kind: 'limit' });
  });
  it('정정 칸이 열려 있으면 그 주문에 들어가고, 적던 새 주문은 그대로다', () => {
    const change = { id: 7, kind: 'market' as const, price: 166_600, quantity: 2, trigger: 167_000, when: 'above' as const };
    expect(pickPrice({ ...NEW, action: 'change', change }, 165_500)).toEqual({ change: { ...change, price: 165_500, kind: 'limit' } });
  });
  it('기다리는 주문만 보고 있으면 가격이 보이는 매수로 간다', () => {
    expect(pickPrice({ ...NEW, action: 'change' }, 165_500)).toEqual({ price: 165_500, kind: 'limit', action: 'buy' });
  });
});
