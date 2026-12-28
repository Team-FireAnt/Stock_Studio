import { useCallback, useState } from 'react';
import { useChannels } from '../../../api/live';
import type { Graph, GraphNode, StockDetail } from '../../../api/types';
import { useIndices } from '../../../state/indices';

/**
 * 점마다 지금의 등락률. 그림은 한 번 읽고 그대로 두지만 숫자는 화면 위쪽의 가격과 함께 움직여야 한다.
 * 종목은 시세 채널에서, 테마는 종목 상세에서, 시장은 지수에서 온다.
 */
export function useChanges(
  graph: Graph | undefined, stock: StockDetail | undefined,
): (node: GraphNode) => number | null {
  const [quotes, setQuotes] = useState<Record<string, number | null>>({});
  const priced = graph?.nodes.flatMap((n) => (n.kind === 'stock' && n.change_pct !== null ? [n.id] : [])) ?? [];
  useChannels(priced.map((id) => `quote:${id}` as const), (_, { symbol, change_pct }) =>
    setQuotes((prev) => (prev[symbol] === change_pct ? prev : { ...prev, [symbol]: change_pct })));
  const markets = useIndices().data?.items;
  const themes = stock?.themes;
  return useCallback(
    (node) => {
      const now = {
        stock: () => quotes[node.id],
        theme: () => themes?.find((t) => t.name === node.name)?.change_pct,
        market: () => markets?.find((m) => node.id === `market:${m.market}`)?.change_pct,
        event: () => null,
      }[node.kind]();
      return now ?? node.change_pct;
    },
    [quotes, themes, markets],
  );
}
