import { useApi, type ApiState } from '../api/client';
import { useChannel } from '../api/live';
import type { Quote, Ranking, StockDetail } from '../api/types';

/** 종목 하나의 자세한 값. 현재가, 등락률, 거래량은 실시간으로 바뀐다. symbol 이 null 이면 쉰다 */
export function useStock(symbol: string | null): ApiState<StockDetail> {
  const stock = useApi<StockDetail>(symbol === null ? null : `/stocks/${symbol}`);
  useChannel(symbol === null ? null : `quote:${symbol}`, (quote) => stock.set((prev) => prev && { ...prev, ...quote }));
  return stock;
}

/**
 * 종목을 정하지 않은 코드를 그려 볼 종목. 고른 종목에 시세가 없으면 지금 가장 많이 거래된 종목으로 바꾼다.
 * 저장된 첫날의 9시 1분 전에는 거래 순위가 비어 있어서 관심 종목에서 고른다.
 */
export function useDrawable(symbol: string): string {
  const silent = useStock(symbol).data?.has_data === false;
  const { data: ranking } = useApi<Ranking>(silent ? '/ranking?sort=value&limit=1' : null);
  const { data: watched } = useApi<Quote[]>(silent && ranking?.rows.length === 0 ? '/watchlist' : null);
  const busiest = ranking?.rows[0] ?? watched?.find((stock) => stock.price !== null);
  return (silent && busiest?.symbol) || symbol;
}
