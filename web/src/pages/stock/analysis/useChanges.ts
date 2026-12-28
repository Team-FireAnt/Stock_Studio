import { useCallback, useEffect, useState } from 'react';
import { fetchStocks, MOST } from '../../../api/stocks';
import type { Graph, GraphNode, StockDetail } from '../../../api/types';
import { useIndices } from '../../../state/indices';

/**
 * 점마다 등락률. 관계에는 가격이 없으므로 종목 정보(#88 의 2번)를 한 번 더 읽는다.
 * 한 번에 물을 수 있는 수만큼, 그림에 먼저 나오는 종목부터 읽는다. 가운데 종목은 화면 위쪽의 가격을 따른다.
 */
export function useChanges(
  graph: Graph | undefined, stock: StockDetail | undefined,
): (node: GraphNode) => number | null {
  const [quotes, setQuotes] = useState<Record<string, number | null>>({});
  const codes = graph?.nodes.flatMap((n) => (n.kind === 'stock' ? [n.id] : [])).slice(0, MOST).join(',') ?? '';
  useEffect(() => {
    if (!codes) return;
    const stop = new AbortController();
    fetchStocks(codes.split(','), stop.signal)
      .then((stocks) => setQuotes(Object.fromEntries(stocks.map((s) => [s.code, s.change_pct]))))
      .catch(() => {});
    return () => stop.abort();
  }, [codes]);
  const markets = useIndices().data?.items;
  const themes = stock?.themes;
  return useCallback(
    (node) => {
      const now = {
        stock: () => (node.id === stock?.symbol ? stock.change_pct : quotes[node.id]),
        theme: () => themes?.find((t) => t.name === node.name)?.change_pct,
        market: () => markets?.find((m) => node.id === `market:${m.market}`)?.change_pct,
        event: () => null,
      }[node.kind]();
      return now ?? node.change_pct;
    },
    [quotes, stock, themes, markets],
  );
}
