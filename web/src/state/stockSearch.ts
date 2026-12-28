import { useEffect, useState } from 'react';
import { ApiError } from '../api/client';
import { searchStocks } from '../api/stocks';
import type { SearchItem } from '../api/types';

const PAUSE_MS = 120; // 치는 동안에는 묻지 않는다

interface Found {
  /** 이 결과를 부른 검색어 */
  q: string;
  items: SearchItem[];
  error: ApiError | null;
}
const NOTHING: Found = { q: '', items: [], error: null };

/**
 * 검색어로 종목을 찾는다. 새 결과가 올 때까지 앞의 결과를 그대로 두어 목록이 깜박이지 않는다.
 * 그래서 돌려준 q 가 지금 검색어와 다르면 items 는 앞 검색어의 것이다. 그때 Enter 로 고르면 안 된다.
 */
export function useStockSearch(q: string): Found & { retry: () => void } {
  const [found, setFound] = useState(NOTHING);
  const [tries, setTries] = useState(0);

  useEffect(() => {
    if (!q) return setFound(NOTHING);
    const control = new AbortController();
    const timer = setTimeout(() => {
      searchStocks(q, control.signal).then(
        (stocks) => setFound({
          q, error: null,
          items: stocks.map((s): SearchItem => ({ symbol: s.code, name: s.name, market: s.market, price: s.price, change_pct: s.change_pct, has_data: true })),
        }),
        (e: unknown) => {
          if (control.signal.aborted) return; // 그새 검색어가 바뀌었다
          setFound({ q, items: [], error: e instanceof ApiError ? e : new ApiError(String(e), 0) });
        },
      );
    }, PAUSE_MS);
    return () => {
      clearTimeout(timer);
      control.abort();
    };
  }, [q, tries]);

  return { ...found, retry: () => setTries((n) => n + 1) };
}
