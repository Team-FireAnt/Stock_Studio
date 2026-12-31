import { useCallback, useEffect, useMemo, useState } from 'react';
import { ApiError } from '../../api/client';
import { previewSource } from '../../api/preview';
import { onReconnect } from '../../api/live';
import type { Preview } from '../../api/types';

/** 컴파일이 끝난 뒤 이만큼 더 기다렸다가 돌려 본다. 숫자를 이어서 고치는 동안 여러 번 돌리지 않는다 */
const WAIT_MS = 350;

export interface PreviewState {
  /** 마지막으로 돌려 본 결과. 새로 돌리거나 코드에 오류가 있는 동안에도 남아 있다 */
  preview: Preview | null;
  busy: boolean;
  /** 돌려 보지 못한 까닭 */
  error: string | null;
  again: () => void;
}

/** 그 종목의 마지막 하루에 코드를 돌려 본다. source 가 null 이면(오류가 있거나 빈 코드) 돌리지 않고 앞의 결과를 둔다 */
export function usePreview(source: string | null, symbol: string): PreviewState {
  const [attempt, setAttempt] = useState(0);
  const job = useMemo(() => (source === null ? null : { source, symbol, attempt }), [source, symbol, attempt]);
  const [done, setDone] = useState<{ job: typeof job; preview: Preview } | null>(null);
  const [failed, setFailed] = useState<{ job: typeof job; message: string } | null>(null);

  useEffect(() => {
    if (!job) return;
    const control = new AbortController();
    const run = async () => {
      try {
        const { source, symbol } = job;
        const preview = await previewSource(source, symbol, control.signal);
        if (!control.signal.aborted) setDone({ job, preview });
      } catch (e) {
        if (!control.signal.aborted) setFailed({ job, message: e instanceof ApiError ? e.message : String(e) });
      }
    };
    const timer = setTimeout(run, WAIT_MS);
    return () => {
      clearTimeout(timer);
      control.abort();
    };
  }, [job]);

  const again = useCallback(() => setAttempt((n) => n + 1), []);
  useEffect(() => onReconnect(again), [again]);

  const error = job && failed?.job === job ? failed.message : null;
  return { preview: done?.preview ?? null, busy: job !== null && done?.job !== job && error === null, error, again };
}
