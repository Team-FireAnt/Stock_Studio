import { isoKst, marketGet } from './market';
import type { Epoch } from './types';

/**
 * 호가(#88 의 3번과 4번). 지금의 호가는 장중 봉(liveCandles.ts)의 forming 에 함께 오고,
 * 지난 한 시각의 호가는 여기서 따로 묻는다. 전략 디버깅에서 주문이 나간 순간의 호가창을 보여 주는 데 쓴다.
 */
export interface TeamBook {
  /** 거래소가 호가를 보낸 시각. 초까지만 있다 */
  time: string;
  /** 팔려는 호가. [가격, 잔량] 이 1호가부터 10단계까지 온다. KRX 와 NXT 를 합친 잔량이다 */
  asks: [number, number][];
  /** 사려는 호가 */
  bids: [number, number][];
  total_ask: number;
  total_bid: number;
}

/** at 과 같거나 그보다 앞선, 그날의 호가 가운데 가장 늦은 것. 없으면 null 이다. 호가는 2026-12-24 것부터 있다 */
export async function fetchBookAt(code: string, at: Epoch, signal?: AbortSignal): Promise<TeamBook | null> {
  const { book } = await marketGet<{ book: TeamBook | null }>('/orderbook', { code, at: isoKst(at) }, signal);
  return book;
}
