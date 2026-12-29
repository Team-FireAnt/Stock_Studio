import { useEffect, useState } from 'react';
import { useApi, type ApiState } from '../../api/client';
import type { Epoch } from '../../api/types';

/** 이만큼 한 장에 머물러야 그때의 자료를 부탁한다 */
const PAUSE_MS = 300;

export interface Paused<T> extends Pick<ApiState<T>, 'error' | 'reload'> {
  /** 멈춘 시각의 값. 새 값을 기다리는 동안에는 바로 앞의 값이 남아 있다 */
  data: T | undefined;
  /** 보이는 값이 지금 멈춘 시각의 것인지 */
  fresh: boolean;
}

/**
 * 멈춘 시각의 자료 하나. 읽는 데 오래 걸리는 것에 쓴다. 봉을 넘기는 동안에는 부탁하지 않고, 떠난 장의 답은 받지 않고 버린다.
 * 뒤로 갔을 때는 남아 있던 값이 미래의 것이 되므로 보여 주지 않는다.
 */
export function usePaused<T extends { at: Epoch }>(path: string, t: Epoch, moving: boolean): Paused<T> {
  const [settled, setSettled] = useState<string | null>(null);
  useEffect(() => {
    if (moving) return;
    const timer = setTimeout(() => setSettled(path), PAUSE_MS);
    return () => {
      clearTimeout(timer);
      setSettled(null);
    };
  }, [path, moving]);

  const { data, error, reload } = useApi<T>(settled);
  const [kept, setKept] = useState<{ path: string; data: T } | null>(null);
  if (settled !== null && data !== undefined && kept?.data !== data) setKept({ path: settled, data });
  return { data: kept && kept.data.at <= t ? kept.data : undefined, fresh: kept?.path === path, error, reload };
}
