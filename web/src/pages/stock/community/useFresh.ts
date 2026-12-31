import { useCallback, useEffect, useRef, useState } from 'react';
import { api, ApiError } from '../../../api/client';
import { onReconnect, useChannel } from '../../../api/live';
import { inTurn } from './inTurn';

/**
 * 주소 하나를 읽고, 이 종목의 글이 바뀔 때마다 다시 읽는다. 값은 done 이 받는다.
 * reload 는 부른 뒤의 값을 읽어야 끝나므로, 내가 쓴 것이 화면에 나올 때까지 기다리는 데 쓸 수 있다.
 */
export function useFresh<T>(symbol: string, path: string, done: (value: T) => void) {
  const [error, setError] = useState<ApiError | null>(null);
  const latest = useRef(done);
  const read = useRef(() => Promise.resolve());
  useEffect(() => {
    latest.current = done;
  });

  useEffect(() => {
    const control = new AbortController();
    const reload = (read.current = inTurn(async () => {
      try {
        latest.current(await api.get<T>(path, control.signal));
        setError(null);
      } catch (e) {
        if (!control.signal.aborted) setError(e instanceof ApiError ? e : new ApiError(String(e), 0));
      }
    }));
    void reload();
    const off = onReconnect(() => void reload());
    return () => {
      off();
      control.abort();
    };
  }, [path]);

  const reload = useCallback(() => read.current(), []);
  useChannel(`posts:${symbol}`, reload);
  return { error, reload };
}
