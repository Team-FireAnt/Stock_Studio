import { useMemo, useState } from 'react';
import { useApi } from '../../api/client';
import { useChannel } from '../../api/live';
import type { TradeTick } from '../../api/types';
import { joinTicks } from '../../parts/ticks';

const SHOWN = 100;

/** 최근 체결, 최신부터. 종목이 바뀌면 이 훅을 쓰는 컴포넌트를 key 로 새로 만들어야 한다 */
export function useTicks(symbol: string) {
  const read = useApi<TradeTick[]>(`/stocks/${symbol}/trades?limit=${SHOWN}`);
  const [heard, setHeard] = useState<TradeTick[]>([]);
  useChannel(`trades:${symbol}`, (ticks) => setHeard((before) => [...ticks, ...before].slice(0, SHOWN)));
  const data = useMemo(() => read.data && joinTicks(read.data, heard, SHOWN), [read.data, heard]);
  return { data, error: read.error, reload: read.reload };
}
