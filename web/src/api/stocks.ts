import { marketGet } from './market';

/** 종목의 이름과 가격(#88 의 2번). 물을 때 한 번 답하므로, 계속 바뀌는 현재가는 장중 봉의 종가를 쓴다 */

/** 종목 하나. 그날 체결이 없으면 price, change_pct, time 이 null 이고 volume 과 traded_value 는 0 이다 */
export interface TeamStock {
  code: string;
  name: string;
  market: 'KOSPI' | 'KOSDAQ';
  price: number | null;
  prev_close: number | null;
  change_pct: number | null;
  volume: number;
  traded_value: number;
  /** 마지막 체결이 있던 시각 */
  time: string | null;
}

/** 한 번에 물을 수 있는 종목의 수 */
export const MOST = 20;

/** 종목 코드로 읽는다. 서버의 종목표에 없는 코드는 답에서 빠진다 */
export async function fetchStocks(codes: readonly string[], signal?: AbortSignal): Promise<TeamStock[]> {
  if (!codes.length) return [];
  const { stocks } = await marketGet<{ stocks: TeamStock[] }>('/stocks', { codes: codes.slice(0, MOST).join(',') }, signal);
  return stocks;
}

/** 이름에 그 글자가 들어 있거나 코드가 그 글자로 시작하는 종목을 20개까지 찾는다 */
export async function searchStocks(text: string, signal?: AbortSignal): Promise<TeamStock[]> {
  const search = text.trim();
  if (!search) return [];
  const { stocks } = await marketGet<{ stocks: TeamStock[] }>('/stocks', { search }, signal);
  return stocks;
}
