import type { StockRef } from '../api/types';
import { createSavedStore, useStore } from './store';

const SEEN_LIMIT = 15;
const SEARCH_LIMIT = 8;

/** 맨 앞에 넣고, 이미 있던 것은 앞으로 옮긴다 */
export const bump = <T,>(list: T[], item: T, limit: number, same: (a: T, b: T) => boolean): T[] =>
  [item, ...list.filter((x) => !same(x, item))].slice(0, limit);

const isText = (v: unknown): v is string => typeof v === 'string';
const isRef = (v: Partial<StockRef> | null) => isText(v?.symbol) && isText(v.name) && isText(v.market);
const isSymbols = (v: unknown): v is string[] => Array.isArray(v) && v.every(isText);
const isRefs = (v: unknown): v is StockRef[] => Array.isArray(v) && v.every(isRef);

// ---- 최근 본 종목: 이름과 가격은 볼 때 서버에서 읽으므로 코드만 남긴다 ----

const seen = createSavedStore<string[]>('recent-stocks', [], isSymbols);
export const useRecentStocks = () => useStore(seen);
export const addRecentStock = (symbol: string) => seen.set((list) => bump(list, symbol, SEEN_LIMIT, Object.is));
export const removeRecentStock = (symbol: string) => seen.set((list) => list.filter((s) => s !== symbol));

// ---- 최근 검색: 검색해서 고른 종목 ----

const searches = createSavedStore<StockRef[]>('recent-searches', [], isRefs);
export const useRecentSearches = () => useStore(searches);
export const addRecentSearch = ({ symbol, name, market }: StockRef) =>
  searches.set((list) => bump(list, { symbol, name, market }, SEARCH_LIMIT, (a, b) => a.symbol === b.symbol));
export const clearRecentSearches = () => searches.set([]);
