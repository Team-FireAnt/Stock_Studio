import { useCallback, useEffect, useState } from 'react';
import { ApiError, type ApiState } from '../../api/client';
import { watchLive } from '../../api/liveCandles';
import { epochOf } from '../../api/market';
import type { TeamBook } from '../../api/orderbook';
import type { Book } from '../../api/types';

/** 시세 서버의 호가(#88)를 화면의 모양으로. 서버가 주지 않는 정규장 밖의 가격과 기준가는 비워 둔다 */
export const bookOf = (symbol: string, book: TeamBook, session: Book['session'] | null): Book => ({
  symbol, t: epochOf(book.time), asks: book.asks, bids: book.bids, total_ask: book.total_ask, total_bid: book.total_bid,
  session: session ?? 'regular', price: null, base: null,
});

interface Heard {
  symbol: string;
  data: Book | null | undefined;
  error: ApiError | null;
}

/**
 * 지금 호가. 장중 봉과 함께 1초에 한 번 온다(liveCandles.ts). 오늘 받은 호가가 없으면 null 이다.
 * 오늘 체결이 한 번도 없던 종목과 장이 닫힌 때에는 서버가 보내지 않아서 기다리는 채로 있다.
 */
export function useBook(symbol: string): ApiState<Book | null> {
  const [heard, setHeard] = useState<Heard>({ symbol, data: undefined, error: null });
  useEffect(
    () => watchLive(symbol, (message) => {
      if (message.type === 'error') setHeard((prev) => ({ ...prev, symbol, error: new ApiError(message.message, 0) }));
      if (message.type === 'forming') setHeard({ symbol, data: message.book && bookOf(symbol, message.book, message.candle.session), error: null });
    }),
    [symbol],
  );
  const now = heard.symbol === symbol ? heard : { symbol, data: undefined, error: null };
  const set = useCallback<ApiState<Book | null>['set']>(
    (next) => setHeard((prev) => ({ ...prev, data: typeof next === 'function' ? next(prev.data) : next })),
    [],
  );
  return { data: now.data, error: now.error, loading: now.data === undefined && !now.error, reload: async () => {}, set };
}
