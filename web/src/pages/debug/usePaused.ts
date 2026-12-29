import { useEffect, useState } from 'react';
import type { ApiState } from '../../api/client';
import type { Epoch } from '../../api/types';
import { useRead, type Read } from './useRead';

/** 이만큼 한 장에 머물러야 그때의 자료를 부탁한다 */
const PAUSE_MS = 300;

export interface Paused<T> extends Pick<ApiState<T>, 'error' | 'reload'> {
  /** 멈춘 시각의 값. 새 값을 기다리는 동안에는 바로 앞의 값이 남아 있다 */
  data: T | undefined;
  /** 보이는 값이 지금 멈춘 시각의 것인지 */
  fresh: boolean;
}

/**
 * 멈춘 시각 t 의 자료 하나. 읽는 데 오래 걸리는 것에 쓴다. 봉을 넘기는 동안에는 부탁하지 않고, 떠난 장의 답은 받지 않고 버린다.
 * 뒤로 갔을 때는 남아 있던 값이 미래의 것이 되므로 보여 주지 않는다.
 */
export function usePaused<T extends { at: Epoch }>(t: Epoch, read: Read<Epoch, T>, moving: boolean): Paused<T> {
  const [settled, setSettled] = useState<Epoch | null>(null);
  useEffect(() => {
    if (moving) return;
    const timer = setTimeout(() => setSettled(t), PAUSE_MS);
    return () => {
      clearTimeout(timer);
      setSettled(null);
    };
  }, [t, moving]);

  const { data, error, reload } = useRead(settled, read);
  const [kept, setKept] = useState<T | null>(null);
  if (data !== undefined && kept !== data) setKept(data);
  return { data: kept && kept.at <= t ? kept : undefined, fresh: kept?.at === t, error, reload };
}
