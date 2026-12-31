import { useCallback, useEffect, useRef, useSyncExternalStore } from "react";
import { readSaved, writeSaved } from "./store";

// 마지막으로 읽은 값을 먼저 보여 주고 뒤에서 다시 읽는다(FE-UI-06).

type Fetcher = () => Promise<unknown>;

interface Entry {
  data: unknown;
  error: unknown;
  loading: boolean;
  readAt: number;
  version: number;
  persist: boolean;
  /** 이 값을 보고 있는 화면들과 저마다 읽는 방법. */
  readers: Map<object, { tell: () => void; fetcher: () => Fetcher }>;
  running: Promise<void> | null;
  /** 읽는 도중에 다시 읽으라는 말이 오면, 끝난 뒤 한 번 더 읽는다. */
  stale: boolean;
  generation: number;
}

const entries = new Map<string, Entry>();
const PERSIST_LIMIT = 200_000;

function entryOf(key: string, persist: boolean): Entry {
  let entry = entries.get(key);
  if (!entry) {
    const saved = persist ? readSaved<unknown>(`last:${key}`, undefined) : undefined;
    entry = {
      data: saved, error: null, loading: false, readAt: 0, version: 0, persist,
      readers: new Map(), running: null, stale: false, generation: 0,
    };
    entries.set(key, entry);
  }
  if (persist) entry.persist = true;
  return entry;
}

function changed(entry: Entry): void {
  entry.version += 1;
  for (const reader of [...entry.readers.values()]) reader.tell();
}

function fetcherOf(entry: Entry): Fetcher | null {
  const reader = [...entry.readers.values()].at(-1);
  return reader ? reader.fetcher() : null;
}

function read(key: string, entry: Entry, fetcher: Fetcher): Promise<void> {
  if (entry.running) return entry.running;
  const generation = entry.generation;
  entry.loading = true;
  entry.stale = false;
  const run = fetcher()
    .then((data) => {
      if (generation !== entry.generation) return;
      entry.data = data;
      entry.error = null;
      entry.readAt = Date.now();
      if (!entry.persist) return;
      const text = JSON.stringify(data);
      if (text && text.length < PERSIST_LIMIT) writeSaved(`last:${key}`, data);
    })
    .catch((error: unknown) => {
      if (generation !== entry.generation) return;
      entry.error = error;
      entry.readAt = Date.now();
    })
    .finally(() => {
      if (entry.running === run) entry.running = null;
      if (generation !== entry.generation) return;
      entry.loading = false;
      changed(entry);
      const again = entry.stale ? fetcherOf(entry) : null;
      if (again) void read(key, entry, again);
    });
  entry.running = run;
  changed(entry);
  return run;
}

export interface QueryOptions {
  /** 이 시간(ms)마다 다시 읽는다. */
  every?: number;
  /** 읽은 지 이만큼(ms) 안 지났으면 다시 읽지 않는다. */
  fresh?: number;
  /** 창을 닫았다 열어도 마지막 값을 먼저 보여 준다. */
  persist?: boolean;
}

export interface Query<T> {
  data: T | undefined;
  error: unknown;
  loading: boolean;
  reload: () => Promise<void>;
}

/** `key`가 null이면 읽지 않는다. */
export function useQuery<T>(key: string | null, fetcher: () => Promise<T>, options: QueryOptions = {}): Query<T> {
  const { every, fresh = 1000, persist = false } = options;
  const latest = useRef(fetcher);
  latest.current = fetcher;

  const subscribe = useCallback(
    (tell: () => void) => {
      if (key === null) return () => {};
      const entry = entryOf(key, persist);
      const id = {};
      entry.readers.set(id, { tell, fetcher: () => latest.current });
      return () => entry.readers.delete(id);
    },
    [key, persist],
  );
  useSyncExternalStore(
    subscribe,
    () => (key === null ? -1 : entryOf(key, persist).version),
    () => -1,
  );

  useEffect(() => {
    if (key === null) return;
    const entry = entryOf(key, persist);
    if (Date.now() - entry.readAt > fresh) void read(key, entry, latest.current);
    if (!every) return;
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") void read(key, entry, latest.current);
    }, every);
    return () => clearInterval(timer);
  }, [key, every, fresh, persist]);

  const reload = useCallback(async () => {
    if (key === null) return;
    const entry = entryOf(key, persist);
    if (entry.running) await entry.running;
    await read(key, entry, latest.current);
  }, [key, persist]);

  if (key === null) return { data: undefined, error: null, loading: false, reload };
  const entry = entryOf(key, persist);
  return { data: entry.data as T | undefined, error: entry.error, loading: entry.loading, reload };
}

/** 서버가 밀어 준 값이나 방금 저장한 값으로 고친다. */
export function setQueryData<T>(key: string, next: T | ((now: T | undefined) => T | undefined)): void {
  const entry = entryOf(key, false);
  const value = typeof next === "function" ? (next as (now: T | undefined) => T | undefined)(entry.data as T | undefined) : next;
  if (value === undefined || Object.is(value, entry.data)) return;
  entry.data = value;
  entry.error = null;
  entry.readAt = Date.now();
  changed(entry);
}

export function peekQueryData<T>(key: string): T | undefined {
  return entries.get(key)?.data as T | undefined;
}

/** 보고 있는 것은 바로 다시 읽고, 아닌 것은 다음에 열 때 다시 읽는다. */
export function invalidate(match: (key: string) => boolean): void {
  for (const [key, entry] of entries) {
    if (!match(key)) continue;
    entry.readAt = 0;
    const fetcher = fetcherOf(entry);
    if (!fetcher) continue;
    if (entry.running) entry.stale = true;
    else void read(key, entry, fetcher);
  }
}

/** 로그아웃하면 그 사람의 것을 화면에서 지운다. 보고 있던 화면은 다시 읽어서 로그인이 필요하다는 답을 받는다. */
export function forget(match: (key: string) => boolean): void {
  for (const [key, entry] of [...entries]) {
    if (!match(key)) continue;
    writeSaved(`last:${key}`, undefined);
    entry.generation += 1; // 읽던 것이 뒤늦게 와도 버린다
    entry.data = undefined;
    entry.error = null;
    entry.loading = false;
    entry.running = null;
    entry.readAt = 0;
    changed(entry);
    const fetcher = fetcherOf(entry);
    if (fetcher) void read(key, entry, fetcher);
    else entries.delete(key);
  }
}
