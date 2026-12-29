import { useCallback, useEffect, useState } from 'react';
import { ApiError, type ApiState } from '../api/client';
import { epochOf } from '../api/market';
import { fetchStocks, type TeamStock } from '../api/stocks';
import type { StockDetail } from '../api/types';

/**
 * 시세 서버의 종목 정보(#88)를 화면의 모양으로. 서버가 주지 않는 값은 지어내지 않고 비워 둔다.
 * 숫자 칸의 0 과 null 은 "모른다"는 뜻이고, 화면은 그 칸을 보여 주지 않는다.
 */
export const detailOf = (s: TeamStock): StockDetail => ({
  symbol: s.code, name: s.name, market: s.market,
  price: s.price ?? s.prev_close, prev_close: s.prev_close,
  change: s.price !== null && s.prev_close !== null ? s.price - s.prev_close : null, change_pct: s.change_pct,
  open: null, high: null, low: null, volume: s.volume, value: s.traded_value, strength: null, market_cap: 0,
  t: s.time === null ? null : epochOf(s.time), limit: null, upper_limit: null, lower_limit: null,
  value_rank: null, shares: 0, shares_day: '', period: null, off_hours: null, themes: [], reasons: [], volume_ratio: null,
  has_data: true, watched: false,
});

interface Read {
  symbol: string | null;
  data: StockDetail | undefined;
  error: ApiError | null;
}

/** 종목 하나의 이름과 가격. 물을 때 한 번 읽는다. symbol 이 null 이면 쉰다 */
export function useStock(symbol: string | null): ApiState<StockDetail> {
  const [read, setRead] = useState<Read>({ symbol, data: undefined, error: null });
  const reload = useCallback(async () => {
    if (symbol === null) return;
    try {
      const [found] = await fetchStocks([symbol]);
      if (!found) throw new ApiError('종목표에 없는 종목이에요.', 404);
      setRead({ symbol, data: detailOf(found), error: null });
    } catch (e) {
      const error = e instanceof ApiError ? e : new ApiError(String(e), 0);
      setRead((prev) => ({ symbol, data: prev.symbol === symbol ? prev.data : undefined, error }));
    }
  }, [symbol]);
  useEffect(() => void reload(), [reload]);

  const now = read.symbol === symbol ? read : { symbol, data: undefined, error: null };
  const set = useCallback<ApiState<StockDetail>['set']>(
    (next) => setRead((prev) => (prev.symbol !== symbol ? prev : { ...prev, data: typeof next === 'function' ? next(prev.data) : next })),
    [symbol],
  );
  return { data: now.data, error: now.error, loading: symbol !== null && !now.data && !now.error, reload, set };
}

/** 종목을 정하지 않은 코드를 그려 볼 종목. 고른 종목을 그대로 쓴다 */
export const useDrawable = (symbol: string): string => symbol;
