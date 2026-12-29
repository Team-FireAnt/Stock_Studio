import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, type ApiState } from '../../api/client';

export type Read<K, T> = (key: K, signal: AbortSignal) => Promise<T>;

interface Got<K, T> {
  key: K;
  data: T | undefined;
  error: ApiError | null;
}

/** key 하나에 한 번 읽는다. key 가 바뀌면 가 있던 요청은 버리고, null 이면 쉰다. 답은 그 key 의 것만 돌려준다 */
export function useRead<K, T>(key: K | null, read: Read<K, T>): Pick<ApiState<T>, 'data' | 'error' | 'reload'> {
  const [got, setGot] = useState<Got<K, T> | null>(null);
  const [turn, setTurn] = useState(0);
  const latest = useRef(read);
  useEffect(() => {
    latest.current = read;
  });
  useEffect(() => {
    if (key === null) return;
    const control = new AbortController();
    const tell = (next: Got<K, T>) => {
      if (!control.signal.aborted) setGot(next);
    };
    latest.current(key, control.signal).then(
      (data) => tell({ key, data, error: null }),
      (e: unknown) => tell({ key, data: undefined, error: e instanceof ApiError ? e : new ApiError(e instanceof Error ? e.message : String(e), 0) }),
    );
    return () => control.abort();
  }, [key, turn]);
  const reload = useCallback(async () => setTurn((n) => n + 1), []);
  const now = got !== null && got.key === key ? got : null;
  return { data: now?.data, error: now?.error ?? null, reload };
}
