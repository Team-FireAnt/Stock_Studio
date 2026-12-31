import { expect, it } from 'vitest';
import type { Order } from '../api/types';
import { awaiting, conditionOf, newestFirst, reasonOf, slippageOf, stateOf } from './orders';

it('주문은 최신부터, 같은 초에 냈으면 나중 번호부터 놓는다. 받은 목록은 그대로 둔다', () => {
  const orders = [{ id: 1, t: 10 }, { id: 2, t: 30 }, { id: 3, t: 30 }, { id: 9, t: 20 }] as Order[];
  expect(newestFirst(orders).map((o) => o.id)).toEqual([3, 2, 9, 1]);
  expect(orders.map((o) => o.id)).toEqual([1, 2, 3, 9]);
});

it('주문을 낸 까닭을 거래 목록과 같은 낱말로 적는다', () => {
  expect(reasonOf({ origin: 'strategy', side: 'buy', trigger: null })).toBe('매수 조건');
  expect(reasonOf({ origin: 'strategy', side: 'sell', trigger: null })).toBe('매도 조건');
  expect(reasonOf({ origin: 'stop_loss', side: 'sell', trigger: null })).toBe('손절');
  expect(reasonOf({ origin: 'manual', side: 'sell', trigger: null })).toBe('직접 주문');
  expect(reasonOf({ origin: 'manual', side: 'sell', trigger: { price: 100, when: 'below', t: null } })).toBe('조건주문');
});

it('조건주문은 조건이 맞을 때까지만 조건 대기다', () => {
  const waiting = { price: 1_200_000, when: 'above', t: null } as const;
  expect(conditionOf(waiting)).toBe('1,200,000원까지 오르면');
  expect(conditionOf({ price: 900, when: 'below' })).toBe('900원까지 내리면');
  expect(stateOf({ status: 'open', trigger: waiting })).toBe('조건 대기');
  expect(stateOf({ status: 'open', trigger: { ...waiting, t: 5 } })).toBe('기다리는 중');
  expect(stateOf({ status: 'open', trigger: null })).toBe('기다리는 중');
  // 조건이 맞기 전에 거둔 주문
  expect(stateOf({ status: 'cancelled', trigger: waiting })).toBe('취소');
  expect(awaiting({ status: 'cancelled', trigger: waiting })).toBe(false);
});

it('신호 가격과 체결 가격의 차이는 체결된 수량으로 평균 낸다', () => {
  const sold = (filled: number, signal_price: number | null, avg_price: number | null) =>
    ({ filled, signal_price, avg_price }) as Order;
  // (100×3 + 200×1) / 4 = 125, (99×3 + 199×1) / 4 = 124, 124 / 125 = −0.8%
  const slip = slippageOf([sold(3, 100, 99), sold(1, 200, 199), sold(0, 999, null), sold(5, null, 50)])!;
  expect([slip.signal, slip.got]).toEqual([125, 124]);
  expect(slip.pct).toBeCloseTo(-0.8);
  expect(slippageOf([sold(0, 100, null)])).toBeNull();
});
