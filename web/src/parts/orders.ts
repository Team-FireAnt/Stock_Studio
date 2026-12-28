import type { Order, OrderStatus, Side, Trigger } from '../api/types';
import { won } from '../format';
import { EXIT } from './trades';

export const SIDE: Record<Side, string> = { buy: '매수', sell: '매도' };

/** 조건이 맞기를 기다리는 조건주문인지. 아직 시장에 나가지 않아서 돈도 주식도 묶지 않는다 */
export const awaiting = ({ status, trigger }: Pick<Order, 'status' | 'trigger'>) =>
  status === 'open' && trigger?.t === null;

/** 조건을 말로. "1,200,000원까지 오르면" */
export const conditionOf = ({ price, when }: Trigger) => `${won(price)}까지 ${when === 'above' ? '오르면' : '내리면'}`;

/** 주문을 낸 까닭. 판 까닭은 거래 목록의 판 방법과 같은 낱말을 쓴다 */
export function reasonOf({ origin, side, trigger }: Pick<Order, 'origin' | 'side' | 'trigger'>): string {
  if (origin === 'manual') return trigger ? '조건주문' : '직접 주문';
  if (origin === 'strategy') return side === 'buy' ? '매수 조건' : EXIT.sell;
  return EXIT[origin];
}

const STATUS: Record<OrderStatus, string> = {
  open: '기다리는 중',
  filled: '체결',
  partial: '일부 체결',
  cancelled: '취소',
  rejected: '막힘',
};

/** 주문의 상태를 말로. 조건을 기다리는 것과 체결을 기다리는 것을 가른다 */
export const stateOf = (order: Pick<Order, 'status' | 'trigger'>) => (awaiting(order) ? '조건 대기' : STATUS[order.status]);

/** 최신 주문부터. 같은 초에 낸 주문은 나중 번호가 위다 */
export const newestFirst = (orders: readonly Order[]) => [...orders].sort((a, b) => b.t - a.t || b.id - a.id);

/** 주문을 내기로 한 순간의 가격과 실제로 체결된 가격. 여러 주문이면 체결된 수량으로 평균 낸다. 체결된 전략 주문이 없으면 null */
export function slippageOf(orders: readonly Order[]): { signal: number; got: number; pct: number } | null {
  let [quantity, signal, got] = [0, 0, 0];
  for (const o of orders) {
    if (!o.filled || o.signal_price === null || o.avg_price === null) continue;
    quantity += o.filled;
    signal += o.signal_price * o.filled;
    got += o.avg_price * o.filled;
  }
  return quantity ? { signal: signal / quantity, got: got / quantity, pct: (got / signal - 1) * 100 } : null;
}
