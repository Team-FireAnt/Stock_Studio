import { useSyncExternalStore } from 'react';

/** 화면 여러 곳이 함께 보는 값 하나. 캔버스처럼 React 밖에 있는 코드는 get 과 subscribe 를 직접 쓴다. */
export interface Store<T> {
  get: () => T;
  set: (next: T | ((prev: T) => T)) => void;
  subscribe: (f: () => void) => () => void;
}

export function createStore<T>(initial: T): Store<T> {
  let value = initial;
  const readers = new Set<() => void>();
  return {
    get: () => value,
    set(next) {
      const to = typeof next === 'function' ? (next as (prev: T) => T)(value) : next;
      if (Object.is(to, value)) return;
      value = to;
      readers.forEach((f) => f());
    },
    subscribe(f) {
      readers.add(f);
      return () => void readers.delete(f);
    },
  };
}

/**
 * 이 브라우저에 저장되는 값. 저장된 것이 없거나 모양이 다르면 initial 로 시작한다.
 * 최근 본 종목 같은 목록은 다른 탭에서 바꾼 것을 바로 따라가고, 고칠 때도 저장된 것에서 고친다. 그러지 않으면 탭끼리 서로의 것을 지운다.
 * 차트의 봉 길이나 칸의 크기처럼 목록이 아닌 것은 탭마다 따로 둔다. 다른 탭에서 바꿨다고 보던 화면이 바뀌면 안 된다.
 */
export function createSavedStore<T>(key: string, initial: T, valid: (v: unknown) => v is T): Store<T> {
  let known = readText(key); // 이 탭이 마지막으로 읽거나 저장한 글자
  const store = createStore(parse(known, initial, valid));

  function catchUp() {
    const saved = readText(key);
    if (saved === known) return;
    known = saved;
    store.set(parse(saved, initial, valid));
  }
  const together = Array.isArray(initial);
  if (together && typeof window !== 'undefined') {
    window.addEventListener('storage', (e) => (e.key === key || e.key === null) && catchUp()); // null 은 모두 지운 것이다
  }

  return {
    ...store,
    set(next) {
      if (together) catchUp();
      const before = store.get();
      store.set(next);
      if (Object.is(store.get(), before)) return;
      const text = JSON.stringify(store.get());
      try {
        localStorage.setItem(key, text);
        known = text;
      } catch (e) {
        console.warn(`${key} 를 저장하지 못했습니다`, e); // 저장 공간이 막혀 있거나 가득 찼다. 이번 화면에서는 그대로 쓴다
      }
    },
  };
}

function readText(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null; // 저장 공간이 막혀 있다
  }
}

function parse<T>(text: string | null, initial: T, valid: (v: unknown) => v is T): T {
  if (text === null) return initial; // 저장된 "null" 과 다르다. 그것은 사용자가 닫아 둔 것처럼 뜻이 있는 값일 수 있다
  try {
    const value: unknown = JSON.parse(text);
    return valid(value) ? value : initial;
  } catch {
    return initial; // JSON 이 아니다. 다음에 저장할 때 덮어쓴다
  }
}

export const useStore = <T,>(store: Store<T>): T => useSyncExternalStore(store.subscribe, store.get);
