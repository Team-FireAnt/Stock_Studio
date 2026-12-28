import { useCallback, useEffect, useMemo, useState } from 'react';
import { api, ApiError } from '../api/client';
import { onReconnect } from '../api/live';
import type { CompileOut } from '../api/types';

/** 마지막으로 글자를 친 뒤 이만큼 기다렸다가 컴파일한다 */
const WAIT_MS = 250;

/** 컴파일 결과와 그 결과를 낸 코드. 카드와 편집기는 이것으로 결과의 위치가 지금 코드에 맞는지 안다. */
export interface Compiled extends CompileOut {
  source: string;
}

export interface CompileState {
  /** 새 결과를 기다리는 동안에는 바로 전 결과가 남아 있다 */
  result: Compiled | null;
  busy: boolean;
  /** result 가 지금 코드의 결과가 아닌지 */
  stale: boolean;
  /** 서버에 부탁하지 못한 까닭. 코드가 틀린 것은 result.diagnostics 에 있다 */
  error: string | null;
  retry: () => void;
}

/** 코드가 바뀔 때마다 컴파일한다. symbol 은 종목을 선언하지 않은 코드가 묶일 종목이다. 주지 않으면 그런 코드는 오류다. */
export function useCompile(source: string, symbol?: string): CompileState {
  const [attempt, setAttempt] = useState(0);
  // 부탁 하나. 답이 왔을 때 이것과 견주어 늦게 온 답인지 안다
  const job = useMemo(() => ({ source, symbol, attempt }), [source, symbol, attempt]);
  const [done, setDone] = useState<{ job: typeof job; result: Compiled } | null>(null);
  const [failed, setFailed] = useState<{ job: typeof job; message: string } | null>(null);
  const [opened] = useState(job); // 처음 연 코드는 기다리지 않고 바로 컴파일한다

  useEffect(() => {
    const control = new AbortController();
    const run = async () => {
      try {
        const body = { source: job.source, symbol: job.symbol };
        const out = await api.post<CompileOut>('/alchemy/compile', body, control.signal);
        if (!control.signal.aborted) setDone({ job, result: { ...out, source: job.source } });
      } catch (e) {
        if (!control.signal.aborted) setFailed({ job, message: e instanceof ApiError ? e.message : String(e) });
      }
    };
    const timer = setTimeout(run, job === opened ? 0 : WAIT_MS);
    return () => {
      clearTimeout(timer);
      control.abort();
    };
  }, [job, opened]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  // 서버가 다시 켜지면 거래 헌법이나 관계 표가 달라졌을 수 있다
  useEffect(() => onReconnect(retry), [retry]);

  const stale = done?.job !== job;
  const error = failed?.job === job ? failed.message : null;
  return { result: done?.result ?? null, busy: stale && error === null, stale, error, retry };
}
