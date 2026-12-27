import { useSyncExternalStore } from 'react';
import { api } from '../api/client';
import type { Quote, StockRef } from '../api/types';
import { shared } from './shared';
import { toast, toastError } from './toast';

const watchlist = shared<Quote[]>('/watchlist');

/** 관심 종목과 읽은 때의 시세. 계속 바뀌는 시세가 필요한 곳은 quote 채널을 듣고 setWatchQuote 를 부른다 */
export const useWatchlist = watchlist.use;
export const reloadWatchlist = watchlist.reload;
export const setWatchQuote = (quote: Quote) =>
  watchlist.set((list) => list?.map((q) => (q.symbol === quote.symbol ? quote : q)));

const find = (symbol: string) => watchlist.get()?.find((q) => q.symbol === symbol);

/** 이 종목이 관심 종목인지. 표의 줄마다 불러도 되고, 자기 것이 바뀔 때만 다시 그린다 */
export const useWatched = (symbol: string): boolean =>
  useSyncExternalStore(watchlist.subscribe, () => find(symbol) !== undefined);

const NO_QUOTE = {
  price: null, prev_close: null, change: null, change_pct: null, open: null, high: null, low: null,
  volume: 0, value: 0, strength: null, market_cap: 0, t: null, limit: null, upper_limit: null, lower_limit: null,
};

let last: Promise<unknown> = Promise.resolve();
let waiting = 0;

/**
 * 누른 차례대로 하나씩 보낸다. 넣기와 빼기를 함께 보내면 서버가 거꾸로 처리할 수 있다.
 * 모두 끝나면 목록을 다시 읽어서 화면이 서버와 같은 상태로 끝나게 한다.
 */
function send(job: () => Promise<void>, done: () => void, undo: () => void) {
  waiting += 1;
  last = last.then(job).then(done, (e: unknown) => {
    undo();
    toastError(e);
  }).then(() => {
    waiting -= 1;
    if (!waiting) return watchlist.reload();
  });
}

/** 관심 종목에 넣거나 뺀다. 화면을 먼저 바꾸고, 서버가 받지 않으면 되돌린 뒤 알린다 */
export function toggleWatch(stock: StockRef) {
  const path = `/watchlist/${stock.symbol}`;
  const now = find(stock.symbol);
  const add = (row: Quote) => watchlist.set((list) => [...(list ?? []).filter((q) => q.symbol !== row.symbol), row]);
  const drop = () => watchlist.set((list) => list?.filter((q) => q.symbol !== stock.symbol));

  if (now) {
    // 알림이 떠 있는 동안 다시 넣었을 수 있다. 되돌리기는 넣기만 하고 빼지 않는다
    const undo = { label: '되돌리기', onClick: () => find(stock.symbol) ?? toggleWatch(stock) };
    drop();
    send(() => api.del(path), () => toast({ title: stock.name, text: '관심 종목에서 뺐어요', action: undo }), () => add(now));
  } else {
    add({ ...NO_QUOTE, ...stock });
    send(() => api.put(path), () => {}, drop);
  }
}
