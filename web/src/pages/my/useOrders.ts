import { useEffect, useState } from 'react';
import { useApi } from '../../api/client';
import { useChannel } from '../../api/live';
import type { Order } from '../../api/types';

/** 한 번에 읽는 가장 많은 주문. 그보다 오래됐어도 아직 기다리는 주문은 함께 온다 */
export const MOST = 500;
/** 다시 읽는 간격(ms). 계좌의 주문에는 실시간 채널이 없다. 기다리는 주문이 있으면 자주 읽는다 */
const OFTEN = 1_000;
const SELDOM = 5_000;

/** 모의 계좌의 주문 전부. 직접 낸 것과 전략이 낸 것이 함께 있고 최신 것부터 온다 */
export function useOrders() {
  const [waiting, setWaiting] = useState(false);
  const orders = useApi<Order[]>(`/orders?limit=${MOST}`, { every: waiting ? OFTEN : SELDOM });
  useChannel('alerts', orders.reload); // 체결되거나 취소되면 알림이 온다
  const open = orders.data?.some((o) => o.status === 'open') ?? false;
  useEffect(() => setWaiting(open), [open]);
  return orders;
}
