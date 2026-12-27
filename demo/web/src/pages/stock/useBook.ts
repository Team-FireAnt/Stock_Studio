import { useApi, type ApiState } from '../../api/client';
import { useChannel } from '../../api/live';
import type { Book } from '../../api/types';

/** 지금 호가. 저장된 것이 없으면 null 이다 */
export function useBook(symbol: string): ApiState<Book | null> {
  const book = useApi<Book | null>(`/stocks/${symbol}/orderbook`);
  useChannel(`book:${symbol}`, book.set);
  return book;
}
