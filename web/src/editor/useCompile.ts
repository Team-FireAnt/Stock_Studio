import { useCallback, useEffect, useMemo, useState } from 'react';
import { ApiError } from '../api/client';
import { compileSource } from '../api/compile';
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

/** 코드가 바뀔 때마다 시세 서버에 검사를 맡긴다. symbol 은 차트에 띄운 종목이고, 코드는 그 종목에 돌아간다 */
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
        const out = await compileSource(job.source, job.symbol, control.signal);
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
  // 서버와 다시 이어지면 다시 검사한다
  useEffect(() => onReconnect(retry), [retry]);

  const stale = done?.job !== job;
  const error = failed?.job === job ? failed.message : null;
  return { result: done?.result ?? null, busy: stale && error === null, stale, error, retry };
}
