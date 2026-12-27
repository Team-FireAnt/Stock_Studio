import { useState } from 'react';
import { useNavigate } from 'react-router';
import { api } from '../../../api/client';
import type { Run, RunRequest } from '../../../api/types';
import { replayPath } from '../../runs/path';

/** 재생을 시작하고 그 화면으로 간다. 서버가 거절하면 그 까닭을 onRefused 로 준다. */
export function useStart(onRefused: (e: unknown) => void) {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);

  async function start(request: Omit<RunRequest, 'mode'>) {
    setBusy(true);
    try {
      const run = await api.post<Run>('/runs', { mode: 'replay', ...request } satisfies RunRequest);
      await navigate(replayPath(run.id));
    } catch (e) {
      onRefused(e);
    } finally {
      setBusy(false);
    }
  }
  return { start, busy };
}
