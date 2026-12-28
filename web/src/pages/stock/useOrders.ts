import { useEffect, useMemo, useState } from 'react';
import { useApi } from '../../api/client';
import { useChannel } from '../../api/live';
import type { Order } from '../../api/types';
import { useAccount } from '../../state/account';
import { cashToOrder } from './order';

/** 최근 주문과, 그보다 오래됐어도 아직 기다리는 주문 */
const RECENT = '/orders?limit=100';
/** 기다리는 주문이 있는 동안 다시 읽는 간격(ms). 손으로 낸 주문에는 실시간 채널이 없다 */
const WATCHING = 1_000;

/** 모의 계좌의 주문. 체결되거나 취소되면 알림이 오므로 그때도 다시 읽는다 */
export function useOrders(symbol: string) {
  const [busy, setBusy] = useState(false);
  const { data, error, reload } = useApi<Order[]>(RECENT, { every: busy ? WATCHING : undefined });
  useChannel('alerts', reload);
  const open = data?.some((o) => o.status === 'open') ?? false;
  useEffect(() => setBusy(open), [open]);

  const mine = useMemo(() => (data ?? []).filter((o) => o.symbol === symbol), [data, symbol]);
  // 차트는 새 배열을 받으면 다시 계산하므로, 체결된 것이 바뀌었을 때만 새 배열을 준다
  const key = mine.map((o) => `${o.id} ${o.filled}`).join();
  const filled = useMemo(() => mine.filter((o) => o.filled > 0), [key]);
  return { all: data, mine, filled, error, reload };
}

/** 주문 가능 금액. 주문 창 밖에서도 같은 금액을 보여 준다. 아직 모르면 undefined */
export function useCashToOrder(): number | undefined {
  const account = useAccount().data;
  const orders = useApi<Order[]>(RECENT);
  useChannel('alerts', orders.reload);
  return account && orders.data && cashToOrder(account, orders.data);
}
