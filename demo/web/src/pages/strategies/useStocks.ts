import { useState } from 'react';
import { useSearchParams } from 'react-router';
import type { Compiled } from '../../editor/useCompile';
import { useDrawable } from '../../state/stock';
import { createSavedStore, useStore } from '../../state/store';
import type { Stocks } from './stocks';

const isSymbol = (v: unknown): v is string => typeof v === 'string' && /^[0-9A-Z]{6}$/.test(v);
const last = createSavedStore('stock-studio.strategies.symbol', '000660', isSymbol);

/** 차트에 띄운 종목. 종목을 정하지 않은 코드가 이 종목에 적용된다. 주소에 있는 것이 먼저다 */
export function useChartSymbol(): [string, (symbol: string) => void] {
  const [params, setParams] = useSearchParams();
  const saved = useStore(last);
  const asked = params.get('symbol');
  const pick = (symbol: string) => {
    last.set(symbol);
    setParams({ symbol }, { replace: true });
  };
  return [useDrawable(isSymbol(asked) ? asked : saved), pick];
}

/** 코드가 쓰는 종목과 봉의 길이. 고치다가 읽을 수 없는 코드가 되면 마지막으로 알던 종목을 그대로 둔다 */
export function useStocks(result: Compiled | null): Stocks | null {
  const [known, setKnown] = useState<Stocks | null>(null);
  const now = result && (result.ok || result.symbols.length > 0) ? result : known;
  if (now !== known) setKnown(now);
  return now;
}
