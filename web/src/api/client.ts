import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from 'react';
import { fetchIndices } from './indices';
import { onReconnect } from './live';
import { localBacktests } from './localBacktests';
import { LocalRefusal, localStrategies } from './localStrategies';
import { fetchRanking } from './ranking';

/** 서버가 돌려준 오류. message 는 그대로 화면에 보여 줄 수 있는 한국어 문장이다. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

/** 받을 곳이 아직 없는 값을 물었을 때의 말. 팀 서버에 그 값을 주는 곳이 생기면 그 요청을 연결한다(#89, #97, #98) */
export const UNLINKED = '아직 연결되지 않았어요';
const UNLINKED_STATUS = 501;

/** 받을 곳이 없다는 오류 */
export const unlinked = () => new ApiError(UNLINKED, UNLINKED_STATUS);

/** 받을 곳이 없어서 실패한 것인지. 다시 해도 같은 답이므로 다시 시도 버튼을 보여 주지 않는다 */
export const isUnlinked = (error: unknown): boolean => error instanceof ApiError && error.status === UNLINKED_STATUS;

/**
 * 시세 서버가 주지 않는 값은 받을 곳이 없다. 보내지 않고 곧바로 "아직 연결되지 않았어요"로 답한다.
 * 봉, 종목 정보, 호가는 여기를 거치지 않고 시세 서버에 묻는다(candles.ts, stocks.ts, orderbook.ts). 지수와 순위만 여기서 시세 서버로 넘긴다(indices.ts, ranking.ts).
 * 전략은 서버 대신 이 브라우저에 저장한다(localStrategies.ts).
 */
async function request<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  if (method === 'GET' && path === '/indices') return (await fetchIndices(signal)) as T;
  if (method === 'GET' && /^\/ranking(\?|$)/.test(path)) return (await fetchRanking(path.slice('/ranking'.length), signal)) as T;
  let answer: unknown;
  try {
    answer = localStrategies(method, path, body);
    if (answer === undefined) answer = localBacktests(method, path, body);
  } catch (e) {
    throw e instanceof LocalRefusal ? new ApiError(e.message, e.status) : e;
  }
  if (answer === undefined) throw unlinked();
  return answer as T;
}

export const api = {
  get: <T>(path: string, signal?: AbortSignal) => request<T>('GET', path, undefined, signal),
  post: <T>(path: string, body: unknown = {}, signal?: AbortSignal) => request<T>('POST', path, body, signal),
  put: <T>(path: string, body: unknown = {}) => request<T>('PUT', path, body),
  del: <T>(path: string) => request<T>('DELETE', path),
};

/** `{sort:'value', market:undefined}` → `?sort=value`. 비어 있는 값은 뺀다. */
export function query(params: Record<string, string | number | boolean | null | undefined>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') q.set(k, String(v));
  const text = q.toString();
  return text ? `?${text}` : '';
}

// ---- 읽기 훅 ------------------------------------------------------------------

/** 마지막으로 읽은 값. 화면을 오갈 때 빈 화면 대신 먼저 보여 주고 뒤에서 다시 읽는다. */
const cache = new Map<string, unknown>();
const listeners = new Map<string, Set<() => void>>();

function store(path: string, value: unknown) {
  cache.set(path, value);
  listeners.get(path)?.forEach((f) => f());
}

interface Hearer<T> {
  done: (value: T) => void;
  failed: (error: ApiError) => void;
}

/** 주소 하나를 거듭 읽는다. 요청은 한 번에 하나만 보낸다 */
export class Reading<T> {
  private running: AbortController | null = null;

  constructor(
    private readonly path: string,
    private readonly hearer: Hearer<T>,
  ) {}

  /** 가 있던 요청을 버리고 지금 새로 읽는다. 저장한 뒤처럼 옛 답이 필요 없을 때 쓴다. 답이 오거나 버려지면 끝난다 */
  now(): Promise<void> {
    this.running?.abort();
    const control = new AbortController();
    this.running = control;
    return api
      .get<T>(this.path, control.signal)
      .then(this.hearer.done)
      .catch((e: unknown) => {
        if (!control.signal.aborted) this.hearer.failed(e instanceof ApiError ? e : new ApiError(String(e), 0));
      })
      .finally(() => {
        if (this.running === control) this.running = null;
      });
  }

  /** 답을 기다리는 중이면 이번 차례를 거른다. 답이 주기보다 늦을 때 요청을 버리고 다시 보내기만 하는 일을 막는다 */
  readonly turn = () => {
    if (!this.running) void this.now();
  };

  stop() {
    this.running?.abort();
    this.running = null;
  }
}

export interface ApiState<T> {
  data: T | undefined;
  error: ApiError | null;
  loading: boolean;
  /** 다시 읽는다. 성공이든 실패든 답이 오면 끝난다 */
  reload: () => Promise<void>;
  /** 서버 응답을 기다리지 않고 화면의 값을 바꾼다. 실시간 값을 합칠 때 쓴다. */
  set: (next: T | ((prev: T | undefined) => T | undefined)) => void;
}

/**
 * GET 한 번. every(ms) 를 주면 그 간격으로 다시 읽는다. path 가 null 이면 쉬고, 같은 path 를 쓰는 화면끼리는 값을 함께 쓴다.
 * WebSocket 이 끊겼다 다시 이어지면 놓친 것이 있을 수 있으므로 저절로 다시 읽는다.
 */
export function useApi<T>(path: string | null, options: { every?: number } = {}): ApiState<T> {
  const subscribe = useCallback(
    (f: () => void) => {
      if (path === null) return () => {};
      const set = listeners.get(path) ?? new Set();
      listeners.set(path, set.add(f));
      return () => void set.delete(f);
    },
    [path],
  );
  const data = useSyncExternalStore(subscribe, () => (path === null ? undefined : (cache.get(path) as T | undefined)));
  const [failed, setFailed] = useState<{ path: string; error: ApiError } | null>(null);
  const reading = useMemo(
    () =>
      path === null ? null : new Reading<T>(path, {
        done(value) {
          store(path, value);
          setFailed(null);
        },
        failed: (error) => setFailed({ path, error }),
      }),
    [path],
  );
  const reload = useCallback(async () => reading?.now(), [reading]);

  useEffect(() => {
    if (!reading) return;
    void reading.now();
    const off = onReconnect(() => void reload());
    const timer = options.every ? setInterval(reading.turn, options.every) : undefined;
    return () => {
      off();
      clearInterval(timer);
      reading.stop();
    };
  }, [reading, reload, options.every]);

  const set = useCallback<ApiState<T>['set']>(
    (next) => {
      if (path === null) return;
      const prev = cache.get(path) as T | undefined;
      const value = typeof next === 'function' ? (next as (p: T | undefined) => T | undefined)(prev) : next;
      if (value !== prev) store(path, value);
    },
    [path],
  );

  const error = failed && failed.path === path ? failed.error : null;
  return { data, error, loading: data === undefined && !error && path !== null, reload, set };
}

/** 다른 화면이 읽어 둔 값을 버린다. 저장하거나 지운 뒤에 쓴다. 앞부분이 같은 path 를 모두 지운다. */
export function forget(prefix: string) {
  for (const key of [...cache.keys()]) if (key.startsWith(prefix)) cache.delete(key);
}
