import type { Order, OrderStatus } from '../../api/types';
import { kst } from '../../format';

/** 주문을 거르는 갈래 */
export const SHOWS = ['all', 'open', 'filled', 'stopped'] as const;
export type Show = (typeof SHOWS)[number];

/** 일부만 체결된 주문은 주식이 오갔으므로 체결로 본다 */
const GROUP: Record<OrderStatus, Exclude<Show, 'all'>> = {
  open: 'open', filled: 'filled', partial: 'filled', cancelled: 'stopped', rejected: 'stopped',
};

/** 주소에 적힌 갈래. 모르는 말이면 전체를 보여 준다 */
export const showOf = (text: string | null): Show => SHOWS.find((s) => s === text) ?? 'all';

export interface OrderFilter {
  show: Show;
  /** "2026-12-24". 비우면 모든 날 */
  day: string;
}
const onDay = (day: string) => (o: Order) => !day || kst(o.t).day === day;

export const pickOrders = (orders: readonly Order[], { show, day }: OrderFilter) =>
  orders.filter((o) => onDay(day)(o) && (show === 'all' || GROUP[o.status] === show));

/** 고른 날의 갈래마다 몇 건인지 */
export function countOrders(orders: readonly Order[], day: string): Record<Show, number> {
  const count = { all: 0, open: 0, filled: 0, stopped: 0 };
  for (const o of orders.filter(onDay(day))) {
    count.all += 1;
    count[GROUP[o.status]] += 1;
  }
  return count;
}

/** 주문이 있는 날. 최근 날부터 */
export const daysOf = (orders: readonly Order[]) => [...new Set(orders.map((o) => kst(o.t).day))].sort().reverse();
