import { useCallback, useEffect, useMemo, useState } from 'react';
import { api } from '../../api/client';
import { onReconnect } from '../../api/live';
import type { Preview } from '../../api/types';

export interface PreviewState {
  /** 마지막으로 돌려 본 결과. 다른 종목에 다시 돌리는 동안에도 남아 있다 */
  preview: Preview | null;
  busy: boolean;
  error: string | null;
  again: () => void;
}

/** 차트 코드를 최근 이틀에 돌려 본다. symbol 은 종목을 정하지 않은 코드가 그릴 종목이다 */
export function usePreview(source: string, symbol: string): PreviewState {
  const [attempt, setAttempt] = useState(0);
  const job = useMemo(() => ({ source, symbol, attempt }), [source, symbol, attempt]);
  const [done, setDone] = useState<{ job: typeof job; preview: Preview | null; error: string | null } | null>(null);

  useEffect(() => {
    const control = new AbortController();
    api.post<Preview>('/alchemy/preview', { source, symbol }, control.signal).then(
      (preview) => setDone({ job, preview, error: null }),
      (e: unknown) => control.signal.aborted || setDone((last) => ({ job, preview: last?.preview ?? null, error: String((e as Error).message) })),
    );
    return () => control.abort();
  }, [job, source, symbol]);

  const again = useCallback(() => setAttempt((n) => n + 1), []);
  useEffect(() => onReconnect(again), [again]);
  return { preview: done?.preview ?? null, busy: done?.job !== job, error: done?.error ?? null, again };
}
