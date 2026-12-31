import { useCallback, useRef, useSyncExternalStore } from "react";

/** 컴포넌트 밖에 두는 작은 상태. */
export interface Store<T> {
  get(): T;
  set(next: T | ((now: T) => T)): void;
  subscribe(listener: () => void): () => void;
}

export function createStore<T>(initial: T): Store<T> {
  let state = initial;
  const listeners = new Set<() => void>();
  return {
    get: () => state,
    set(next) {
      const value = typeof next === "function" ? (next as (now: T) => T)(state) : next;
      if (Object.is(value, state)) return;
      state = value;
      for (const listener of [...listeners]) listener();
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
}

const PREFIX = "ss:";

export function readSaved<T>(key: string, fallback: T): T {
  try {
    const text = localStorage.getItem(PREFIX + key);
    return text === null ? fallback : (JSON.parse(text) as T);
  } catch {
    return fallback;
  }
}

export function writeSaved(key: string, value: unknown): void {
  try {
    if (value === undefined) localStorage.removeItem(PREFIX + key);
    else localStorage.setItem(PREFIX + key, JSON.stringify(value));
  } catch {
    // 저장 공간이 가득 찼거나 막혀 있다. 화면은 그대로 쓸 수 있다.
  }
}

/** 이 브라우저에 남는 설정(명세 9장). 다른 탭에서 바꾸면 여기도 바뀐다. */
export function createSavedStore<T>(key: string, fallback: T): Store<T> {
  const store = createStore<T>(readSaved(key, fallback));
  if (typeof window !== "undefined") {
    window.addEventListener("storage", (event) => {
      if (event.key === PREFIX + key) store.set(readSaved(key, fallback));
    });
  }
  return {
    ...store,
    set(next) {
      const before = store.get();
      store.set(next);
      if (!Object.is(before, store.get())) writeSaved(key, store.get());
    },
  };
}

export function useStore<T>(store: Store<T>): T {
  return useSyncExternalStore(store.subscribe, store.get, store.get);
}

/** 상태의 일부만 본다. 고른 값이 그대로면 다시 그리지 않는다. */
export function useSelect<T, S>(store: Store<T>, select: (state: T) => S): S {
  const last = useRef<{ state: T; select: (state: T) => S; value: S } | null>(null);
  const read = useCallback(() => {
    const state = store.get();
    const cached = last.current;
    if (cached && Object.is(cached.state, state) && cached.select === select) return cached.value;
    const value = select(state);
    const kept = cached && Object.is(cached.value, value) ? cached.value : value;
    last.current = { state, select, value: kept };
    return kept;
  }, [store, select]);
  return useSyncExternalStore(store.subscribe, read, read);
}
