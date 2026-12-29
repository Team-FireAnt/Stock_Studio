import type { StockRef } from '../api/types';
import { createStore, useStore } from './store';

/** 지금 열려 있는 종목 검색. pick 이 있으면 종목 화면으로 가지 않고 고른 종목을 돌려준다 */
export interface SearchRequest {
  title: string;
  pick: ((stock: StockRef | null) => void) | null;
  /** 시세가 없는 종목도 고를 수 있는지 */
  unquoted: boolean;
}

const request = createStore<SearchRequest | null>(null);
export const useSearch = () => useStore(request);

/** 상단의 종목 검색을 연다 */
export const openSearch = () => request.set({ title: '종목 검색', pick: null, unquoted: true });

/**
 * 종목 하나를 고르게 한다. 고르지 않고 닫으면 null. const stock = await pickStock('비교할 종목')
 * 차트나 전략에 쓸 종목이라서 시세가 없는 종목은 고를 수 없다. 그런 종목도 되는 곳은 unquoted 를 준다.
 */
export function pickStock(title = '종목 고르기', { unquoted = false } = {}): Promise<StockRef | null> {
  request.get()?.pick?.(null); // 앞서 연 것을 기다리던 곳이 있으면 풀어 준다
  return new Promise((resolve) => request.set({ title, pick: resolve, unquoted }));
}

/** 닫는다. pickStock 을 기다리던 곳에는 고른 종목이나 null 을 준다 */
export function closeSearch(picked: StockRef | null = null) {
  const open = request.get();
  request.set(null);
  open?.pick?.(picked);
}
