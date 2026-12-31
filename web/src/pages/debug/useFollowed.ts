import { useEffect, useRef, useState } from 'react';
import type { Epoch } from '../../api/types';
import type { Paused } from './usePaused';
import { useRead, type Read } from './useRead';

/** 답을 받고 이만큼 쉰 뒤에 다음 장을 부탁한다. 화살표를 누르고 있어도 부탁이 쏟아지지 않는다 */
const REST_MS = 80;

/**
 * 재생하는 동안에도 따라가는, 시각 t 의 자료. 답이 온 뒤에야 그때의 가장 새로운 장을 부탁하므로, 답이 느리면 몇 장을 건너뛸 뿐 밀리지 않는다.
 * 재생하는 동안에는 한 장쯤 뒤처지는 것이 당연하므로 낡았다고 하지 않는다. 뒤로 갔을 때는 남아 있던 값이 미래의 것이 되므로 보여 주지 않는다.
 */
export function useFollowed<T extends { at: Epoch }>(t: Epoch, read: Read<Epoch, T>, playing: boolean): Paused<T> {
  const [asked, setAsked] = useState(t);
  const { data, error, reload } = useRead(asked, read);
  const [kept, setKept] = useState<T | null>(null);
  if (data !== undefined && kept !== data) setKept(data);

  const latest = useRef(t);
  const behind = asked !== t && (data !== undefined || error !== null);
  useEffect(() => {
    latest.current = t;
  });
  useEffect(() => {
    if (!behind) return;
    const timer = setTimeout(() => setAsked(latest.current), REST_MS);
    return () => clearTimeout(timer);
  }, [behind, asked]);

  const shown = kept && kept.at <= t ? kept : undefined;
  return { data: shown, fresh: playing || kept?.at === t, error, reload };
}
