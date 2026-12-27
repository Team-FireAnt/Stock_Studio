import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from 'react';
import { onReconnect } from './live';

/** 서버가 돌려준 오류. message 는 그대로 화면에 보여 줄 수 있는 한국어 문장이다. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

const UNREACHED = '서버에 연결하지 못했어요. 서버가 켜져 있는지 확인해 주세요.';
/** 우리 서버가 꺼져 있을 때 그 앞의 프록시(vite)가 대신 주는 응답. 우리 서버가 보낸 것이면 문장이 함께 온다 */
const GATEWAY = [502, 503, 504];

async function request<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method,
      signal,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (e) {
    if (signal?.aborted) throw e;
    throw new ApiError(UNREACHED, 0);
  }
  if (res.status === 204) return undefined as T;
  const data: unknown = await res.json().catch(() => null);
  if (signal?.aborted) throw signal.reason; // 본문을 읽는 중에 그만뒀으면 null 이 값으로 남지 않게 한다
  if (!res.ok) {
    const detail = (data as { detail?: unknown } | null)?.detail;
    if (typeof detail === 'string') throw new ApiError(detail, res.status);
    throw new ApiError(GATEWAY.includes(res.status) ? UNREACHED : `요청을 처리하지 못했어요 (${res.status}).`, res.status);
  }
  return data as T;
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
