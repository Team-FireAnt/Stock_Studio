import { describe, expect, it } from 'vitest';
import type { Order, OrderStatus } from '../../api/types';
import { kstEpoch } from '../../format';
import { countOrders, daysOf, pickOrders, showOf } from './orderFilter';

const order = (id: number, day: string, status: OrderStatus, time = '10:00') =>
  ({ id, status, t: kstEpoch(day, time) }) as Order;
const ORDERS = [
  order(6, '2026-12-24', 'open'),
  order(5, '2026-12-24', 'rejected'),
  order(4, '2026-12-24', 'partial'),
  order(3, '2026-12-23', 'cancelled'),
  order(2, '2026-12-23', 'filled'),
  order(1, '2026-12-23', 'filled', '00:00'), // 한국 시간으로 그날의 첫 순간
];
const ids = (orders: Order[]) => orders.map((o) => o.id);

describe('주문 거르기', () => {
  it('일부 체결은 체결에, 취소와 막힘은 한 갈래에 넣는다', () => {
    expect(ids(pickOrders(ORDERS, { show: 'filled', day: '' }))).toEqual([4, 2, 1]);
    expect(ids(pickOrders(ORDERS, { show: 'stopped', day: '' }))).toEqual([5, 3]);
    expect(ids(pickOrders(ORDERS, { show: 'open', day: '' }))).toEqual([6]);
  });
  it('날은 한국 시간으로 가른다', () => {
    expect(ids(pickOrders(ORDERS, { show: 'all', day: '2026-12-23' }))).toEqual([3, 2, 1]);
    expect(daysOf(ORDERS)).toEqual(['2026-12-24', '2026-12-23']);
  });
  it('고른 날의 수를 갈래마다 센다', () => {
    expect(countOrders(ORDERS, '2026-12-23')).toEqual({ all: 3, open: 0, filled: 2, stopped: 1 });
    expect(countOrders(ORDERS, '')).toEqual({ all: 6, open: 1, filled: 3, stopped: 2 });
  });
  it('주소의 모르는 갈래는 전체로 본다', () => {
    expect([showOf('open'), showOf('x'), showOf(null)]).toEqual(['open', 'all', 'all']);
  });
});
