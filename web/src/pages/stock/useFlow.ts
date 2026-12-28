import { useApi } from '../../api/client';
import type { Flow } from '../../api/types';

/** 거래 현황을 다시 읽는 간격(ms). 장이 열려 있으면 체결이 계속 늘어난다 */
export const FLOW_EVERY = 10_000;

/** 마지막 거래일의 거래 현황 */
export const useFlow = (symbol: string) => useApi<Flow>(`/stocks/${symbol}/flow`, { every: FLOW_EVERY });
