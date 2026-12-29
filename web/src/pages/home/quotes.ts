import { useEffect, type RefObject } from 'react';
import { listen } from '../../api/live';
import type { Quote } from '../../api/types';
import { createStore, useStore, type Store } from '../../state/store';

/** 종목마다 실시간으로 받은 마지막 시세. 표의 상태와 떼어 두어서, 한 종목이 바뀌면 그 줄만 다시 그린다 */
const heard = new Map<string, Store<Quote | undefined>>();

function storeOf(symbol: string): Store<Quote | undefined> {
  let store = heard.get(symbol);
  if (!store) heard.set(symbol, (store = createStore<Quote | undefined>(undefined)));
  return store;
}

/** 둘 가운데 나중 시세. 체결 시각은 분 단위라, 같은 분이면 하루 동안 쌓인 거래량이 많은 쪽이 나중이다 */
export function newer(read: Quote, live: Quote | undefined): Quote {
  if (!live) return read;
  const gap = (live.t ?? 0) - (read.t ?? 0);
  return gap > 0 || (gap === 0 && live.volume > read.volume) ? live : read;
}

/** 순위에 담겨 온 시세와 실시간으로 받은 시세 가운데 나중 것 */
export const useQuote = (read: Quote): Quote => newer(read, useStore(storeOf(read.symbol)));

const AHEAD = '400px 0px'; // 화면에 들어오기 조금 전부터 들어야 옛 가격이 보이지 않는다

/** 표에서 화면에 보이거나 곧 보일 줄의 시세만 듣는다. 줄은 data-symbol 로 찾는다. symbols 는 표에 있는 종목들이다 */
export function useNearbyQuotes(table: RefObject<HTMLElement | null>, symbols: readonly string[]) {
  const key = [...symbols].sort().join(' '); // 순서만 바뀌었으면 줄도 그대로라 다시 살필 것이 없다
  useEffect(() => {
    const offs = new Map<string, () => void>();
    const stop = (symbol: string) => {
      offs.get(symbol)?.();
      offs.delete(symbol);
    };
    const near = new IntersectionObserver((entries) => {
      for (const { target, isIntersecting } of entries) {
        const symbol = (target as HTMLElement).dataset.symbol!;
        stop(symbol);
        if (isIntersecting) offs.set(symbol, listen(`quote:${symbol}`, storeOf(symbol).set));
      }
    }, { rootMargin: AHEAD });
    table.current?.querySelectorAll('[data-symbol]').forEach((row) => near.observe(row));
    return () => {
      near.disconnect();
      [...offs.keys()].forEach(stop);
    };
  }, [table, key]);
}
